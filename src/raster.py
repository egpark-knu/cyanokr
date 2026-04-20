"""
GIS Raster Functions Registry (rioxarray 기반)

래스터 데이터 분석을 위한 GIS 함수 모음.
@raster_function 데코레이터로 자동 등록.

카테고리:
1. I/O: read_raster, write_raster, raster_info
2. Terrain: slope, aspect, hillshade
3. Algebra: raster_calculator, reclassify, normalize
4. Conversion: rasterize, vectorize
5. Zonal: zonal_statistics
6. Resample: resample_raster, clip_raster, reproject_raster

필요 라이브러리: rioxarray, xarray, numpy, scipy, geopandas
"""

import os
import ast
import operator
import inspect
import multiprocessing
import unicodedata
from typing import Callable, Any, Optional, Union, List
from functools import wraps
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import xarray as xr
import rioxarray
from scipy import ndimage

import geopandas as gpd


# ============================================================
# Parallel Processing (병렬 처리)
# ============================================================

# CPU 코어 수 (최대 8개로 제한)
_N_CORES = min(multiprocessing.cpu_count(), 8)


# ============================================================
# Vector Namespace Helper (벡터 모듈 연동)
# ============================================================
def _get_vector_ns():
    """
    벡터 모듈의 namespace를 가져옵니다.
    같은 tools 폴더 내의 vector.py에서 ns를 import합니다.
    """
    try:
        # 패키지로 실행 시 (python -m tools.raster)
        from .vector import ns as ns_vector
        return ns_vector
    except ImportError:
        try:
            # 직접 실행 시 (python tools/raster.py)
            from vector import ns as ns_vector
            return ns_vector
        except ImportError:
            # 최후의 시도: 절대 경로
            import sys
            import os
            tools_dir = os.path.dirname(os.path.abspath(__file__))
            if tools_dir not in sys.path:
                sys.path.insert(0, tools_dir)
            try:
                from vector import ns as ns_vector
                return ns_vector
            except ImportError:
                return None


# ============================================================
# Safe Expression Evaluator (eval 대체)
# ============================================================

# 허용할 연산자 (화이트리스트)
_SAFE_OPERATORS = {
    # 산술 연산자
    ast.Add: operator.add,        # +
    ast.Sub: operator.sub,        # -
    ast.Mult: operator.mul,       # *
    ast.Div: operator.truediv,    # /
    ast.FloorDiv: operator.floordiv,  # //
    ast.Mod: operator.mod,        # %
    ast.Pow: operator.pow,        # **
    # 단항 연산자
    ast.USub: operator.neg,       # -x
    ast.Invert: operator.invert,  # ~x (비트 반전)
    # 비교 연산자
    ast.Gt: operator.gt,          # >
    ast.Lt: operator.lt,          # <
    ast.Eq: operator.eq,          # ==
    ast.NotEq: operator.ne,       # !=
    ast.GtE: operator.ge,         # >=
    ast.LtE: operator.le,         # <=
    # 비트/논리 연산자 (numpy 배열에서 원소별 연산)
    ast.BitAnd: operator.and_,    # &
    ast.BitOr: operator.or_,      # |
    ast.BitXor: operator.xor,     # ^
}

# 허용할 함수 (화이트리스트)
_SAFE_FUNCTIONS = {
    'where': np.where,
    'sqrt': np.sqrt,
    'abs': np.abs,
    'log': np.log,
    'log10': np.log10,
    'exp': np.exp,
    'sin': np.sin,
    'cos': np.cos,
    'tan': np.tan,
    'maximum': np.maximum,
    'minimum': np.minimum,
    'clip': np.clip,
    'floor': np.floor,
    'ceil': np.ceil,
    'round': np.round,
}


def _safe_eval_node(node, variables: dict):
    """AST 노드를 재귀적으로 평가하는 안전한 함수"""
    if isinstance(node, ast.Constant):
        return node.value
    elif isinstance(node, ast.Num):  # Python 3.7 이하 호환
        return node.n
    elif isinstance(node, ast.BinOp):
        op = _SAFE_OPERATORS.get(type(node.op))
        if op:
            return op(_safe_eval_node(node.left, variables), _safe_eval_node(node.right, variables))
        raise ValueError(f"허용되지 않는 연산자: {type(node.op).__name__}")
    elif isinstance(node, ast.UnaryOp):
        op = _SAFE_OPERATORS.get(type(node.op))
        if op:
            return op(_safe_eval_node(node.operand, variables))
        raise ValueError(f"허용되지 않는 단항 연산자: {type(node.op).__name__}")
    elif isinstance(node, ast.Name):
        # nan, inf 등 특수 상수 처리
        if node.id == 'nan':
            return np.nan
        if node.id == 'inf':
            return np.inf
        if node.id in variables:
            return variables[node.id]
        raise ValueError(f"알 수 없는 변수: {node.id}")
    elif isinstance(node, ast.Call):
        # 함수 이름 추출
        func_name = None
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
        elif isinstance(node.func, ast.Attribute):
            if isinstance(node.func.value, ast.Name) and node.func.value.id == 'np':
                func_name = node.func.attr

        if func_name and func_name in _SAFE_FUNCTIONS:
            args = [_safe_eval_node(arg, variables) for arg in node.args]
            return _SAFE_FUNCTIONS[func_name](*args)
        raise ValueError(f"허용되지 않는 함수: {func_name}")
    elif isinstance(node, ast.Compare):
        left = _safe_eval_node(node.left, variables)
        for op, comparator in zip(node.ops, node.comparators):
            right = _safe_eval_node(comparator, variables)
            op_func = _SAFE_OPERATORS.get(type(op))
            if op_func:
                left = op_func(left, right)
            else:
                raise ValueError(f"허용되지 않는 비교 연산자: {type(op).__name__}")
        return left

    raise ValueError(f"허용되지 않는 문법: {type(node).__name__}")


# ============================================================
# Global State
# ============================================================

# 함수 registry
registry_raster: dict[str, dict[str, Any]] = {}


# ============================================================
# Multi-turn Memory Management (멀티턴 메모리 관리)
# ============================================================

# 메타데이터: {name: {"turn": int, "is_base": bool}}
# - turn: 마지막 사용 턴
# - is_base: geodata/에서 로드한 원본이면 True (삭제 보호)
ns_raster_meta: dict[str, dict] = {}

_current_turn_raster: int = 0


class AutoRegisterRasterDict(dict):
    """ns_raster에 값 저장 시 자동으로 ns_raster_meta에 등록하는 dict.

    또한 _로 시작하지 않는 키는 .shared_ns/에 자동 저장하여
    다른 MCP 서버 프로세스가 접근할 수 있게 한다.
    """

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        # 자동으로 메타데이터 등록/갱신
        if key not in ns_raster_meta:
            ns_raster_meta[key] = {"turn": _current_turn_raster, "is_base": False}
        else:
            # 기존 is_base는 유지하고 turn만 갱신
            ns_raster_meta[key]["turn"] = _current_turn_raster

        # Auto-sync: _로 시작하지 않는 키만 .shared_ns/에 저장
        if not key.startswith('_'):
            try:
                from tools.common.shared_ns import sync_raster_to_file
                sync_raster_to_file(key, value, turn=_current_turn_raster)
            except Exception as e:
                # 저장 실패해도 ns_raster 자체는 정상 동작
                import sys; print(f"[shared_ns] raster sync failed for '{key}': {e}", file=sys.stderr)


# 래스터 namespace: {name: xarray.DataArray}
ns_raster: AutoRegisterRasterDict = AutoRegisterRasterDict()
ns_raster_labels: dict = {}  # 래스터 라벨 저장 {raster_name: {값: 라벨}}
MAX_TURN_SPAN_RASTER: int = 4      # 4턴 이전 변수 삭제
MAX_NS_RASTER_SIZE: int = 30       # 최대 변수 개수 (래스터는 메모리 사용량이 커서 작게)


def start_new_turn_raster() -> int:
    """새 질문(턴) 시작 시 호출. 오래된 래스터 자동 정리.

    Returns:
        현재 턴 번호
    """
    global _current_turn_raster
    _current_turn_raster += 1

    threshold = _current_turn_raster - MAX_TURN_SPAN_RASTER
    deleted = []

    for key in list(ns_raster.keys()):
        meta = ns_raster_meta.get(key, {})

        # 1. geodata/ 원본(is_base=True)은 절대 삭제 안 함
        if meta.get("is_base", False):
            continue

        # 2. 임시 변수(_로 시작)는 항상 삭제
        if key.startswith('_'):
            del ns_raster[key]
            ns_raster_meta.pop(key, None)
            deleted.append(key)
            continue

        # 3. 오래된 것 삭제 (threshold 이전에 마지막 사용)
        if meta.get("turn", 0) <= threshold:
            del ns_raster[key]
            ns_raster_meta.pop(key, None)
            deleted.append(key)

    # 4. 용량 초과 시 오래된 것부터 삭제 (is_base 제외)
    non_base_keys = [k for k in ns_raster.keys() if not ns_raster_meta.get(k, {}).get("is_base", False)]
    while len(non_base_keys) > MAX_NS_RASTER_SIZE:
        # 가장 오래된 것 찾기
        oldest_key = min(non_base_keys, key=lambda k: ns_raster_meta.get(k, {}).get("turn", 0))
        del ns_raster[oldest_key]
        ns_raster_meta.pop(oldest_key, None)
        deleted.append(oldest_key)
        non_base_keys.remove(oldest_key)

    # shared_ns 파일도 같이 삭제
    if deleted:
        try:
            from tools.common.shared_ns import remove_shared
            for key in deleted:
                if not key.startswith('_'):  # _ 시작 키는 shared_ns에 없음
                    remove_shared(key)
        except Exception as e:
            import sys; print(f"[shared_ns] raster GC cleanup failed: {e}", file=sys.stderr)
        import sys; print(f"[GC-Raster] 턴 {_current_turn_raster}: {deleted} 삭제됨", file=sys.stderr)

    return _current_turn_raster


def touch_ns_raster(name: str):
    """래스터 변수 사용 시 턴 갱신 (수명 연장).

    Args:
        name: ns_raster의 변수명
    """
    if name in ns_raster_meta:
        ns_raster_meta[name]["turn"] = _current_turn_raster


def register_ns_raster(name: str, data: xr.DataArray, is_base: bool = False):
    """ns_raster에 데이터 등록 + 메타데이터 기록.

    Args:
        name: 저장할 이름
        data: xarray.DataArray
        is_base: geodata/ 원본이면 True (삭제 보호)
    """
    # [FIX] Unicode 정규화 - 키를 NFC로 통일
    name = unicodedata.normalize('NFC', name)
    ns_raster[name] = data
    ns_raster_meta[name] = {
        "turn": _current_turn_raster,
        "is_base": is_base
    }


def get_ns_raster_status() -> dict:
    """현재 ns_raster 상태 반환 (디버깅/컨텍스트용).

    Returns:
        {"current_turn": int, "variables": [...]}
    """
    variables = []
    for name, da in ns_raster.items():
        meta = ns_raster_meta.get(name, {})
        variables.append({
            "name": name,
            "shape": da.shape,
            "turn": meta.get("turn", 0),
            "is_base": meta.get("is_base", False),
            "dtype": str(da.dtype)
        })
    return {
        "current_turn": _current_turn_raster,
        "total_count": len(ns_raster),
        "variables": variables
    }


# ============================================================
# Helper Functions
# ============================================================

# geodata 기본 경로 (tools/ → 부모 → geodata/)
from pathlib import Path
_BASE_DIR = Path(__file__).parent.parent
_GEODATA_DIR = _BASE_DIR / "geodata"


def _resolve_file_path(source: str) -> str:
    """파일 경로 자동 탐색 (공용 source_resolver 사용).

    PROJECT_ROOT 기준 상대경로를 절대경로로 변환합니다.
    list_geodata 출력 경로를 그대로 넣으면 작동합니다.
    """
    from tools.common.source_resolver import resolve_source, SourceNotFoundError, AmbiguousSourceError

    # 파일명처럼 보이지 않는 경우 (ns 이름)
    if '.' not in source and '/' not in source and '\\' not in source:
        return None

    try:
        resolved = resolve_source(source, project_root=_BASE_DIR, allow_absolute=True)
        return str(resolved)
    except (SourceNotFoundError, AmbiguousSourceError):
        return None


def _safe_source_name(source: str) -> str:
    """에러 메시지용 안전한 소스명 반환 (전체 경로 숨김)."""
    if '/' in source:
        return os.path.basename(source)
    return source


def _get_vector_gdf(source: str):
    """
    벡터 데이터 획득 (raster.py 내부 함수들용).
    vector.py의 _get_gdf를 호출하여 캐시 기능 활용.
    파일명만 입력해도 geodata/ 폴더에서 자동으로 찾고, ns에 캐시됩니다.

    Returns:
        GeoDataFrame 또는 None (찾지 못한 경우)
    """
    try:
        # vector.py의 _get_gdf 사용 (캐시 기능 포함)
        try:
            from .vector import _get_gdf
        except ImportError:
            from vector import _get_gdf
        return _get_gdf(source)
    except (ValueError, TypeError) as e:
        # _get_gdf에서 찾지 못한 경우 None 반환 (기존 동작 유지)
        return None
    except Exception:
        return None


def _get_raster(source: str) -> xr.DataArray:
    """
    래스터 데이터 획득.
    NoData 값은 자동으로 NaN으로 변환됩니다.
    파일명만 입력해도 geodata/ 폴더에서 자동으로 찾습니다.

    [멀티턴 캐싱]
    - geodata/에서 로드한 파일은 ns_raster에 캐시됨 (is_base=True)
    - 캐시된 원본은 턴 기반 GC에서 삭제되지 않음

    Returns:
        xarray.DataArray (rioxarray 확장 포함, NoData=NaN)
    """
    import re
    # ns_raster['name'] 또는 ns['name'] 패턴 감지 (잘못된 문법)
    ns_pattern = re.match(r"ns(?:_raster)?\[(['\"])(.+?)\1\]", source)
    if ns_pattern:
        correct_name = ns_pattern.group(2)
        raise ValueError(
            f"⚠️ 잘못된 문법: '{source}' → 올바른 입력: '{correct_name}'\n"
            f"[해결 방법] source에는 래스터 이름만 입력하세요. 예: source=\"{correct_name}\""
        )

    # ns/ 또는 ns_raster/ 또는 ns_raster: 또는 ns_raster:: 접두어 자동 제거 (잘못된 호출 패턴 보정)
    if source.startswith('ns/'):
        source = source[3:]
    elif source.startswith('ns_raster/'):
        source = source[10:]
    elif source.startswith('ns_raster::'):
        source = source[11:]  # 이중 콜론
    elif source.startswith('ns_raster:'):
        source = source[10:]
    elif source.startswith('ns::'):
        source = source[4:]  # 이중 콜론
    elif source.startswith('ns:'):
        source = source[3:]

    # [FIX] Unicode 정규화 (macOS NFD vs NFC 불일치 문제 해결)
    # macOS는 파일명을 NFD로, 사용자 입력은 NFC인 경우가 많음
    source = unicodedata.normalize('NFC', source)

    # [FIX] Zero-width 및 제어문자 제거 (Codex 분석 기반)
    # NFC 정규화로 제거되지 않는 숨은 문자 처리
    import re
    source = re.sub(r'[\u200b-\u200f\u2028-\u202f\ufeff]', '', source)

    # 1. ns_raster에서 먼저 찾기 (캐시 히트)
    # NFC 정규화된 source와 NFC 정규화된 key 비교
    for key in ns_raster:
        if unicodedata.normalize('NFC', key) == source:
            touch_ns_raster(key)  # 원본 키로 수명 연장
            return ns_raster[key].copy()

    # 2. 파일 경로 자동 탐색
    resolved_path = _resolve_file_path(source)
    if resolved_path:
        da = rioxarray.open_rasterio(resolved_path)
        # 단일 밴드면 squeeze
        if da.shape[0] == 1:
            da = da.squeeze(dim='band', drop=True)

        # NoData → NaN 자동 변환
        nodata = da.rio.nodata
        if nodata is not None:
            data = da.values.astype(np.float32)
            data = np.where(data == nodata, np.nan, data)
            da = da.copy(data=data)
            da = da.rio.write_nodata(np.nan)

        # 3. geodata/에서 로드한 것은 캐시 (is_base=True로 보호)
        # 캐시 키: 파일명에서 확장자 제거
        cache_key = Path(resolved_path).stem
        # geodata/ 폴더에서 온 것인지 확인
        is_from_geodata = str(_GEODATA_DIR) in str(resolved_path)

        if is_from_geodata and cache_key not in ns_raster:
            # 원본은 캐시하고 is_base=True로 마킹 (삭제 보호)
            register_ns_raster(cache_key, da.copy(), is_base=True)

        return da
    else:
        # 힌트: 사용 가능한 래스터 목록 제공
        try:
            from tools.common.ns_hint import format_available_sources_hint
            hint = format_available_sources_hint("raster")
        except Exception:
            available = list(ns_raster.keys())[:10]
            hint = f"사용 가능한 래스터: {available}" if available else ""
        safe_name = _safe_source_name(source)
        raise ValueError(f"'{safe_name}'를 찾을 수 없습니다. geodata/ 폴더를 확인하세요.\n{hint}")


def _validate_column(df, column: str, source_name: str = "데이터") -> str:
    """
    컬럼 존재 확인. 없으면 에러 메시지 반환, 있으면 None.
    """
    if column in df.columns:
        return None

    available = [c for c in df.columns if c != 'geometry']

    # 콤마가 포함된 경우 형식 오류 힌트
    if ',' in column:
        parts = [c.strip() for c in column.split(',')]
        return (
            f"에러: '{column}'는 잘못된 형식입니다.\n"
            f"[올바른 형식] 복수 컬럼은 리스트로: [\"{parts[0]}\", \"{parts[1]}\"]"
        )

    # 점(.) 포함 시 속성 접근 오류 힌트
    if '.' in column:
        return (
            f"에러: '{column}'는 컬럼이 아닙니다.\n"
            f"[힌트] '{column.split('.')[0]}'의 속성에 직접 접근할 수 없습니다.\n"
            f"사용 가능한 컬럼: {available}"
        )

    return f"에러: '{column}' 컬럼이 없습니다. 사용 가능: {available}"


def _save_raster(name: str, da: xr.DataArray):
    """
    래스터를 namespace에 저장.
    NaN 값은 자동으로 NoData로 설정됩니다.
    """
    # NaN이 있으면 NoData로 설정
    if np.any(np.isnan(da.values)):
        da = da.rio.write_nodata(np.nan)
    ns_raster[name] = da


def _smart_preview_raster(da: xr.DataArray) -> str:
    """
    래스터 데이터의 핵심 정보를 경량 요약으로 반환합니다.

    Args:
        da: xarray DataArray

    Returns:
        경량 요약 문자열
    """
    lines = []

    data = da.values
    valid_data = data[~np.isnan(data)]

    if len(valid_data) > 0:
        # 값 범위
        val_min = np.nanmin(valid_data)
        val_max = np.nanmax(valid_data)
        val_mean = np.nanmean(valid_data)

        # 적절한 포맷팅
        if abs(val_max) < 100:
            lines.append(f"📊 값: {val_min:.2f} ~ {val_max:.2f} (평균: {val_mean:.2f})")
        else:
            lines.append(f"📊 값: {val_min:.0f} ~ {val_max:.0f} (평균: {val_mean:.0f})")

    # NoData 비율
    total = data.size
    nodata_count = np.sum(np.isnan(data))
    if nodata_count > 0:
        nodata_pct = (nodata_count / total) * 100
        lines.append(f"🚫 NoData: {nodata_pct:.1f}%")

    return '\n'.join(lines) if lines else ""


def _format_raster_result(
    func_name: str,
    output_name: str,
    result_da: xr.DataArray,
    extra_info: str = None
) -> str:
    """
    래스터 함수 결과를 표준 형식으로 포맷팅합니다.

    Args:
        func_name: 함수 이름
        output_name: 결과 저장 이름
        result_da: 결과 DataArray
        extra_info: 추가 정보 문자열

    Returns:
        포맷팅된 결과 문자열 (Smart Preview 포함)
    """
    shape = result_da.shape

    # 기본 메시지 (사용법 힌트 포함)
    msg = f"✅ {func_name} 완료 → ns_raster['{output_name}'] [래스터|{shape}]\n   💡 다음 도구에서 source='{output_name}'로 사용"

    # 추가 정보
    if extra_info:
        msg += f"\n{extra_info}"

    # Smart Preview 추가
    preview = _smart_preview_raster(result_da)
    if preview:
        msg += f"\n{preview}"

    # === 래스터 통계 추가 (추가 호출 없이 바로 활용 가능) ===
    try:
        data = result_da.values.astype(float)
        valid_data = data[~np.isnan(data)]
        if len(valid_data) > 0:
            msg += (
                f"\n\n📊 래스터 통계:\n"
                f"   • 평균: {np.nanmean(data):,.2f}\n"
                f"   • 최소: {np.nanmin(data):,.2f}, 최대: {np.nanmax(data):,.2f}"
            )
    except Exception:
        pass  # 통계 계산 실패 시 무시

    return msg


def _parse_docstring(docstring: str) -> tuple[str, dict[str, str]]:
    """Docstring 파싱."""
    if not docstring:
        return "", {}

    lines = docstring.strip().split('\n')
    description_lines = []
    param_descriptions = {}
    in_args = False
    current_param = None

    for line in lines:
        stripped = line.strip()
        if stripped.lower().startswith('args:'):
            in_args = True
            continue
        elif stripped.lower().startswith(('returns:', 'raises:', 'examples:')):
            in_args = False
            continue

        if in_args:
            if ':' in stripped and not stripped.startswith('-'):
                parts = stripped.split(':', 1)
                param_name = parts[0].strip().split('(')[0].strip()
                param_desc = parts[1].strip() if len(parts) > 1 else ""
                param_descriptions[param_name] = param_desc
                current_param = param_name
            elif current_param and stripped:
                param_descriptions[current_param] += " " + stripped
        else:
            if stripped:
                description_lines.append(stripped)

    return ' '.join(description_lines), param_descriptions


# ============================================================
# Decorator
# ============================================================

def raster_function(name: str = None, description: str = None, category: str = "general"):
    """래스터 함수를 registry에 자동 등록하는 데코레이터."""
    def decorator(func: Callable) -> Callable:
        func_name = name or func.__name__
        doc_desc, param_docs = _parse_docstring(func.__doc__)
        func_desc = description or doc_desc or f"{func_name} 함수"

        sig = inspect.signature(func)
        parameters = {}

        for param_name, param in sig.parameters.items():
            param_type = "string"
            # 타입 어노테이션이 없으면 기본값에서 추론
            if param.annotation == inspect.Parameter.empty:
                # default 값이 있으면 그 타입으로 추론
                if param.default not in (None, inspect.Parameter.empty):
                    if isinstance(param.default, bool):
                        param_type = "boolean"
                    elif isinstance(param.default, int):
                        param_type = "integer"
                    elif isinstance(param.default, float):
                        param_type = "number"
                    elif isinstance(param.default, (list, tuple)):
                        param_type = "array"
                # default가 None이면 any 타입 (문자열/숫자/배열 등 모두 허용)
                elif param.default is None:
                    param_type = "any"
            else:
                ann = param.annotation
                if ann == str:
                    param_type = "string"
                elif ann == int:
                    param_type = "integer"
                elif ann == float:
                    param_type = "number"
                elif ann == bool:
                    param_type = "boolean"

            parameters[param_name] = {
                "type": param_type,
                "required": param.default == inspect.Parameter.empty,
                "default": None if param.default == inspect.Parameter.empty else param.default,
                "description": param_docs.get(param_name, "")
            }

        registry_raster[func_name] = {
            "function": func,
            "description": func_desc,
            "parameters": parameters,
            "category": category
        }

        @wraps(func)
        def wrapper(*args, **kwargs):
            return func(*args, **kwargs)
        return wrapper
    return decorator


# ============================================================
# 1. I/O OPERATIONS
# ============================================================

@raster_function(category="io")
def read_raster(
    file_path: str,
    output_name: str = "raster"
) -> str:
    """
    래스터 파일을 읽어 namespace에 로드합니다.

    [언제 사용]
    - 파일 경로의 래스터를 ns_raster에 로드할 때
    - 보통 _get_raster가 자동 처리하므로 직접 호출 불필요

    [호출 예시]
    # DEM 파일 로드
    read_raster(file_path="geodata/dem_90.tif", output_name="dem")

    Args:
        file_path: 래스터 파일 경로 (GeoTIFF 등)
        output_name: namespace에 저장할 이름 → ns_raster['output_name']

    [주의]
    - 대부분 함수가 파일 경로 직접 받으므로 별도 호출 불필요
    - NoData 값은 자동으로 NaN 변환됨
    """
    if not os.path.exists(file_path):
        return f"에러: 파일을 찾을 수 없습니다: {file_path}"

    da = rioxarray.open_rasterio(file_path)

    # 단일 밴드면 squeeze
    if da.shape[0] == 1:
        da = da.squeeze(dim='band', drop=True)

    # NoData → NaN 자동 변환
    nodata = da.rio.nodata
    if nodata is not None:
        data = da.values.astype(np.float32)
        data = np.where(data == nodata, np.nan, data)
        da = da.copy(data=data)
        da = da.rio.write_nodata(np.nan)

    _save_raster(output_name, da)

    crs = da.rio.crs
    shape = da.shape

    return f"read_raster 완료 → ns_raster['{output_name}'] (shape: {shape}, dtype: {da.dtype}, CRS: {crs})"


@raster_function(category="io")
def write_raster(
    source: str,
    file_path: str
) -> str:
    """
    namespace의 래스터를 파일로 저장합니다.

    [언제 사용]
    - "결과를 파일로 저장", "GeoTIFF로 내보내기"
    - 분석 결과 래스터를 영구 저장할 때

    [호출 예시]
    # 경사도 결과 저장
    write_raster(source="slope_result", file_path="workspace/slope.tif")

    Args:
        source: namespace의 래스터 이름 (ns_raster에 있어야 함)
        file_path: 저장할 파일 경로 (.tif 권장)

    [주의]
    - source는 ns_raster에 존재해야 함
    - 디렉토리 자동 생성됨
    """
    # [FIX] NFC 정규화된 키 매칭
    source_nfc = unicodedata.normalize('NFC', source)
    matched_key = None
    for key in ns_raster:
        if unicodedata.normalize('NFC', key) == source_nfc:
            matched_key = key
            break

    if not matched_key:
        try:
            from tools.common.ns_hint import format_available_sources_hint
            hint = format_available_sources_hint("raster")
        except Exception:
            hint = f"사용 가능한 래스터: {list(ns_raster.keys())[:10]}"
        return f"에러: '{source}'을 찾을 수 없습니다.\n{hint}"

    da = ns_raster[matched_key]

    # 출력 디렉토리 생성
    output_dir = os.path.dirname(file_path)
    if output_dir:
        os.makedirs(output_dir, exist_ok=True)

    da.rio.to_raster(file_path)

    return f"write_raster 완료 → {file_path}"


@raster_function(category="io")
def raster_info(
    source: str
) -> str:
    """
    래스터 정보를 조회합니다.

    [언제 사용]
    - "DEM 정보", "해상도 확인", "래스터 범위"
    - 래스터 메타데이터 빠르게 확인할 때

    [호출 예시]
    # DEM 정보 조회
    raster_info(source="geodata/dem_90.tif")

    Args:
        source: 래스터 (파일 경로 또는 ns_raster 이름)

    [주의]
    - describe_raster보다 간략한 정보 반환
    - 상세 정보는 describe_raster 사용
    """
    da = _get_raster(source)

    bounds = da.rio.bounds()
    resolution = da.rio.resolution()

    # nodata 처리 후 통계 계산
    data = da.values.astype(float)
    nodata = da.rio.nodata
    if nodata is not None:
        data = np.where(data == nodata, np.nan, data)

    info = f"""=== 래스터 정보: {source} ===
Shape: {da.shape}
Dtype: {da.dtype}
CRS: {da.rio.crs}
Resolution: {resolution}
NoData: {nodata}
Bounds: {bounds}
Min: {np.nanmin(data):.4f}
Max: {np.nanmax(data):.4f}
Mean: {np.nanmean(data):.4f}
"""
    return info


# ============================================================
# 2. TERRAIN OPERATIONS
# ============================================================

@raster_function(category="terrain")
def slope(
    source: str,
    output_name: str = "slope",
    units: str = "degrees"
) -> str:
    """
    DEM에서 경사도를 계산합니다.

    [언제 사용]
    - "경사도 분석", "경사 계산", "급경사 지역"
    - DEM에서 지형의 기울기 정도를 구할 때
    - 경사도 기반 분류/필터링의 전처리 단계

    [호출 예시]
    # DEM에서 경사도 계산 (도 단위)
    slope(source="geodata/dem_90.tif", output_name="slope_deg", units="degrees")

    # 퍼센트 단위 경사도
    slope(source="dem", output_name="slope_pct", units="percent")

    Args:
        source: DEM 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름 → ns_raster['output_name']
        units: "degrees"(도, 0~90) 또는 "percent"(%, 0~∞)

    [주의]
    - 입력은 반드시 DEM(고도) 래스터
    - degrees: 0°=평탄, 45°=45도 경사, 90°=수직
    - percent: 100%=45도 경사 (rise/run×100)
    """
    da = _get_raster(source)

    # nodata 처리
    nodata = da.rio.nodata
    dem = da.values.astype(float)
    if nodata is not None:
        dem = np.where(dem == nodata, np.nan, dem)

    # 픽셀 크기 추출
    res = da.rio.resolution()
    cellsize_x = abs(res[0])
    cellsize_y = abs(res[1])

    # 경사 계산 (gradient 사용)
    dy, dx = np.gradient(dem, cellsize_y, cellsize_x)
    slope_rad = np.arctan(np.sqrt(dx**2 + dy**2))

    if units == "degrees":
        slope_result = np.degrees(slope_rad)
    else:  # percent
        slope_result = np.tan(slope_rad) * 100

    # 결과 DataArray 생성
    result_da = da.copy(data=slope_result)
    result_da = result_da.rio.write_nodata(np.nan)

    _save_raster(output_name, result_da)

    return _format_raster_result(
        "slope",
        output_name,
        result_da,
        f"  단위: {units}"
    )


@raster_function(category="terrain")
def aspect(
    source: str,
    output_name: str = "aspect"
) -> str:
    """
    DEM에서 사면 방향(향)을 계산합니다.

    [언제 사용]
    - "남향 사면", "동향 지역", "사면 방향 분석"
    - 특정 방향 사면을 찾거나 필터링할 때
    - 일조량 분석의 전처리

    [호출 예시]
    aspect(source="dem", output_name="aspect_result")

    Args:
        source: DEM 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름

    [결과값 해석]
    - 0°=북, 90°=동, 180°=남, 270°=서 (시계방향)
    - 평탄지(경사 없음)는 NaN

    [방향별 필터링]
    - 북향: 0~45° 또는 315~360°
    - 동향: 45~135°
    - 남향: 135~225°
    - 서향: 225~315°

    [후속 작업 - 특정 방향 사면 추출]
    1) raster_calculator(source="aspect", operation="mask_between", threshold_min="135", threshold_max="225")
       → 남향 영역=1, 나머지=0 마스크 생성
    2) raster_calculator(source="slope,south_mask", operation="mask_value")
       → 남향 영역만 slope 값 유지, 나머지=NaN
    """
    da = _get_raster(source)

    nodata = da.rio.nodata
    dem = da.values.astype(float)
    if nodata is not None:
        dem = np.where(dem == nodata, np.nan, dem)

    res = da.rio.resolution()
    cellsize_x = abs(res[0])
    cellsize_y = abs(res[1])

    dy, dx = np.gradient(dem, cellsize_y, cellsize_x)

    # 향 계산 (북=0, 시계방향)
    aspect_rad = np.arctan2(-dx, dy)
    aspect_deg = np.degrees(aspect_rad)
    aspect_deg = np.where(aspect_deg < 0, aspect_deg + 360, aspect_deg)

    # 평탄지 처리: 경사도가 매우 작으면 NaN (방향 의미 없음)
    slope_rad = np.arctan(np.sqrt(dx**2 + dy**2))
    slope_deg = np.degrees(slope_rad)
    flat_threshold = 0.5  # 0.5도 미만은 평탄지로 처리
    aspect_deg = np.where(slope_deg < flat_threshold, np.nan, aspect_deg)

    result_da = da.copy(data=aspect_deg)
    result_da = result_da.rio.write_nodata(np.nan)

    _save_raster(output_name, result_da)

    # 평탄지 비율 계산
    flat_pct = np.sum(np.isnan(aspect_deg)) / aspect_deg.size * 100

    return f"aspect 완료 → ns_raster['{output_name}'] (0°=N, 90°=E, 180°=S, 270°=W, 평탄지={flat_pct:.1f}%는 NaN)"


@raster_function(category="terrain")
def hillshade(
    source: str,
    output_name: str = "hillshade",
    azimuth: float = 315.0,
    altitude: float = 45.0
) -> str:
    """
    DEM에서 음영기복도(hillshade)를 생성합니다.

    [언제 사용]
    - "음영기복도", "지형 시각화", "hillshade"
    - DEM을 시각적으로 표현할 때 배경으로 사용
    - 지형의 입체감 표현

    [호출 예시]
    # 기본 음영기복도 (북서쪽 광원)
    hillshade(source="geodata/dem_90.tif", output_name="hillshade")

    # 다른 방향에서 조명
    hillshade(source="dem", output_name="hillshade_east", azimuth=90, altitude=30)

    Args:
        source: DEM 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름 → ns_raster['output_name']
        azimuth: 광원 방위각 (0=북, 90=동, 180=남, 270=서, 기본 315=북서)
        altitude: 광원 고도각 (0~90도, 기본 45도)

    [주의]
    - 결과값: 0~255 (어두운~밝음)
    - 시각화용으로 분석에는 slope/aspect 사용
    - 지도 배경으로 많이 활용
    """
    da = _get_raster(source)

    # 타입 변환 (GLM이 문자열로 전달하는 경우 대비)
    azimuth = float(azimuth)
    altitude = float(altitude)

    nodata = da.rio.nodata
    dem = da.values.astype(float)
    if nodata is not None:
        dem = np.where(dem == nodata, np.nan, dem)

    res = da.rio.resolution()
    cellsize_x = abs(res[0])
    cellsize_y = abs(res[1])

    dy, dx = np.gradient(dem, cellsize_y, cellsize_x)

    slope_rad = np.arctan(np.sqrt(dx**2 + dy**2))
    aspect_rad = np.arctan2(-dx, dy)

    azimuth_rad = np.radians(azimuth)
    altitude_rad = np.radians(altitude)

    # 음영 계산
    shade = (
        np.sin(altitude_rad) * np.cos(slope_rad) +
        np.cos(altitude_rad) * np.sin(slope_rad) * np.cos(azimuth_rad - aspect_rad)
    )

    shade = np.clip(shade * 255, 0, 255).astype(np.float32)

    # 원본 NaN 영역 복원
    shade = np.where(np.isnan(dem), np.nan, shade)

    result_da = da.copy(data=shade)
    result_da = result_da.rio.write_nodata(np.nan)

    _save_raster(output_name, result_da)

    return f"hillshade 완료 → ns_raster['{output_name}'] (azimuth: {azimuth}°, altitude: {altitude}°)"


@raster_function(category="terrain")
def curvature(
    source: str,
    output_name: str = "curvature",
    curvature_type: str = "total"
) -> str:
    """
    DEM에서 곡률(curvature)을 계산합니다.

    [언제 사용]
    - "곡률", "curvature", "오목/볼록", "산사태 분석"
    - 오목 지형(물 모임, 산사태 위험) vs 볼록 지형(물 분산, 안정) 구분
    - 산사태 감수성 분석의 핵심 인자

    [호출 예시]
    curvature(source="geodata/dem_90.tif", output_name="curv_total")

    curvature(source="clipped_dem", output_name="plan_curv", curvature_type="plan")

    Args:
        source: DEM 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름 → ns_raster['output_name']
        curvature_type: "total"(기본), "plan"(평면곡률), "profile"(종단곡률)

    [주의]
    - 양수 = 볼록 (물 분산), 음수 = 오목 (물 집중), 0 = 직선
    - plan curvature: 등고선 방향 곡률 (수렴/발산)
    - profile curvature: 최대경사 방향 곡률 (가속/감속)
    """
    da = _get_raster(source)

    nodata = da.rio.nodata
    dem = da.values.astype(float)
    if nodata is not None:
        dem = np.where(dem == nodata, np.nan, dem)

    res = da.rio.resolution()
    cx = abs(float(res[0]))
    cy = abs(float(res[1]))

    # 1차, 2차 편미분
    dy, dx = np.gradient(dem, cy, cx)
    dyy, dyx = np.gradient(dy, cy, cx)
    dxy, dxx = np.gradient(dx, cy, cx)

    curvature_type = str(curvature_type).lower()

    if curvature_type == "plan":
        # Plan curvature (등고선 방향)
        p2_q2 = dx**2 + dy**2
        p2_q2 = np.where(p2_q2 < 1e-10, 1e-10, p2_q2)
        result = -(dxx * dy**2 - 2 * dxy * dx * dy + dyy * dx**2) / (p2_q2**1.5)
    elif curvature_type == "profile":
        # Profile curvature (최대경사 방향)
        p2_q2 = dx**2 + dy**2
        p2_q2 = np.where(p2_q2 < 1e-10, 1e-10, p2_q2)
        result = -(dxx * dx**2 + 2 * dxy * dx * dy + dyy * dy**2) / (p2_q2 * np.sqrt(1 + p2_q2))
    else:
        # Total curvature (Laplacian)
        result = -(dxx + dyy)

    result = np.where(np.isnan(dem), np.nan, result.astype(np.float32))

    result_da = da.copy(data=result)
    result_da = result_da.rio.write_nodata(np.nan)
    _save_raster(output_name, result_da)

    if curvature_type == "total":
        sign_note = "양수=볼록(분산), 음수=오목(수렴)"
    elif curvature_type == "plan":
        sign_note = "양수=발산(능선), 음수=수렴(계곡)"
    else:
        sign_note = "양수=감속(오목사면), 음수=가속(볼록사면) — 문헌별 부호 다를 수 있음"
    return _format_raster_result("curvature", output_name, result_da,
        f"  타입: {curvature_type} ({sign_note})")


@raster_function(category="terrain")
def tri(
    source: str,
    output_name: str = "tri"
) -> str:
    """
    DEM에서 지형거칠기지수(Terrain Ruggedness Index, TRI)를 계산합니다.

    [언제 사용]
    - "TRI", "지형 거칠기", "terrain ruggedness", "산사태"
    - 지형이 얼마나 울퉁불퉁한지 정량화
    - 높은 TRI = 급변하는 지형 (산악, 절벽), 낮은 TRI = 평탄지

    [호출 예시]
    tri(source="geodata/dem_90.tif", output_name="tri_result")

    tri(source="clipped_dem", output_name="gangwon_tri")

    Args:
        source: DEM 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름 → ns_raster['output_name']

    [주의]
    - Riley et al. (1999) 방법: 3×3 이웃과의 고도차 제곱합의 제곱근
    - 단위: 입력 DEM과 동일 (미터)
    """
    from scipy.ndimage import generic_filter

    da = _get_raster(source)

    nodata = da.rio.nodata
    dem = da.values.astype(float)
    if nodata is not None:
        dem = np.where(dem == nodata, np.nan, dem)

    # 벡터화 TRI: 8개 이웃과의 고도차 제곱합의 제곱근 (중심 제외)
    padded = np.pad(dem, 1, mode='edge')
    offsets = [(0,0),(0,1),(0,2),(1,0),(1,2),(2,0),(2,1),(2,2)]  # 8 neighbors, skip center (1,1)
    rows, cols = dem.shape
    sq_sum = np.zeros_like(dem)
    for dr, dc in offsets:
        neighbor = padded[dr:dr+rows, dc:dc+cols]
        diff = dem - neighbor
        sq_sum += np.where(np.isnan(diff), 0, diff**2)
    result = np.sqrt(sq_sum / 8.0)  # Riley (1999): 8 neighbors
    result = np.where(np.isnan(dem), np.nan, result.astype(np.float32))

    result_da = da.copy(data=result)
    result_da = result_da.rio.write_nodata(np.nan)
    _save_raster(output_name, result_da)

    return _format_raster_result("TRI", output_name, result_da,
        "  높은TRI=거친지형, 낮은TRI=평탄지")


@raster_function(category="terrain")
def tpi(
    source: str,
    output_name: str = "tpi",
    radius: int = 3
) -> str:
    """
    DEM에서 지형위치지수(Topographic Position Index, TPI)를 계산합니다.

    [언제 사용]
    - "TPI", "지형 위치", "능선/계곡 분류", "산사태"
    - 주변 대비 상대적 고도 → 능선(+), 사면(0), 계곡(-) 자동 분류
    - 산사태 감수성: 계곡(-) = 물 집중 위험, 능선(+) = 안정

    [호출 예시]
    tpi(source="geodata/dem_90.tif", output_name="tpi_result")

    tpi(source="clipped_dem", output_name="tpi_large", radius=5)

    Args:
        source: DEM 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름 → ns_raster['output_name']
        radius: 이웃 탐색 반경 (픽셀, 기본 3 → 7×7 윈도우)

    [주의]
    - TPI = 중심 고도 - 주변 평균 고도
    - 양수 = 능선/돌출, 음수 = 계곡/함몰, 0 = 사면 중간
    - radius가 클수록 대규모 지형 특성 반영
    """
    from scipy.ndimage import uniform_filter

    da = _get_raster(source)
    radius = int(radius)

    nodata = da.rio.nodata
    dem = da.values.astype(float)
    if nodata is not None:
        dem = np.where(dem == nodata, np.nan, dem)

    window_size = 2 * radius + 1
    n_cells = window_size ** 2

    # NaN-aware mean: sum/count 방식, 중심 셀 제외
    dem_filled = np.where(np.isnan(dem), 0, dem)
    mask = np.where(np.isnan(dem), 0, 1).astype(float)

    # uniform_filter는 평균을 반환하므로 × n_cells로 합 복원
    window_sum = uniform_filter(dem_filled, size=window_size, mode='nearest') * n_cells
    window_count = uniform_filter(mask, size=window_size, mode='nearest') * n_cells

    # 중심 셀 제외
    neighbor_sum = window_sum - dem_filled
    neighbor_count = window_count - mask
    neighbor_count = np.where(neighbor_count < 1, np.nan, neighbor_count)

    neighbor_mean = neighbor_sum / neighbor_count
    result = (dem - neighbor_mean).astype(np.float32)
    result = np.where(np.isnan(dem), np.nan, result)

    result_da = da.copy(data=result)
    result_da = result_da.rio.write_nodata(np.nan)
    _save_raster(output_name, result_da)

    return _format_raster_result("TPI", output_name, result_da,
        f"  반경: {radius}px ({window_size}×{window_size}), 양수=능선, 음수=계곡")


@raster_function(category="terrain")
def twi(
    source: str,
    output_name: str = "twi",
) -> str:
    """
    DEM에서 지형습윤지수(Topographic Wetness Index, TWI)를 생성합니다.
    TWI = ln(a / tan(β)), a = 비기여면적(SCA, D-infinity), β = 경사도

    WhiteboxTools 기반으로 정밀한 수문 보정(breach) + D-infinity SCA를 사용합니다.

    [언제 사용]
    - "TWI", "습윤지수", "지형습윤", "topographic wetness"
    - 물이 모이기 쉬운 곳 탐지 (습지, 범람원, 배수 불량 지역)
    - 높은 TWI = 평탄하고 물 모이는 곳, 낮은 TWI = 급경사 배수 잘 되는 곳

    [호출 예시]
    twi(source="geodata/dem_90.tif", output_name="twi_result")

    twi(source="clipped_dem", output_name="gangneung_twi")

    Args:
        source: DEM 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름 → ns_raster['output_name']

    [주의]
    - 내부적으로 DEM breach → slope → D-infinity SCA → TWI를 순차 실행합니다.
    - 대규모 영역은 먼저 clip_raster로 잘라낸 뒤 사용하세요.
    - 임시 파일은 workspace/twi_temp/ 에 생성됩니다.
    """
    import uuid
    import whitebox
    import rasterio

    da = _get_raster(source)

    # DEM을 임시 파일로 저장 (WhiteboxTools 입력용) — uuid로 동시 실행 충돌 방지
    run_id = uuid.uuid4().hex[:8]
    tmpdir = (_BASE_DIR / "workspace" / f"twi_{run_id}").resolve()
    tmpdir.mkdir(parents=True, exist_ok=True)

    dem_path = tmpdir / "dem_input.tif"
    # WhiteboxTools 호환: nodata를 -9999로 명시 설정
    da_export = da.copy()
    da_export = da_export.rio.write_nodata(-9999)
    da_export = da_export.fillna(-9999)
    da_export.rio.to_raster(str(dem_path))

    # WhiteboxTools 초기화
    wbt = whitebox.WhiteboxTools()
    wbt.set_verbose_mode(False)
    wbt.set_compress_rasters(False)

    # 1. Breach depressions (수문 보정)
    breached_path = tmpdir / "dem_breached.tif"
    wbt.breach_depressions_least_cost(
        dem=str(dem_path), output=str(breached_path), dist=50, fill=True)

    # 2. Slope
    slope_path = tmpdir / "slope.tif"
    wbt.slope(dem=str(breached_path), output=str(slope_path))

    # 3. D-infinity Specific Contributing Area
    sca_path = tmpdir / "sca.tif"
    wbt.d_inf_flow_accumulation(
        i=str(breached_path), output=str(sca_path),
        out_type="Specific Contributing Area")

    # 4. TWI
    twi_path = tmpdir / "twi.tif"
    wbt.wetness_index(
        sca=str(sca_path), slope=str(slope_path), output=str(twi_path))

    # 결과 읽기 → xarray DataArray로 변환
    with rasterio.open(twi_path) as src:
        twi_data = src.read(1).astype(np.float32)
        twi_nodata = src.nodata

    if twi_nodata is not None:
        twi_data = np.where(twi_data == twi_nodata, np.nan, twi_data)

    # 물리적 범위 클리핑
    twi_data = np.clip(twi_data, -5, 30)
    twi_data = np.where(np.isnan(da.values.astype(float)), np.nan, twi_data)

    result_da = da.copy(data=twi_data)
    result_da = result_da.rio.write_nodata(np.nan)

    _save_raster(output_name, result_da)

    # 임시 디렉토리 정리
    import shutil
    shutil.rmtree(tmpdir, ignore_errors=True)

    valid = twi_data[~np.isnan(twi_data)]
    stats_msg = f"min={valid.min():.1f}, max={valid.max():.1f}, mean={valid.mean():.1f}" if len(valid) > 0 else "no valid pixels"

    return f"TWI 완료 → ns_raster['{output_name}'] ({stats_msg}, 높은TWI=물모임, 낮은TWI=배수양호)"


# ============================================================
# 3. ALGEBRA OPERATIONS
# ============================================================

@raster_function(category="algebra")
def raster_calculator(
    source: str,
    operation: str,
    threshold: str = None,
    threshold_min: str = None,
    threshold_max: str = None,
    output_name: str = "calculated",
    fill_value: str = "0"
) -> str:
    """
    래스터 계산기. enum 기반 연산으로 래스터를 처리합니다.

    [언제 사용]
    - "조건에 맞는 영역 추출" → mask_lt, mask_gt, mask_eq, mask_between
    - "두 마스크 조합" → and, or
    - "래스터 산술 연산" → add, subtract, multiply, divide

    [operation 종류]
    단일 래스터 조건 (threshold 필요):
    - mask_lt: A < threshold → 1, 아니면 fill_value
    - mask_gt: A > threshold → 1, 아니면 fill_value
    - mask_lte: A <= threshold → 1, 아니면 fill_value
    - mask_gte: A >= threshold → 1, 아니면 fill_value
    - mask_eq: A == threshold → 1, 아니면 fill_value
    - mask_between: threshold_min <= A <= threshold_max → 1, 아니면 fill_value

    두 래스터 조합 (source에 쉼표로 2개):
    - and: A * B (둘 다 1이면 1)
    - or: max(A, B) (둘 중 하나라도 1이면 1)
    - add: A + B
    - subtract: A - B
    - multiply: A * B (마스크 곱 시 0 유지됨 → 조건부 추출은 mask_value)
    - divide: A / B
    - mask_value: B가 1인 곳만 A 값 유지, 나머지 NaN (★ 조건부 값 추출)
      ⚠️ 순서 주의: source="값래스터,마스크래스터" (A=추출할 값, B=0/1 마스크)

    [fill_value 사용법]
    - fill_value="0" (기본): 조건 미충족 → 0 (분석/통계용, 면적 비율 계산 등)
    - fill_value="nan": 조건 미충족 → NaN (시각화용, 미충족 영역 투명 처리)
    - fill_value="source": 조건 충족 → 원래 값 유지, 미충족 → NaN (값 필터링)

    [호출 예시]
    # mask_value - 남향 영역의 경사도만 추출 (★ 순서: 값,마스크)
    raster_calculator(source="slope,south_mask", operation="mask_value", output_name="south_slope")
    # 잘못된 예: source="south_mask,slope" → B(slope)가 정확히 1인 곳만 선택되어 거의 없음!

    # 경사도 5도 미만 마스크
    raster_calculator(source="slope", operation="mask_lt", threshold="5", output_name="slope_mask")

    # 녹지 마스크 (값이 0보다 큰 영역)
    raster_calculator(source="green_raster", operation="mask_gt", threshold="0", output_name="green_mask")

    # 두 마스크 AND 조합 (경사도 5도 미만 AND 녹지)
    raster_calculator(source="slope_mask, green_mask", operation="and", output_name="result")

    # 고도 100~500m 사이 영역
    raster_calculator(source="dem", operation="mask_between", threshold_min="100", threshold_max="500", output_name="mid_elev")

    # 고도 500m 이상만 시각화 (미충족 영역 투명) ★
    raster_calculator(source="dem", operation="mask_gte", threshold="500", fill_value="nan", output_name="high_elev_mask")

    # 고도 500m 이상 원래 값 유지 (값 필터링) ★
    raster_calculator(source="dem", operation="mask_gte", threshold="500", fill_value="source", output_name="high_elev_values")

    Args:
        source: 래스터 이름 (파일경로 또는 ns_raster 이름). 두 래스터 연산 시 쉼표로 구분
        operation: 연산 종류 (mask_lt, mask_gt, mask_lte, mask_gte, mask_eq, mask_between, and, or, add, subtract, multiply, divide)
        threshold: 단일 임계값 (mask_lt, mask_gt, mask_eq 등에 사용)
        threshold_min: 최소값 (mask_between에 사용)
        threshold_max: 최대값 (mask_between에 사용)
        output_name: 결과 저장 이름
        fill_value: 마스크 연산에서 조건 미충족 시 채울 값 (기본 "0"). "nan"이면 NaN(투명), "source"이면 조건 충족 픽셀은 원래 값 유지

    [주의]
    - fill_value="0": 마스크 연산 결과는 0 또는 1의 이진 래스터
    - fill_value="nan": 조건 미충족 영역이 투명 → 시각화에서 해당 영역만 표시
    - fill_value="source": 조건 충족 픽셀은 원래 값, 미충족은 NaN → 값 기반 시각화에 적합
    - and/or 연산 전에 각 래스터가 마스크(0/1)인지 확인
    """
    VALID_OPS = ["mask_lt", "mask_gt", "mask_lte", "mask_gte", "mask_eq", "mask_between",
                 "and", "or", "add", "subtract", "multiply", "divide", "mask_value"]

    if operation not in VALID_OPS:
        return f"에러: 유효하지 않은 operation '{operation}'. 사용 가능: {VALID_OPS}"

    # 입력 래스터 파싱
    # [FIX] Unicode 정규화 - MCP JSON 파싱 후 NFD/NFC 불일치 방지
    source_names = [unicodedata.normalize('NFC', s.strip()) for s in source.split(',')]
    if not source_names or not source_names[0]:
        return "에러: source가 비어있습니다"

    # 래스터 로드
    rasters = []
    reference_da = None
    nan_mask = None

    for name in source_names[:2]:  # 최대 2개
        try:
            da = _get_raster(name)
        except ValueError as e:
            return f"에러: {str(e)}"

        data = da.values.astype(float)
        rasters.append(data)

        if reference_da is None:
            reference_da = da
            nan_mask = np.isnan(data)
        else:
            if data.shape != nan_mask.shape:
                return (
                    f"에러: 래스터 크기 불일치 - {source_names[0]}={nan_mask.shape}, {name}={data.shape}. "
                    f"동일한 reference_raster로 clip/rasterize 했는지 확인하세요."
                )
            nan_mask = nan_mask | np.isnan(data)

    A = rasters[0]
    B = rasters[1] if len(rasters) > 1 else None

    # fill_value 파싱 및 검증
    _fv = fill_value.strip().lower()
    _VALID_FILL_VALUES = ("0", "nan", "source")
    if _fv not in _VALID_FILL_VALUES:
        return f"에러: fill_value '{fill_value}'는 유효하지 않습니다. 사용 가능: {_VALID_FILL_VALUES}"
    _fill_nan = _fv == "nan"
    _fill_source = _fv == "source"
    _false_val = np.nan if (_fill_nan or _fill_source) else 0

    # 연산 실행
    try:
        if operation == "mask_lt":
            if threshold is None:
                return "에러: mask_lt는 threshold가 필요합니다"
            cond = A < float(threshold)
            result = np.where(cond, A if _fill_source else 1, _false_val).astype(float)

        elif operation == "mask_gt":
            if threshold is None:
                return "에러: mask_gt는 threshold가 필요합니다"
            cond = A > float(threshold)
            result = np.where(cond, A if _fill_source else 1, _false_val).astype(float)

        elif operation == "mask_lte":
            if threshold is None:
                return "에러: mask_lte는 threshold가 필요합니다"
            cond = A <= float(threshold)
            result = np.where(cond, A if _fill_source else 1, _false_val).astype(float)

        elif operation == "mask_gte":
            if threshold is None:
                return "에러: mask_gte는 threshold가 필요합니다"
            cond = A >= float(threshold)
            result = np.where(cond, A if _fill_source else 1, _false_val).astype(float)

        elif operation == "mask_eq":
            if threshold is None:
                return "에러: mask_eq는 threshold가 필요합니다"
            cond = A == float(threshold)
            result = np.where(cond, A if _fill_source else 1, _false_val).astype(float)

        elif operation == "mask_between":
            if threshold_min is None or threshold_max is None:
                return "에러: mask_between은 threshold_min과 threshold_max가 필요합니다"
            cond = (A >= float(threshold_min)) & (A <= float(threshold_max))
            result = np.where(cond, A if _fill_source else 1, _false_val).astype(float)

        elif operation == "and":
            if B is None:
                return "에러: and 연산은 두 개의 래스터가 필요합니다 (source에 쉼표로 구분)"
            result = (A * B).astype(float)

        elif operation == "or":
            if B is None:
                return "에러: or 연산은 두 개의 래스터가 필요합니다"
            result = np.maximum(A, B).astype(float)

        elif operation == "add":
            if B is None:
                return "에러: add 연산은 두 개의 래스터가 필요합니다"
            result = (A + B).astype(float)

        elif operation == "subtract":
            if B is None:
                return "에러: subtract 연산은 두 개의 래스터가 필요합니다"
            result = (A - B).astype(float)

        elif operation == "multiply":
            if B is None:
                return "에러: multiply 연산은 두 개의 래스터가 필요합니다"
            result = (A * B).astype(float)

        elif operation == "divide":
            if B is None:
                return "에러: divide 연산은 두 개의 래스터가 필요합니다"
            result = np.divide(A, B, where=B!=0, out=np.full_like(A, np.nan)).astype(float)

        elif operation == "mask_value":
            if B is None:
                return "에러: mask_value 연산은 두 개의 래스터가 필요합니다 (source=\"값래스터,마스크\")"
            # B가 1인 곳만 A 값 유지, 나머지는 NaN
            result = np.where(B == 1, A, np.nan).astype(float)

            # NoData 100% 체크 - 인자 순서 오류 힌트
            valid_count = np.sum(~np.isnan(result))
            if valid_count == 0:
                return (
                    f"⚠️ mask_value 결과가 비어있습니다 (NoData 100%)\n\n"
                    f"[원인] 인자 순서가 반대일 가능성이 높습니다.\n"
                    f"  현재: source=\"{source}\" (A={source_names[0]}, B={source_names[1]})\n"
                    f"  B=1인 곳만 A값 유지 → B(마스크)가 값 래스터면 B==1인 픽셀이 거의 없음\n\n"
                    f"[해결] 순서를 반대로: source=\"{source_names[1]},{source_names[0]}\"\n"
                    f"  올바른 순서: source=\"값래스터,마스크래스터\" (A=추출할 값, B=0/1 마스크)"
                )

    except Exception as e:
        return f"에러: 연산 실패 - {str(e)}"

    # NaN 복원
    result = result.astype(np.float32)
    if nan_mask is not None:
        result[nan_mask] = np.nan

    # 전부 NaN 경고 (fill_value="nan"/"source" 사용 시)
    if (_fill_nan or _fill_source) and operation.startswith("mask_") and operation != "mask_value":
        valid_count = np.sum(~np.isnan(result))
        if valid_count == 0:
            return (
                f"⚠️ 마스크 결과가 비어있습니다 (조건 충족 픽셀 0개)\n\n"
                f"  연산: {operation}, threshold: {threshold or f'{threshold_min}~{threshold_max}'}\n"
                f"  fill_value: {fill_value}\n"
                f"  → threshold 값이 데이터 범위를 벗어났을 수 있습니다.\n"
                f"  → 데이터의 실제 값 범위를 raster_statistics로 확인하세요."
            )

    result_da = reference_da.copy(data=result)
    result_da = result_da.rio.write_nodata(np.nan)
    # [FIX 2026-01-22] CRS 명시적 복사 - copy()가 rioxarray CRS를 보존하지 않을 수 있음
    if reference_da.rio.crs:
        result_da = result_da.rio.write_crs(reference_da.rio.crs)

    _save_raster(output_name, result_da)

    # 결과 설명 생성
    if operation == "mask_value":
        op_desc = "B=1인 곳만 A 값 유지, 나머지 NaN"
    elif operation.startswith("mask_"):
        if _fill_source:
            true_label = "원래 값"
            false_label = "NaN"
        elif _fill_nan:
            true_label = "1"
            false_label = "NaN"
        else:
            true_label = "1"
            false_label = "0"
        if operation == "mask_between":
            op_desc = f"{threshold_min} <= A <= {threshold_max} → {true_label}, else {false_label}"
        else:
            op_symbol = {"mask_lt": "<", "mask_gt": ">", "mask_lte": "<=", "mask_gte": ">=", "mask_eq": "=="}[operation]
            op_desc = f"A {op_symbol} {threshold} → {true_label}, else {false_label}"
    else:
        op_desc = f"A {operation} B"

    return _format_raster_result(
        "raster_calculator",
        output_name,
        result_da,
        f"  연산: {operation}\n  설명: {op_desc}"
    )


@raster_function(category="algebra")
def raster_log_transform(
    source: str,
    method: str = "log10",
    output_name: str = "raster_log"
) -> str:
    """
    래스터 값 로그 변환. (값 자체 변환)

    [언제 사용]
    - 값의 동적 범위가 크거나 분포가 치우친 래스터 변환
    - 단순 시각화 로그가 아니라 실제 값을 변환해야 할 때

    [호출 예시]
    raster_log_transform(source="dem", method="log10", output_name="dem_log10")

    Args:
        source: 입력 래스터 (파일 경로 또는 ns_raster 이름)
        method: 변환 방식 (log, log10, log1p)
        output_name: 결과 저장 이름 → ns_raster['output_name']

    [주의]
    - log/log10: 0 이하 값은 NaN 처리
    - log1p: -1 이하 값은 NaN 처리
    """
    try:
        da = _get_raster(source)
        method = (method or "").lower().strip()

        if method not in {"log", "log10", "log1p"}:
            return (
                "에러: method는 log, log10, log1p 중 하나여야 합니다.\n"
                "[예시] method='log10'"
            )

        if method in {"log", "log10"}:
            invalid_mask = (~np.isnan(da)) & (da <= 0)
            da_valid = da.where(da > 0)
            out = np.log(da_valid) if method == "log" else np.log10(da_valid)
        else:  # log1p
            invalid_mask = (~np.isnan(da)) & (da <= -1)
            da_valid = da.where(da > -1)
            out = np.log1p(da_valid)

        out = out.rio.write_nodata(np.nan)
        _save_raster(output_name, out)

        invalid_count = invalid_mask.sum()
        invalid_count = int(invalid_count.item()) if hasattr(invalid_count, "item") else int(invalid_count)

        return f"raster_log_transform 완료 → ns_raster['{output_name}'] (method={method}, invalid={invalid_count})"

    except Exception as e:
        return (
            f"에러 [raster_log_transform]: {str(e)}\n"
            "[힌트] source는 ns_raster 이름 또는 tif 파일 경로로 입력하세요."
        )


@raster_function(category="algebra")
def normalize(
    source: str,
    output_name: str = "normalized",
    min_val: float = 0.0,
    max_val: float = 1.0
) -> str:
    """
    래스터 값을 지정 범위로 정규화(스케일링)합니다.

    [언제 사용]
    - "0~1로 정규화", "0~100 스케일", "값 범위 조정"
    - 여러 래스터를 동일 스케일로 비교할 때
    - 가중치 분석 전처리

    [호출 예시]
    # 0~1 정규화 (기본)
    normalize(source="slope", output_name="slope_norm")

    # 0~100 스케일
    normalize(source="slope", output_name="slope_100", min_val=0, max_val=100)

    Args:
        source: 입력 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름 → ns_raster['output_name']
        min_val: 출력 최소값 (기본 0)
        max_val: 출력 최대값 (기본 1)

    [주의]
    - 원본 최소값 → min_val, 원본 최대값 → max_val로 선형 변환
    - NoData(NaN)는 그대로 유지됨
    - 모든 값이 동일하면 에러 발생
    """
    da = _get_raster(source)

    # 타입 변환 (GLM이 문자열로 전달하는 경우 대비)
    min_val = float(min_val)
    max_val = float(max_val)

    data = da.values.astype(float)

    # nodata 처리
    nodata = da.rio.nodata
    if nodata is not None:
        data = np.where(data == nodata, np.nan, data)

    data_min = np.nanmin(data)
    data_max = np.nanmax(data)

    if data_max == data_min:
        return "에러: 래스터 값이 모두 동일합니다"

    normalized = (data - data_min) / (data_max - data_min) * (max_val - min_val) + min_val

    result_da = da.copy(data=normalized.astype(np.float32))
    result_da = result_da.rio.write_nodata(np.nan)

    _save_raster(output_name, result_da)

    return f"normalize 완료 → ns_raster['{output_name}'] ({data_min:.2f}~{data_max:.2f} → {min_val}~{max_val})"


@raster_function(category="algebra")
def raster_reclassify(
    source: str,
    breaks: str,
    output_name: str = "reclassified"
) -> str:
    """
    래스터 값을 구간별로 새로운 값으로 재분류합니다.

    [언제 사용]
    - "DEM을 고도 등급으로 분류", "경사도를 5단계로 나눠줘"
    - "100m 미만은 1, 100~200m는 2, 200m 이상은 3으로"
    - 연속형 래스터를 범주형으로 변환할 때
    - raster_calculator의 복잡한 where 중첩 대신 사용

    [호출 예시]
    # 기본: 숫자만 (라벨 없음)
    raster_reclassify(source="dem", breaks="0,100,1;100,200,2;200,inf,3", output_name="dem_class")

    # 라벨 포함 (권장): min,max,값,라벨 형식 → visualize_raster에서 자동 적용
    raster_reclassify(source="slope", breaks="0,2,1,완경사;2,5,2,저경사;5,10,3,중경사", output_name="slope_class")
    visualize_raster(source="slope_class")  # labels 자동 적용!
    visualize_stats(source="slope_class_stats", x="label", y="ratio")  # 클래스별 비율 차트!

    Args:
        source: 입력 래스터 (파일 경로 또는 ns_raster 이름)
        breaks: 구간 정의 문자열
                형식1: "min,max,값" (라벨 없음)
                형식2: "min,max,값,라벨" (라벨 포함 - 권장!)
                - 각 구간은 세미콜론(;)으로 구분
                - 구간 범위: min <= value < max
                - 특수값: "inf", "-inf"
                예) "0,2,1,완경사;2,5,2,저경사;5,inf,3,급경사"
        output_name: 결과 저장 이름 → ns_raster['output_name']

    [출력]
    - ns_raster[output_name]: 재분류된 래스터
    - ns[output_name + '_stats']: 클래스별 통계 DataFrame (geometry 없음!)
      컬럼: class, label, pixels, area_m2, area_ha, ratio(%)
      → 사용자 요청 시 visualize_stats로 시각화 가능 (visualize_vector 아님!)

    [주의]
    - 라벨 포함 시 visualize_raster에서 자동 적용됨
    - 구간이 겹치면 나중에 정의된 구간이 우선
    - 어떤 구간에도 속하지 않는 값은 원본값 유지
    - NoData(NaN)는 그대로 유지됨
    - breaks 파싱 에러 시 형식 확인 메시지 반환
    """
    da = _get_raster(source)
    data = da.values.astype(np.float32).copy()
    result = data.copy()

    # 원본 NaN 위치 기록
    nan_mask = np.isnan(data)

    # breaks 파싱 (3개: min,max,값 / 4개: min,max,값,라벨)
    try:
        rules = breaks.split(';')
        parsed_rules = []
        labels_dict = {}  # 라벨 저장용

        for rule in rules:
            rule = rule.strip()
            if not rule:
                continue

            parts = [p.strip() for p in rule.split(',')]
            if len(parts) == 3:
                min_str, max_str, new_str = parts
                label = None
            elif len(parts) == 4:
                min_str, max_str, new_str, label = parts
            else:
                return f"에러: breaks 형식 오류. 'min,max,값' 또는 'min,max,값,라벨' 형식. 여러 구간은 세미콜론(;)으로 구분. 예: '0,2,1;2,5,2;5,inf,3' 문제: '{rule}'"

            # 특수값 처리
            if min_str.lower() == '-inf':
                min_val = -np.inf
            else:
                min_val = float(min_str)

            if max_str.lower() == 'inf':
                max_val = np.inf
            else:
                max_val = float(max_str)

            new_val = float(new_str)
            parsed_rules.append((min_val, max_val, new_val))

            # 라벨 저장
            if label:
                labels_dict[str(int(new_val))] = label

        if not parsed_rules:
            return "에러: 유효한 분류 규칙이 없습니다. breaks 형식을 확인하세요."

        # 규칙 적용 (순서대로, 나중 규칙이 우선)
        for min_val, max_val, new_val in parsed_rules:
            mask = (data >= min_val) & (data < max_val) & (~nan_mask)
            result[mask] = new_val

    except ValueError as e:
        return f"에러: breaks 값 파싱 실패. 숫자 형식을 확인하세요. ({e})"
    except Exception as e:
        return f"에러: breaks 처리 중 오류 발생. ({e})"

    # NaN 복원
    result[nan_mask] = np.nan

    # 결과 저장
    result_da = da.copy(data=result)
    result_da = result_da.rio.write_nodata(np.nan)
    _save_raster(output_name, result_da)

    # 라벨 정보 저장 (있으면)
    if labels_dict:
        ns_raster_labels[output_name] = labels_dict

    # 클래스별 통계 계산 및 ns에 DataFrame 저장
    import pandas as pd
    valid_mask = ~np.isnan(result)
    valid_data = result[valid_mask]
    unique_vals, counts = np.unique(valid_data, return_counts=True)

    # 픽셀 크기로 면적 계산 (m² 단위)
    try:
        res = result_da.rio.resolution()
        pixel_area = abs(res[0] * res[1])  # m²
    except:
        pixel_area = 1.0  # 해상도 정보 없으면 픽셀 수로

    # 라벨 조회: 현재 호출에서 없으면 기존 저장된 라벨 사용
    final_labels = labels_dict if labels_dict else ns_raster_labels.get(output_name, {})

    total_pixels = counts.sum()
    stats_data = []
    for val, cnt in zip(unique_vals, counts):
        int_val = int(val)
        label = final_labels.get(str(int_val), f"클래스{int_val}")
        area_m2 = cnt * pixel_area
        ratio = (cnt / total_pixels) * 100
        stats_data.append({
            "class": int_val,
            "label": label,
            "pixels": int(cnt),
            "area_m2": round(area_m2, 2),
            "area_ha": round(area_m2 / 10000, 2),
            "ratio": round(ratio, 2)
        })

    stats_df = pd.DataFrame(stats_data)

    # ns에 저장 (visualize_stats에서 사용 가능)
    stats_name = f"{output_name}_stats"
    ns_vector = _get_vector_ns()
    if ns_vector is not None:
        ns_vector[stats_name] = stats_df

    # 결과 요약
    unique_count = len(unique_vals)

    result_msg = (
        f"✅ raster_reclassify 완료 → ns_raster['{output_name}'] [래스터]\n"
        f"📊 분류 결과: {unique_count}개 클래스\n"
        f"🔧 적용 규칙: {len(parsed_rules)}개 구간"
    )

    if labels_dict:
        result_msg += f"\n🏷️ 라벨: {labels_dict} (visualize_raster에서 자동 적용)"

    if ns_vector is not None:
        result_msg += f"\n📈 클래스통계 → ns['{stats_name}'] [DataFrame] (사용자 요청 시 visualize_stats로 시각화 가능)"
        result_msg += f"\n   컬럼: class, label, pixels, area_m2, area_ha, ratio(%)"

    return result_msg


# ============================================================
# 4. CONVERSION OPERATIONS
# ============================================================

@raster_function(category="conversion")
def rasterize(
    vector_source: str,
    value_column: str = None,
    cell_size: float = None,
    reference_raster: str = None,
    output_name: str = "rasterized",
    background_value: str | None = None,
) -> str:
    """
    벡터를 래스터로 변환합니다.

    [언제 사용]
    - "벡터를 래스터로", "폴리곤 래스터화"
    - 벡터 속성값을 래스터 연산에 사용할 때
    - 마스크 래스터 생성
    - 다른 래스터와 연산하기 위해 동일한 크기/해상도로 변환

    [호출 예시]
    # 토지이용을 래스터로 변환 (코드값 사용)
    rasterize(vector_source="landuse", value_column="LU_CODE", output_name="landuse_raster")

    # 영역만 마스크로 (값=1)
    rasterize(vector_source="seoul_boundary", output_name="seoul_mask")

    # 버퍼 내부=5, 밖=1 (침수 취약성 등 다중 래스터 합산 시 NaN 방지)
    rasterize(vector_source="river_buf", value_column="5", reference_raster="slope", background_value="1", output_name="river_class")

    # 기존 래스터와 동일한 extent/resolution으로 변환 (래스터 연산 시 필수!)
    rasterize(vector_source="green_area", reference_raster="slope_raster", output_name="green_mask")

    Args:
        vector_source: 벡터 데이터 (파일 경로 또는 ns['이름'])
        value_column: 래스터 값으로 사용할 컬럼 (없으면 1로 채움)
        cell_size: 셀 크기 (미터, 없으면 자동=범위/500). reference_raster 지정 시 무시됨
        reference_raster: 참조 래스터 (ns_raster['이름']). 지정하면 동일한 extent/resolution 사용
        output_name: 결과 저장 이름 → ns_raster['output_name']
        background_value: 벡터 영역 밖의 배경값. 없으면 0(NoData). 숫자를 지정하면
                         해당 값으로 채우고 NoData를 NaN으로 설정 (다중 래스터 합산 시 NaN 전파 방지)

    [주의]
    - background_value 미지정 시: 영역 밖은 0(NoData)으로 채워짐
    - background_value 지정 시: 영역 밖은 해당 값으로 채워짐 (NoData 아님)
    - cell_size 작을수록 정밀하지만 메모리 증가
    - 숫자형 컬럼만 value_column으로 사용 가능
    - **다른 래스터와 raster_calculator로 연산할 때는 반드시 reference_raster를 지정하세요!**
    """
    from rasterio import features
    import rasterio

    # 벡터 로드 (geodata/ 폴더 자동 탐색)
    gdf = _get_vector_gdf(vector_source)
    if gdf is None:
        try:
            from tools.common.ns_hint import format_available_sources_hint
            hint = format_available_sources_hint("vector")
        except Exception:
            ns_vector = _get_vector_ns()
            available = list(ns_vector.keys())[:10] if ns_vector else []
            hint = f"사용 가능한 벡터 데이터: {available if available else '(없음)'}"
        return f"에러: '{vector_source}'를 찾을 수 없습니다.\n{hint}"

    # reference_raster가 지정된 경우 해당 래스터의 extent/resolution 사용
    if reference_raster:
        try:
            ref_da = _get_raster(reference_raster)
        except ValueError as e:
            try:
                from tools.common.ns_hint import format_available_sources_hint
                hint = format_available_sources_hint("raster")
            except Exception:
                hint = f"사용 가능한 래스터: {list(ns_raster.keys())[:10]}"
            return f"에러: 참조 래스터 '{reference_raster}'를 찾을 수 없습니다 - {str(e)}\n{hint}"

        # 참조 래스터의 정보 추출
        height, width = ref_da.shape[-2], ref_da.shape[-1]
        transform = ref_da.rio.transform()
        bounds = ref_da.rio.bounds()

        # CRS 맞추기
        if gdf.crs != ref_da.rio.crs:
            gdf = gdf.to_crs(ref_da.rio.crs)

        # cell_size는 참조 래스터에서 추출
        cell_size = transform[0]  # transform.a (pixel width)
    else:
        bounds = gdf.total_bounds  # [minx, miny, maxx, maxy]

        if cell_size is None:
            cell_size = (bounds[2] - bounds[0]) / 500  # 기본 500 픽셀
        else:
            # 타입 변환 (GLM이 문자열로 전달하는 경우 대비)
            cell_size = float(cell_size)

        width = int((bounds[2] - bounds[0]) / cell_size)
        height = int((bounds[3] - bounds[1]) / cell_size)

        transform = rasterio.transform.from_bounds(*bounds, width, height)

    # 래스터화
    # value_column이 숫자 문자열인지 확인 (예: "1", "100" 등)
    fill_value = 1  # 기본값
    use_column = False
    value_mapping = None  # 문자열→숫자 매핑 (범례용)

    if value_column:
        if value_column in gdf.columns:
            use_column = True
            # 문자열 컬럼인 경우 자동으로 숫자 인코딩
            col_dtype = gdf[value_column].dtype
            if col_dtype == 'object' or str(col_dtype) == 'string':
                # 고유값 추출 후 숫자 매핑 (1부터 시작)
                unique_vals = gdf[value_column].dropna().unique().tolist()
                value_mapping = {v: i+1 for i, v in enumerate(sorted(unique_vals, key=str))}
                # 매핑 적용한 임시 컬럼 생성
                gdf = gdf.copy()
                gdf['_rasterize_code'] = gdf[value_column].map(value_mapping).fillna(0)
                value_column = '_rasterize_code'
        else:
            # 숫자 문자열인지 확인
            try:
                fill_value = float(value_column)
                # 정수면 정수로 변환
                if fill_value == int(fill_value):
                    fill_value = int(fill_value)
            except ValueError:
                # 컬럼이 없고 숫자도 아닌 경우 경고
                available_cols = [c for c in gdf.columns if c != 'geometry'][:5]
                return (
                    f"⚠️ 에러: value_column='{value_column}'이(가) 컬럼 목록에 없습니다.\n"
                    f"[해결 방법]\n"
                    f"  - 사용 가능한 컬럼: {available_cols}\n"
                    f"  - 마스크 생성(모든 피쳐=1): value_column을 생략하거나 value_column=\"1\""
                )

    if use_column:
        shapes = ((geom, value) for geom, value in zip(gdf.geometry, gdf[value_column]))
    else:
        shapes = ((geom, fill_value) for geom in gdf.geometry)

    # background_value 처리
    _bg_val = 0
    _has_bg = False
    if background_value is not None:
        try:
            _bg_val = float(background_value)
            _has_bg = True
        except (ValueError, TypeError):
            pass

    rasterized = features.rasterize(
        shapes=shapes,
        out_shape=(height, width),
        transform=transform,
        fill=_bg_val,
        dtype=np.float32
    )

    # xarray DataArray 생성
    if reference_raster:
        # 참조 래스터의 좌표를 그대로 사용
        x_coords = ref_da.coords['x'].values
        y_coords = ref_da.coords['y'].values
        out_crs = ref_da.rio.crs
    else:
        # 새 좌표 생성
        x_coords = np.linspace(bounds[0] + cell_size/2, bounds[2] - cell_size/2, width)
        y_coords = np.linspace(bounds[3] - cell_size/2, bounds[1] + cell_size/2, height)
        out_crs = gdf.crs

    result_da = xr.DataArray(
        rasterized,
        dims=['y', 'x'],
        coords={'y': y_coords, 'x': x_coords}
    )
    result_da = result_da.rio.write_crs(out_crs)
    result_da = result_da.rio.write_transform(transform)
    if _has_bg:
        # background_value 지정 시: 배경은 실제 값이므로 NoData는 NaN으로 설정
        result_da = result_da.rio.write_nodata(np.nan)
    else:
        # 기본: 0이 NoData
        result_da = result_da.rio.write_nodata(0)

    _save_raster(output_name, result_da)

    ref_info = f", reference='{reference_raster}'" if reference_raster else ""
    result_msg = f"rasterize 완료 → ns_raster['{output_name}'] (shape: {height}x{width}, cell_size: {cell_size:.6f}{ref_info})"

    # 문자열 컬럼 인코딩 시 범례 정보 추가
    if value_mapping:
        legend_lines = [f"  {code}: {label}" for label, code in sorted(value_mapping.items(), key=lambda x: x[1])]
        legend_str = "\n".join(legend_lines[:10])  # 최대 10개
        if len(value_mapping) > 10:
            legend_str += f"\n  ... 외 {len(value_mapping) - 10}개"
        result_msg += f"\n\n📋 값 범례 (문자열 → 숫자 자동 인코딩):\n{legend_str}"
        result_msg += f"\n\n💡 raster_calculator로 마스킹 시 숫자 코드 사용 (예: mask_eq, threshold={list(value_mapping.values())[0]})"

    return result_msg


@raster_function(category="conversion")
def vectorize(
    source: str,
    output_name: str = "vectorized"
) -> str:
    """
    래스터를 벡터(폴리곤)로 변환합니다.

    [언제 사용]
    - "래스터를 폴리곤으로", "벡터로 변환"
    - 래스터 분석 결과를 벡터로 내보낼 때
    - 등급 분류 결과를 폴리곤으로 만들 때

    [호출 예시]
    # 경사도 등급 래스터를 폴리곤으로
    vectorize(source="slope_class", output_name="slope_polygons")

    # 토지피복 래스터를 폴리곤으로
    vectorize(source="landcover_raster", output_name="landcover_poly")

    Args:
        source: 입력 래스터 (파일 경로 또는 ns_raster 이름)
        output_name: 결과 저장 이름 → ns_vector['output_name']

    [주의]
    - 결과는 ns_vector(벡터 namespace)에 저장됨
    - 동일 값 인접 셀들이 하나의 폴리곤으로 병합
    - 값은 'value' 컬럼에 저장됨
    - NoData 영역은 제외됨
    """
    from rasterio import features
    from shapely.geometry import shape

    da = _get_raster(source)

    # NaN 처리: int32로 캐스팅 전에 NaN을 특정 값으로 대체
    data = da.values.astype(float)
    nodata_val = -9999
    data = np.where(np.isnan(data), nodata_val, data)
    data = data.astype(np.int32)

    transform = da.rio.transform()
    crs = da.rio.crs

    # 벡터화 (nodata_val 영역 제외)
    shapes = features.shapes(data, mask=(data != nodata_val), transform=transform)

    geometries = []
    values = []
    for geom, value in shapes:
        geometries.append(shape(geom))
        values.append(value)

    gdf = gpd.GeoDataFrame({'value': values, 'geometry': geometries}, crs=crs)

    # 벡터 namespace에 저장
    try:
        # 같은 tools 폴더 내의 vector 모듈에서 ns 가져오기
        try:
            from .vector import ns as ns_vector
        except ImportError:
            # 직접 실행 시 (python tools/raster.py)
            from vector import ns as ns_vector

        ns_vector[output_name] = gdf

        # 결과 미리보기 추가
        if len(gdf) > 0:
            preview_cols = [c for c in gdf.columns if c != 'geometry'][:8]
            preview = gdf[preview_cols].head(5).to_string(index=False)
            return (
                f"vectorize 완료 → ns['{output_name}'] ({len(gdf)}개 폴리곤)\n"
                f"미리보기:\n{preview}"
            )
        else:
            return f"vectorize 완료 → ns['{output_name}'] (0개 폴리곤)"
    except ImportError:
        return f"vectorize 완료 (벡터 namespace 저장 실패, {len(gdf)}개 폴리곤)"


# ============================================================
# 5. ZONAL OPERATIONS
# ============================================================

@raster_function(category="zonal")
def zonal_statistics(
    zone_source: str,
    value_source: str,
    stats: str = "mean",
    method: str = "individual",
    output_name: str = "zonal_stats",
    **kwargs
) -> str:
    """
    벡터 영역별 래스터 통계를 계산합니다.

    ⚠️ 파라미터 주의: source 아님! → zone_source(벡터) + value_source(래스터)

    [언제 사용]
    - "시군구별 평균 고도", "유역별 경사도", "구별 통계"
    - 폴리곤 영역 내 래스터 값의 통계를 구할 때
    - 벡터-래스터 교차 분석

    [호출 예시]
    # 시군구별 평균 고도 (개별 폴리곤)
    zonal_statistics(zone_source="sigungu", value_source="geodata/dem_90.tif", stats="mean", method="individual")

    # 서울시 주거지역 전체 평균 고도 (전체 통합)
    zonal_statistics(zone_source="residential_areas", value_source="geodata/dem_90.tif", stats="mean", method="global")

    # 토지이용 유형별 평균 고도 (그룹별 통합)
    zonal_statistics(zone_source="landuse", value_source="geodata/dem_90.tif", stats="mean", method="group_by_LANDUSE")

    # ⭐ 여러 통계를 한번에 계산 (고도 분포 분석 등)
    zonal_statistics(zone_source="steep_areas", value_source="geodata/dem_90.tif", stats="all")
    # → zonal_mean, zonal_min, zonal_max, zonal_std 컬럼 모두 생성

    Args:
        zone_source: 영역 벡터 (파일 경로 "geodata/xxx.gpkg" 또는 ns이름 "filtered_data")
        value_source: 값 래스터 (파일 경로 "geodata/xxx.tif" 또는 ns_raster이름 "clipped_dem")
        stats: 통계 종류 - all, mean, sum, min, max, std, count, median
            ⚠️ 여러 통계가 필요하면 stats="all" 사용 (mean,min,max,std 한번에 계산)
        method: 집계 방식
            - "individual": 각 폴리곤별 통계 (기본값, 폴리곤 500개 초과시 차단)
            - "global": 전체 영역을 하나로 합쳐서 단일 통계 반환 (빠름)
            - "group_by_컬럼명": 컬럼 값으로 그룹화하여 그룹별 통계 (예: "group_by_LANDUSE")
        output_name: 결과 저장 이름 → ns_vector['output_name']

    [주의]
    - 결과는 ns_vector에 저장
    - stats="all": zonal_mean, zonal_min, zonal_max, zonal_std 컬럼 모두 생성
    - method="individual": 원본 벡터 + zonal_{stats} 컬럼 추가 (폴리곤 수 유지)
    - method="global": 단일 행 반환 (전체 영역 통계)
    - method="group_by_X": 그룹 수만큼 행 반환 (X 컬럼 + zonal_{stats})
    - mean 통계시 면적 가중 평균 적용 (정확한 계산)

    [유사 함수 구분]
    - ⚠️ 이 함수: 영역 내 **래스터 값** 통계 (고도, 경사도, 토지피복 등)
    - zonal_statistics_vector: 영역 내 **벡터 속성** 통계 (관정 개수, 인구 합 등)
    """
    from rasterio.features import geometry_mask
    from shapely.ops import unary_union

    # 잘못된 파라미터명 감지 (source 등)
    if kwargs:
        bad_params = list(kwargs.keys())
        return (
            f"⚠️ 잘못된 파라미터: {bad_params}\n"
            f"[이 함수의 파라미터]\n"
            f"  - zone_source: 영역 벡터 (폴리곤)\n"
            f"  - value_source: 값 래스터 (.tif)\n"
            f"  ※ 'source'가 아닙니다!\n\n"
            f"[올바른 사용법]\n"
            f"  zonal_statistics(zone_source='buffer', value_source='dem_90.tif', stats='mean')"
        )

    # 입력 검증: 콤마로 여러 값 입력 시 all 사용 안내
    if ',' in stats:
        return (
            f"⚠️ stats에 여러 값을 입력할 수 없습니다: '{stats}'\n"
            f"💡 여러 통계가 필요하면 stats='all' 사용하세요!\n"
            f"   → zonal_mean, zonal_min, zonal_max, zonal_std 컬럼이 한번에 생성됩니다."
        )

    # 유효한 stats 값 검증
    valid_stats = ["all", "mean", "sum", "min", "max", "std", "count", "median"]
    if stats not in valid_stats:
        return (
            f"⚠️ 잘못된 stats 값: '{stats}'\n"
            f"💡 사용 가능: {valid_stats}\n"
            f"💡 여러 통계가 필요하면 stats='all' 사용 (mean,min,max,std 한번에)"
        )

    # 벡터 로드 (geodata/ 폴더 자동 탐색)
    zones = _get_vector_gdf(zone_source)
    if zones is None:
        try:
            from tools.common.ns_hint import format_available_sources_hint
            hint = format_available_sources_hint("vector")
        except Exception:
            ns_vector = _get_vector_ns()
            available = list(ns_vector.keys())[:10] if ns_vector else []
            hint = f"사용 가능한 벡터 데이터: {available if available else '(없음)'}"
        return f"에러: '{zone_source}'를 찾을 수 없습니다.\n{hint}"

    # 래스터 로드
    da = _get_raster(value_source)
    data = da.values.astype(float)
    transform = da.rio.transform()
    nodata = da.rio.nodata

    # CRS 맞추기
    if zones.crs != da.rio.crs:
        zones = zones.to_crs(da.rio.crs)

    if nodata is not None:
        data = np.where(data == nodata, np.nan, data)

    def calc_stat(masked_data, stat_type):
        """통계 계산 헬퍼"""
        if len(masked_data) == 0 or np.all(np.isnan(masked_data)):
            return np.nan
        if stat_type == "mean":
            return np.nanmean(masked_data)
        elif stat_type == "sum":
            return np.nansum(masked_data)
        elif stat_type == "min":
            return np.nanmin(masked_data)
        elif stat_type == "max":
            return np.nanmax(masked_data)
        elif stat_type == "std":
            return np.nanstd(masked_data)
        elif stat_type == "count":
            return np.sum(~np.isnan(masked_data))
        elif stat_type == "median":
            return np.nanmedian(masked_data)
        return np.nan

    # stats="all"이면 모든 통계 계산
    if stats == "all":
        stat_types = ["mean", "min", "max", "std"]
        stats_cols = [f'zonal_{s}' for s in stat_types]
    else:
        stat_types = [stats]
        stats_cols = [f'zonal_{stats}']

    # === method 분기 처리 ===
    if method == "global":
        # 전체 영역을 하나로 dissolve
        dissolved_geom = unary_union(zones.geometry)
        mask = geometry_mask([dissolved_geom], out_shape=data.shape, transform=transform, invert=True)
        masked_data = data[mask]

        # 단일 행 GeoDataFrame 생성
        result_dict = {'zone': ['전체'], 'geometry': [dissolved_geom]}
        for st, col in zip(stat_types, stats_cols):
            result_dict[col] = [calc_stat(masked_data, st)]
        result_gdf = gpd.GeoDataFrame(result_dict, crs=zones.crs)

    elif method.startswith("group_by_"):
        # 그룹별 dissolve
        group_col = method[9:]  # "group_by_" 제거
        if group_col not in zones.columns:
            return f"에러: '{group_col}' 컬럼이 없습니다. 사용 가능: {list(zones.columns)}"

        grouped = zones.dissolve(by=group_col, as_index=False)

        # 각 통계별 결과 저장
        all_results = {col: [] for col in stats_cols}
        for idx, row in grouped.iterrows():
            mask = geometry_mask([row.geometry], out_shape=data.shape, transform=transform, invert=True)
            masked_data = data[mask]
            for st, col in zip(stat_types, stats_cols):
                all_results[col].append(calc_stat(masked_data, st))

        result_gdf = grouped[[group_col, 'geometry']].copy()
        for col in stats_cols:
            result_gdf[col] = all_results[col]

    else:  # individual (기본값)
        # 폴리곤 수 제한 체크 (병렬화로 제한 상향: 500 → 2000)
        polygon_count = len(zones)
        if polygon_count > 2000:
            return (
                f"⚠️ 폴리곤 수 초과: {polygon_count}개 (제한: 2000개)\n"
                f"→ 타임아웃 방지를 위해 method='global' 또는 method='group_by_컬럼명' 사용을 권장합니다.\n"
                f"예: zonal_statistics(..., method='global') - 전체 영역 단일 통계\n"
                f"예: zonal_statistics(..., method='group_by_LANDUSE') - 유형별 통계"
            )

        # 각 영역별 통계 계산 (병렬 처리)
        def process_zone(geom):
            """단일 zone에 대한 통계 계산"""
            zone_mask = geometry_mask([geom], out_shape=data.shape, transform=transform, invert=True)
            masked_data = data[zone_mask]
            return {st: calc_stat(masked_data, st) for st in stat_types}

        geometries = zones.geometry.tolist()

        # ThreadPoolExecutor로 병렬 처리 (GIL 해제되는 rasterio 연산)
        with ThreadPoolExecutor(max_workers=_N_CORES) as executor:
            zone_results = list(executor.map(process_zone, geometries))

        # 결과 정리
        all_results = {col: [] for col in stats_cols}
        for zone_result in zone_results:
            for st, col in zip(stat_types, stats_cols):
                all_results[col].append(zone_result[st])

        result_gdf = zones.copy()
        for col in stats_cols:
            result_gdf[col] = all_results[col]

    # 벡터 namespace에 저장
    ns_vector = _get_vector_ns()
    if ns_vector is not None:
        ns_vector[output_name] = result_gdf

        # 결과 미리보기 추가
        if len(result_gdf) > 0:
            preview_cols = [c for c in result_gdf.columns if c != 'geometry'][:8]
            # stats 컬럼이 미리보기에 포함되도록
            for col in stats_cols:
                if col not in preview_cols:
                    preview_cols = [col] + preview_cols[:7]
                    break
            preview = result_gdf[preview_cols].head(5).to_string(index=False)
            method_desc = {"global": "전체 통합", "individual": "개별 폴리곤"}.get(method, f"그룹별({method[9:]})")
            stats_desc = "mean,min,max,std" if stats == "all" else stats
            return (
                f"zonal_statistics 완료 → ns_vector['{output_name}'] ({len(result_gdf)}행, {method_desc}, stats={stats_desc})\n"
                f"📊 생성된 컬럼: {stats_cols}\n"
                f"미리보기:\n{preview}"
            )
        else:
            return f"zonal_statistics 완료 → ns_vector['{output_name}'] (0행)"
    else:
        return f"zonal_statistics 완료 (벡터 namespace 저장 실패)"


@raster_function(category="zonal")
def raster_statistics(
    source: str,
    stats: str = "all"
) -> str:
    """
    래스터 전체의 통계값(숫자)을 계산합니다. (NaN 제외)

    [언제 사용]
    - "DEM 최대/최소값은?", "평균 고도", "경사도 범위"
    - 래스터의 **값(숫자)**만 필요할 때
    - 마스킹된 래스터의 통계도 가능
    - **마스킹된 지역의 면적 계산** → stats="count" 사용

    [호출 예시]
    # 전체 통계 (여러 값 필요하면 all 사용)
    raster_statistics(source="geodata/dem_90.tif", stats="all")

    # 단일 통계
    raster_statistics(source="slope_masked", stats="max")

    # 마스킹된 지역의 면적 계산 (픽셀 개수 → 면적 자동 변환)
    raster_statistics(source="slope_masked", stats="count")
    # → 결과: count=12345, area_m2=1234500.0, area_km2=1.2345, pixel_size_m=10.0

    Args:
        source: 입력 래스터 (ns 이름 또는 파일 경로)
        stats: 계산할 통계 (all, max, min, mean, std, sum, count, median). 여러 값 필요시 all 사용

    [출력]
    - 통계값: JSON 형식 (min, max, mean, std 등)
    - 히스토그램 → ns['{source}_hist'] [DataFrame] (geometry 없음!)
      컬럼: bin, center, count, ratio(%)
      → 사용자 요청 시 visualize_stats로 분포 시각화 가능

    [반환값]
    - count 통계 요청 시 자동으로 면적도 함께 반환:
      - count: 유효 픽셀 개수
      - area_m2: 면적 (제곱미터)
      - area_km2: 면적 (제곱킬로미터)
      - pixel_size_m: 픽셀 해상도 (미터)

    [주의]
    - ⚠️ 이 함수는 **값(숫자)**만 반환! **좌표는 반환하지 않음!**
    - "최고점 좌표", "가장 높은 지점 위치" → raster_extract_points 사용!
    """
    da = _get_raster(source)
    data = da.values.astype(float)

    # NaN 제외한 유효 데이터
    valid_data = data[~np.isnan(data)]

    if len(valid_data) == 0:
        return f"에러: '{source}'에 유효한 값이 없습니다 (모두 NaN)"

    # 통계 종류 파싱
    if stats == "all":
        stat_list = ["max", "min", "mean", "std", "sum", "count", "median"]
    else:
        stat_list = [s.strip().lower() for s in stats.split(',')]

    # 픽셀 해상도 계산 (면적 계산용)
    try:
        transform = da.rio.transform()
        pixel_width = abs(transform[0])
        pixel_height = abs(transform[4])
        pixel_area_m2 = pixel_width * pixel_height
    except:
        pixel_area_m2 = None

    results = {}

    for stat in stat_list:
        if stat == "max":
            results["max"] = float(np.nanmax(data))
        elif stat == "min":
            results["min"] = float(np.nanmin(data))
        elif stat == "mean":
            results["mean"] = float(np.nanmean(data))
        elif stat == "std":
            results["std"] = float(np.nanstd(data))
        elif stat == "sum":
            results["sum"] = float(np.nansum(data))
        elif stat == "count":
            results["count"] = int(len(valid_data))
            # 면적 계산 (픽셀 개수 × 픽셀 면적)
            if pixel_area_m2 is not None:
                area_m2 = len(valid_data) * pixel_area_m2
                results["area_m2"] = float(area_m2)
                results["area_km2"] = float(area_m2 / 1_000_000)
                results["pixel_size_m"] = float(pixel_width)
        elif stat == "median":
            results["median"] = float(np.nanmedian(data))
        else:
            results[stat] = f"알 수 없는 통계: {stat}"

    # 최대/최소 위치 정보 추가 (요청한 경우)
    if "max" in stat_list:
        max_idx = np.unravel_index(np.nanargmax(data), data.shape)
        # 좌표 계산
        if 'x' in da.coords and 'y' in da.coords:
            max_x = float(da.coords['x'].values[max_idx[1]] if len(data.shape) == 2 else da.coords['x'].values[max_idx[-1]])
            max_y = float(da.coords['y'].values[max_idx[0]] if len(data.shape) == 2 else da.coords['y'].values[max_idx[-2]])
            results["max_location"] = {"x": max_x, "y": max_y, "row": int(max_idx[0]), "col": int(max_idx[1])}

    if "min" in stat_list:
        min_idx = np.unravel_index(np.nanargmin(data), data.shape)
        if 'x' in da.coords and 'y' in da.coords:
            min_x = float(da.coords['x'].values[min_idx[1]] if len(data.shape) == 2 else da.coords['x'].values[min_idx[-1]])
            min_y = float(da.coords['y'].values[min_idx[0]] if len(data.shape) == 2 else da.coords['y'].values[min_idx[-2]])
            results["min_location"] = {"x": min_x, "y": min_y, "row": int(min_idx[0]), "col": int(min_idx[1])}

    # JSON 형식으로 반환
    import json
    import pandas as pd
    result_str = json.dumps(results, ensure_ascii=False, indent=2)

    # 히스토그램 데이터 생성 및 ns 저장
    n_bins = min(20, max(8, int(np.sqrt(len(valid_data)))))  # x축 라벨 과밀 방지: 최대 20개
    hist_counts, bin_edges = np.histogram(valid_data, bins=n_bins)

    # bin 중심값과 범위 라벨 생성 (짧은 포맷)
    bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
    # bin 폭에 따라 소수점 자릿수 결정 (좁은 bin일수록 자릿수 증가)
    bin_width = bin_edges[1] - bin_edges[0] if len(bin_edges) > 1 else 1
    fmt = ".0f" if bin_width >= 10 else (".1f" if bin_width >= 0.1 else (".2f" if bin_width >= 0.01 else ".3g"))
    bin_labels = [f"{bin_edges[i]:{fmt}}~{bin_edges[i+1]:{fmt}}" for i in range(len(bin_edges)-1)]

    hist_df = pd.DataFrame({
        "bin": bin_labels,
        "center": bin_centers.round(2),
        "count": hist_counts,
        "ratio": (hist_counts / hist_counts.sum() * 100).round(2)
    })

    # ns에 저장
    # source에서 이름 추출 (경로면 파일명만, ns이름이면 그대로)
    source_name = source.split('/')[-1].replace('.tif', '').replace('.TIF', '')
    hist_name = f"{source_name}_hist"

    ns_vector = _get_vector_ns()
    if ns_vector is not None:
        ns_vector[hist_name] = hist_df

    result_msg = f"raster_statistics 완료 → {source}\n{result_str}"

    if ns_vector is not None:
        result_msg += f"\n📊 히스토그램 → ns['{hist_name}'] [DataFrame] (사용자 요청 시 visualize_stats로 시각화 가능)"
        result_msg += f"\n   컬럼: bin, center, count, ratio(%)"
        result_msg += f"\n   예시: visualize_stats(source='{hist_name}', chart_type='bar', x='bin', y='count')"

    return result_msg


@raster_function(category="zonal")
def raster_extract_points(
    source: str,
    mode: str = "max",
    output_name: str = "extracted_points"
) -> str:
    """
    래스터에서 최대/최소값 지점을 포인트로 추출합니다.

    [언제 사용]
    - "가장 높은 지점", "최고점 좌표", "최저점 위치"
    - 래스터에서 극값 위치를 포인트로 만들 때
    - 조건 필터링 후 극값 찾기 (마스킹 → 추출)

    [호출 예시]
    # DEM에서 최고점
    raster_extract_points(source="dem", mode="max", output_name="highest_point")

    # 남향 사면에서 가장 완만한 곳
    # 1) raster_calculator로 남향만 추출: where((A>=135)&(A<=225), B, nan) (A=aspect, B=slope)
    # 2) raster_extract_points("south_slope", "min", "gentlest_south")

    Args:
        source: 입력 래스터 (마스킹된 래스터 가능, NaN 제외됨)
        mode: "max"=최대값 지점, "min"=최소값 지점, "both"=둘 다
        output_name: 결과 저장 이름 → ns_vector['output_name']

    [주의]
    - 결과는 ns_vector에 포인트로 저장 (type, value, geometry 컬럼)
    - NaN 영역은 자동 제외
    - 조건부 추출: raster_calculator로 조건 외 nan 처리 후 사용
    """
    from shapely.geometry import Point

    da = _get_raster(source)
    data = da.values.astype(float)

    # NaN 체크
    valid_mask = ~np.isnan(data)
    if not np.any(valid_mask):
        return f"에러: '{source}'에 유효한 값이 없습니다"

    points = []
    values_list = []
    types = []

    if mode in ["max", "both"]:
        max_idx = np.unravel_index(np.nanargmax(data), data.shape)
        max_val = float(data[max_idx])
        if 'x' in da.coords and 'y' in da.coords:
            max_x = float(da.coords['x'].values[max_idx[1]])
            max_y = float(da.coords['y'].values[max_idx[0]])
            points.append(Point(max_x, max_y))
            values_list.append(max_val)
            types.append("max")

    if mode in ["min", "both"]:
        min_idx = np.unravel_index(np.nanargmin(data), data.shape)
        min_val = float(data[min_idx])
        if 'x' in da.coords and 'y' in da.coords:
            min_x = float(da.coords['x'].values[min_idx[1]])
            min_y = float(da.coords['y'].values[min_idx[0]])
            points.append(Point(min_x, min_y))
            values_list.append(min_val)
            types.append("min")

    if not points:
        return f"에러: 좌표를 추출할 수 없습니다"

    gdf = gpd.GeoDataFrame({
        'type': types,
        'value': values_list,
        'geometry': points
    }, crs=da.rio.crs)

    # 벡터 namespace에 저장
    ns_vector = _get_vector_ns()
    if ns_vector is not None:
        ns_vector[output_name] = gdf

        # 좌표 정보 포함 (LLM이 추가 호출 없이 바로 활용 가능하도록)
        coord_info = []
        for i, (t, v, pt) in enumerate(zip(types, values_list, points)):
            coord_info.append(f"{t}: 값={v:.2f}, 좌표=({pt.x:.2f}, {pt.y:.2f})")
        result_info = " | ".join(coord_info)

        # CRS 정보 추가
        crs_info = f", CRS={gdf.crs}" if gdf.crs else ""
        return f"raster_extract_points 완료 → ns_vector['{output_name}']\n📍 {result_info}{crs_info}"
    else:
        return f"raster_extract_points 완료 (벡터 namespace 저장 실패)"


@raster_function(category="zonal")
def get_raster_value_at_point(
    source: str,
    x: float = None,
    y: float = None,
    point_source: str = None,
    value_column: str = "raster_value",
    output_name: str = None
) -> str:
    """
    특정 좌표 또는 포인트 레이어 위치에서 래스터 값을 조회합니다.

    [중요] point_source에 여러 포인트가 있으면 모든 포인트에서 값을 추출합니다!

    [언제 사용]
    - "서울시청 위치의 고도", "특정 좌표의 경사도"
    - geocode 결과 → 바로 래스터 값 조회 (point_source 사용)
    - 직접 좌표(x, y)로 조회
    - 여러 포인트에서 래스터 값 추출 (예: 관정들의 고도)

    [호출 예시]
    # 방법 1: geocode 결과 활용 (권장!)
    # 1) geocode("서울시청", "city_hall")
    # 2) get_raster_value_at_point(source="geodata/dem_90.tif", point_source="city_hall")

    # 방법 2: 직접 좌표 지정 (EPSG:5186)
    get_raster_value_at_point(source="geodata/dem_90.tif", x=953898, y=1952050)

    # 방법 3: 여러 포인트에서 값 추출 (예: 관정들의 고도)
    get_raster_value_at_point(source="geodata/dem_90.tif", point_source="wells",
                              value_column="elevation", output_name="wells_with_elevation")

    Args:
        source: 입력 래스터 (파일 경로 "geodata/xxx.tif" 또는 ns_raster이름 "clipped_dem")
        x: X 좌표 (EPSG:5186 미터 단위) - point_source가 없을 때 사용
        y: Y 좌표 (EPSG:5186 미터 단위) - point_source가 없을 때 사용
        point_source: 포인트 GeoDataFrame (ns이름) - geocode 결과 등
        value_column: 추출된 값을 저장할 컬럼명 (기본: "raster_value")
        output_name: 결과 저장 이름 (지정 시 ns에 저장, 미지정 시 point_source 덮어쓰기)

    [주의]
    - point_source에 여러 포인트가 있으면 모두 처리하여 value_column에 저장
    - 좌표는 EPSG:5186 (미터 단위)
    - 범위 밖 좌표는 NaN으로 처리
    """
    da = _get_raster(source)
    bounds = da.rio.bounds()  # (minx, miny, maxx, maxy)

    # point_source가 있으면 모든 포인트에서 값 추출
    if point_source is not None:
        try:
            # _get_vector_gdf 사용 (파일 경로 + ns 모두 지원, 캐시 포함)
            gdf = _get_vector_gdf(point_source)
            if gdf is None:
                try:
                    from tools.common.ns_hint import format_available_sources_hint
                    hint = format_available_sources_hint("vector")
                except Exception:
                    hint = ""
                return f"에러: '{point_source}'를 찾을 수 없습니다 (ns 또는 파일)\n{hint}"

            gdf = gdf.copy()
            if len(gdf) == 0:
                return f"에러: '{point_source}'가 비어있습니다"

            # 모든 포인트에서 래스터 값 추출
            values = []
            for idx, row in gdf.iterrows():
                point = row.geometry
                px, py = point.x, point.y

                # 범위 체크
                if not (bounds[0] <= px <= bounds[2] and bounds[1] <= py <= bounds[3]):
                    values.append(np.nan)
                    continue

                try:
                    val = da.sel(x=px, y=py, method='nearest').values
                    values.append(float(val))
                except:
                    values.append(np.nan)

            # 값을 컬럼에 추가
            gdf[value_column] = values

            # 결과 저장 (벡터 ns에 저장)
            save_name = output_name if output_name else point_source
            ns_vector = _get_vector_ns()
            if ns_vector is not None:
                ns_vector[save_name] = gdf

            # 통계 계산
            valid_values = [v for v in values if not np.isnan(v)]
            if valid_values:
                stats_info = f"min={min(valid_values):.2f}, max={max(valid_values):.2f}, mean={np.mean(valid_values):.2f}"
            else:
                stats_info = "모든 값이 NaN"

            return (f"get_raster_value_at_point 완료 → ns['{save_name}']\n"
                    f"📍 {len(gdf)}개 포인트 처리, '{value_column}' 컬럼 추가\n"
                    f"📊 {stats_info}")

        except Exception as e:
            return f"에러: point_source에서 값 추출 실패 - {str(e)}"

    # 단일 좌표로 조회하는 경우
    if x is None or y is None:
        return "에러: x, y 좌표 또는 point_source를 지정해야 합니다"

    # 문자열로 전달된 경우 float로 변환
    try:
        x = float(x)
        y = float(y)
    except (ValueError, TypeError) as e:
        return f"에러: x, y 좌표는 숫자여야 합니다 - x={x}, y={y}"

    # 좌표가 래스터 범위 내에 있는지 확인
    if not (bounds[0] <= x <= bounds[2] and bounds[1] <= y <= bounds[3]):
        return f"에러: 좌표 ({x}, {y})가 래스터 범위 밖입니다. 범위: {bounds}"

    # 가장 가까운 셀 값 추출
    try:
        # xarray의 sel 메서드로 가장 가까운 값 선택
        value = da.sel(x=x, y=y, method='nearest').values
        value = float(value)

        if np.isnan(value):
            return f"좌표 ({x}, {y})의 값: NoData (NaN)"

        return f"좌표 ({x}, {y})의 값: {value:.4f}"
    except Exception as e:
        return f"에러: 값 추출 실패 - {str(e)}"


# ============================================================
# 6. RESAMPLE/CLIP/REPROJECT OPERATIONS
# ============================================================

@raster_function(category="resample")
def resample_raster(
    source: str,
    scale_factor: float = None,
    target_resolution: float = None,
    method: str = "bilinear",
    output_name: str = "resampled"
) -> str:
    """
    래스터 해상도를 변경(리샘플링)합니다.

    [언제 사용]
    - "해상도 변경", "30m를 10m로", "다운샘플링"
    - 여러 래스터의 해상도를 맞출 때
    - 분석 속도 향상을 위한 해상도 감소

    [호출 예시]
    # 2배 확대 (해상도 절반)
    resample_raster(source="dem", scale_factor=2.0, output_name="dem_fine")

    # 특정 해상도로 변경 (30m → 100m)
    resample_raster(source="dem", target_resolution=100, output_name="dem_100m")

    Args:
        source: 입력 래스터 (파일 경로 또는 ns_raster 이름)
        scale_factor: 스케일 배율 (2.0=2배 확대/해상도 절반, 0.5=축소/해상도 2배)
        target_resolution: 목표 해상도 (미터, scale_factor 대신 사용)
        method: "nearest"(범주형), "bilinear"(연속형, 기본), "cubic"(부드러운 보간)
        output_name: 결과 저장 이름 → ns_raster['output_name']

    [주의]
    - scale_factor 또는 target_resolution 중 하나 필수
    - 범주형 데이터(토지이용 등)는 method="nearest" 사용
    - 연속형 데이터(DEM, 경사도)는 method="bilinear" 권장
    """
    from rasterio.enums import Resampling

    da = _get_raster(source)

    res = da.rio.resolution()
    current_res = abs(res[0])

    # 타입 변환 (GLM이 문자열로 전달하는 경우 대비)
    if target_resolution is not None:
        target_resolution = float(target_resolution)
        scale_factor = current_res / target_resolution
    elif scale_factor is not None:
        scale_factor = float(scale_factor)

    if scale_factor is None:
        return "에러: scale_factor 또는 target_resolution을 지정해주세요"

    resampling_methods = {
        "nearest": Resampling.nearest,
        "bilinear": Resampling.bilinear,
        "cubic": Resampling.cubic
    }
    resampling = resampling_methods.get(method, Resampling.bilinear)

    new_width = int(da.rio.width * scale_factor)
    new_height = int(da.rio.height * scale_factor)

    # rioxarray reproject로 리샘플링
    result_da = da.rio.reproject(
        da.rio.crs,
        shape=(new_height, new_width),
        resampling=resampling
    )

    _save_raster(output_name, result_da)

    return f"resample 완료 → ns_raster['{output_name}'] ({da.rio.height}x{da.rio.width} → {new_height}x{new_width})"


@raster_function(category="resample")
def clip_raster(
    source: str,
    mask_source: str,
    output_name: str = "clipped"
) -> str:
    """
    래스터를 벡터 영역으로 자릅니다(클립).

    [언제 사용]
    - "서울시 영역만", "경기도 DEM", "특정 지역만 추출"
    - 래스터를 폴리곤 경계로 잘라낼 때
    - 분석 영역 제한

    [호출 예시]
    # 서울시 경계로 DEM 클립
    clip_raster(source="geodata/dem_90.tif", mask_source="seoul_boundary", output_name="seoul_dem")

    # 유역 영역으로 경사도 클립
    clip_raster(source="slope", mask_source="watershed", output_name="watershed_slope")

    Args:
        source: 입력 래스터 (파일 경로 또는 ns_raster 이름)
        mask_source: 마스크 벡터 (파일 경로 또는 ns['이름'])
        output_name: 결과 저장 이름 → ns_raster['output_name']

    [주의]
    - 벡터-래스터 CRS가 달라도 자동 변환됨
    - 영역 밖은 NaN으로 처리됨
    - 여러 폴리곤이면 전체 영역(union)으로 클립
    """
    da = _get_raster(source)

    # 벡터 로드 (geodata/ 폴더 자동 탐색)
    mask_gdf = _get_vector_gdf(mask_source)
    if mask_gdf is None:
        try:
            from tools.common.ns_hint import format_available_sources_hint
            hint = format_available_sources_hint("vector")
        except Exception:
            ns_vector = _get_vector_ns()
            available = list(ns_vector.keys())[:10] if ns_vector else []
            hint = f"사용 가능한 벡터 데이터: {available if available else '(없음)'}"
        return f"에러: '{mask_source}'를 찾을 수 없습니다.\n{hint}"

    # CRS 맞추기
    if mask_gdf.crs != da.rio.crs:
        mask_gdf = mask_gdf.to_crs(da.rio.crs)

    # 클립 (rioxarray 방식)
    geoms = [g.__geo_interface__ for g in mask_gdf.geometry]
    clipped = da.rio.clip(geoms, mask_gdf.crs, drop=True)

    # 클립 후 NoData → NaN 변환 (경계 밖 자동 처리)
    nodata = clipped.rio.nodata
    if nodata is not None and not np.isnan(nodata):
        data = clipped.values.astype(np.float32)
        data = np.where(data == nodata, np.nan, data)
        clipped = clipped.copy(data=data)
        clipped = clipped.rio.write_nodata(np.nan)

    _save_raster(output_name, clipped)

    # === 클립된 래스터 통계 추가 (추가 호출 없이 바로 활용 가능) ===
    stats_info = ""
    try:
        data = clipped.values.astype(float)
        valid_data = data[~np.isnan(data)]
        if len(valid_data) > 0:
            stats_info = (
                f"\n\n📊 클립된 래스터 통계:\n"
                f"   • 평균: {np.nanmean(data):,.2f}\n"
                f"   • 최소: {np.nanmin(data):,.2f}, 최대: {np.nanmax(data):,.2f}"
            )
    except Exception:
        pass  # 통계 계산 실패 시 무시

    return f"clip_raster 완료 → ns_raster['{output_name}'] (shape: {clipped.shape}){stats_info}"


@raster_function(category="resample")
def reproject_raster(
    source: str,
    target_crs: str,
    output_name: str = "reprojected"
) -> str:
    """
    래스터를 다른 좌표계로 재투영합니다.

    [언제 사용]
    - "EPSG:5186으로 변환", "좌표계 변경"
    - 다른 좌표계의 데이터와 함께 분석할 때
    - 웹 지도용 EPSG:3857 변환

    [호출 예시]
    # WGS84 → 한국 TM 좌표계
    reproject_raster(source="dem_wgs84", target_crs="EPSG:5186", output_name="dem_tm")

    # 웹 메르카토르로 변환
    reproject_raster(source="dem", target_crs="EPSG:3857", output_name="dem_web")

    Args:
        source: 입력 래스터 (파일 경로 또는 ns_raster 이름)
        target_crs: 목표 좌표계 (예: "EPSG:5186", "EPSG:4326", "EPSG:3857")
        output_name: 결과 저장 이름 → ns_raster['output_name']

    [주의]
    - 한국 좌표계: EPSG:5186(TM 중부), EPSG:5179(UTM-K)
    - WGS84: EPSG:4326 (위경도)
    - 웹지도: EPSG:3857 (Web Mercator)
    """
    da = _get_raster(source)

    original_crs = da.rio.crs

    # rioxarray reproject
    result_da = da.rio.reproject(target_crs)

    _save_raster(output_name, result_da)

    return f"reproject_raster 완료 → ns_raster['{output_name}'] ({original_crs} → {target_crs})"


# ============================================================
# Utility Functions (for MCP server)
# ============================================================

def list_raster_functions() -> dict:
    """등록된 모든 래스터 함수 목록 반환 (카테고리별)"""
    result = {}
    for name, info in registry_raster.items():
        category = info.get("category", "general")
        if category not in result:
            result[category] = {}
        result[category][name] = {
            "description": info["description"],
            "parameters": list(info["parameters"].keys())
        }
    return result


def get_raster_function_schema(function_name: str) -> dict:
    """특정 함수의 상세 스키마 반환"""
    if function_name not in registry_raster:
        return {"error": f"함수 '{function_name}'을 찾을 수 없습니다"}

    info = registry_raster[function_name]
    return {
        "name": function_name,
        "description": info["description"],
        "category": info.get("category", "general"),
        "parameters": info["parameters"]
    }


def execute_raster_function(function_name: str, params: dict = None) -> str:
    """함수 실행"""
    if function_name not in registry_raster:
        return f"에러: 함수 '{function_name}'을 찾을 수 없습니다"

    func = registry_raster[function_name]["function"]
    params = params or {}

    try:
        result = func(**params)
        return result
    except Exception as e:
        return f"실행 에러: {type(e).__name__}: {str(e)}"


def list_raster_namespace() -> dict:
    """현재 래스터 namespace 상태 반환"""
    result = {}
    for name, da in ns_raster.items():
        result[name] = {
            "shape": da.shape,
            "dtype": str(da.dtype),
            "crs": str(da.rio.crs),
            "bounds": da.rio.bounds(),
            "resolution": da.rio.resolution()
        }
    return result


@raster_function(category="utility")
def describe_raster(source: str) -> str:
    """
    래스터 데이터의 상세 메타데이터를 조회합니다.

    [언제 사용]
    - "DEM 해상도", "래스터 범위", "좌표계 확인"
    - 래스터 분석 전 데이터 특성 파악
    - 해상도, 범위, 통계 등 종합 정보 필요 시

    [호출 예시]
    # DEM 파일 메타데이터
    describe_raster(source="geodata/dem_90.tif")

    # ns_raster의 경사도 정보
    describe_raster(source="slope")

    Args:
        source: 입력 래스터 (파일 경로 또는 ns_raster 이름)

    [주의]
    - raster_info보다 상세한 정보 반환
    - 크기, 해상도, 범위, CRS, 통계 모두 포함
    - 대용량 래스터도 빠르게 조회 가능
    """
    import json

    da = _get_raster(source)

    # 기본 정보
    bounds = da.rio.bounds()
    resolution = da.rio.resolution()
    crs = da.rio.crs

    # 통계 (샘플링으로 빠르게)
    data = da.values
    valid_data = data[~np.isnan(data)]

    metadata = {
        "source": source,
        "shape": {
            "bands": da.shape[0] if len(da.shape) == 3 else 1,
            "height": da.shape[-2],
            "width": da.shape[-1]
        },
        "resolution": {
            "x": abs(resolution[0]),
            "y": abs(resolution[1]),
            "unit": "meters" if crs and crs.is_projected else "degrees"
        },
        "bounds": {
            "left": bounds[0],
            "bottom": bounds[1],
            "right": bounds[2],
            "top": bounds[3]
        },
        "extent": {
            "width_m": bounds[2] - bounds[0],
            "height_m": bounds[3] - bounds[1]
        },
        "crs": str(crs) if crs else "Unknown",
        "dtype": str(da.dtype),
        "nodata": float(da.rio.nodata) if da.rio.nodata is not None else None,
        "statistics": {
            "min": float(np.nanmin(valid_data)) if len(valid_data) > 0 else None,
            "max": float(np.nanmax(valid_data)) if len(valid_data) > 0 else None,
            "mean": float(np.nanmean(valid_data)) if len(valid_data) > 0 else None,
            "valid_pixels": int(len(valid_data)),
            "total_pixels": int(data.size)
        }
    }

    # 보기 좋은 형태로 출력
    result_lines = [
        f"=== 래스터 메타데이터: {source} ===",
        f"",
        f"[크기]",
        f"  - 밴드 수: {metadata['shape']['bands']}",
        f"  - 높이: {metadata['shape']['height']} pixels",
        f"  - 너비: {metadata['shape']['width']} pixels",
        f"",
        f"[해상도]",
        f"  - X: {metadata['resolution']['x']:.2f} {metadata['resolution']['unit']}",
        f"  - Y: {metadata['resolution']['y']:.2f} {metadata['resolution']['unit']}",
        f"",
        f"[범위 (Bounds)]",
        f"  - 좌(Left): {metadata['bounds']['left']:.2f}",
        f"  - 하(Bottom): {metadata['bounds']['bottom']:.2f}",
        f"  - 우(Right): {metadata['bounds']['right']:.2f}",
        f"  - 상(Top): {metadata['bounds']['top']:.2f}",
        f"  - 가로 범위: {metadata['extent']['width_m']:.2f} m",
        f"  - 세로 범위: {metadata['extent']['height_m']:.2f} m",
        f"",
        f"[좌표계]",
        f"  - CRS: {metadata['crs']}",
        f"",
        f"[데이터]",
        f"  - 타입: {metadata['dtype']}",
        f"  - NoData: {metadata['nodata']}",
        f"  - 유효 픽셀: {metadata['statistics']['valid_pixels']:,} / {metadata['statistics']['total_pixels']:,}",
        f"",
        f"[통계]",
        f"  - 최소: {metadata['statistics']['min']:.2f}" if metadata['statistics']['min'] is not None else "  - 최소: N/A",
        f"  - 최대: {metadata['statistics']['max']:.2f}" if metadata['statistics']['max'] is not None else "  - 최대: N/A",
        f"  - 평균: {metadata['statistics']['mean']:.2f}" if metadata['statistics']['mean'] is not None else "  - 평균: N/A",
    ]

    return "\n".join(result_lines)


def clear_raster_namespace() -> str:
    """래스터 namespace 초기화"""
    ns_raster.clear()
    return "래스터 namespace가 초기화되었습니다"


# ============================================================
# 초기화 시 등록된 함수 확인
# ============================================================

if __name__ == "__main__":
    print("=== 등록된 GIS 래스터 함수 (rioxarray 기반) ===\n")

    funcs = list_raster_functions()
    total = 0

    for category, functions in sorted(funcs.items()):
        print(f"[{category.upper()}]")
        for name, info in sorted(functions.items()):
            params = ", ".join(info["parameters"])
            print(f"  • {name}({params})")
            total += 1
        print()

    print(f"총 {total}개 함수 등록됨")


# ============================================================
# 래스터 분석 확장 도구
# ============================================================


def contour(
    source: str,
    levels=None,
    interval: float = None,
    output_name: str = "contour_lines",
    attribute_name: str = "value",
) -> str:
    """
    래스터에서 등고선(Contour) 벡터를 생성한다.

    Args:
        source: 래스터 데이터 (ns_raster 이름 또는 TIF 파일 경로)
        levels: 등고선 값 리스트 (예: [10, 20, 30]) — 지정 시 interval 무시
        interval: 등고선 간격 (예: 10.0) — levels 미지정 시 사용
        output_name: 결과 ns 이름 (벡터)
        attribute_name: 등고선 값 컬럼명

    Returns:
        실행 결과 메시지
    """
    import rioxarray
    import xarray as xr
    from shapely.geometry import LineString
    import matplotlib.pyplot as plt

    # 래스터 로드
    if source in ns_raster:
        raster = ns_raster[source]
    else:
        resolved = _resolve_file_path(source)
        raster = rioxarray.open_rasterio(resolved)

    # 2D 배열 추출
    data = raster.values
    if data.ndim == 3:
        data = data[0]

    # NaN 제외 범위
    valid = data[np.isfinite(data)]
    if len(valid) == 0:
        return "에러: 래스터에 유효한 값이 없습니다."

    vmin, vmax = float(valid.min()), float(valid.max())

    # levels 결정
    if levels is not None:
        if isinstance(levels, (int, float)):
            levels = list(np.arange(vmin, vmax + levels, levels))
        contour_levels = sorted(levels)
    elif interval is not None:
        contour_levels = list(np.arange(
            np.ceil(vmin / interval) * interval,
            vmax + interval,
            interval
        ))
    else:
        # 기본: 10개 등고선
        contour_levels = list(np.linspace(vmin, vmax, 12)[1:-1])

    if len(contour_levels) == 0:
        return f"에러: 값 범위 [{vmin:.2f}, {vmax:.2f}]에서 등고선을 생성할 수 없습니다."

    # 좌표 그리드
    if hasattr(raster, 'x') and hasattr(raster, 'y'):
        x_coords = raster.x.values
        y_coords = raster.y.values
    else:
        ny, nx = data.shape
        transform = raster.rio.transform()
        x_coords = np.array([transform[2] + transform[0] * (i + 0.5) for i in range(nx)])
        y_coords = np.array([transform[5] + transform[4] * (j + 0.5) for j in range(ny)])

    # matplotlib contour로 등고선 추출
    fig, ax = plt.subplots()
    cs = ax.contour(x_coords, y_coords, data, levels=contour_levels)
    plt.close(fig)

    # contour → LineString 변환 (matplotlib 3.8+ 호환: allsegs 사용)
    lines = []
    values = []
    if hasattr(cs, 'allsegs'):
        # matplotlib 3.8+
        for i, level in enumerate(cs.levels):
            if i < len(cs.allsegs):
                for seg in cs.allsegs[i]:
                    if len(seg) >= 2:
                        lines.append(LineString(seg))
                        values.append(float(level))
    else:
        # 이전 matplotlib (collections 기반)
        for i, level in enumerate(cs.levels):
            if i < len(cs.collections):
                for path in cs.collections[i].get_paths():
                    verts = path.vertices
                    if len(verts) >= 2:
                        lines.append(LineString(verts))
                        values.append(float(level))

    if not lines:
        return f"에러: 등고선이 생성되지 않았습니다. (levels: {contour_levels[:5]}...)"

    # CRS
    crs = raster.rio.crs if hasattr(raster, 'rio') and raster.rio.crs else None

    result_gdf = gpd.GeoDataFrame(
        {attribute_name: values},
        geometry=lines,
        crs=crs,
    )

    # 벡터 ns에 저장
    try:
        from .vector import ns
    except ImportError:
        from vector import ns
    ns[output_name] = result_gdf

    return (
        f"contour 완료 → ns['{output_name}'] ({len(result_gdf)}개 등고선)\n"
        f"값 범위: {min(values):.2f} ~ {max(values):.2f}, "
        f"등고선 수: {len(contour_levels)}\n\n"
        f"📌 [새로 생성된 데이터]\n"
        f"📊 '{output_name}' (벡터): {len(result_gdf)}행, 컬럼=[{attribute_name}]"
    )


def proximity_raster(
    source: str,
    resolution: float = 50.0,
    max_distance: float = None,
    reference: str = None,
    output_name: str = "proximity",
) -> str:
    """
    벡터 피처까지의 거리 래스터를 생성한다.

    각 셀에 "가장 가까운 피처까지 거리(m)"를 채운다.

    Args:
        source: 벡터 레이어 (ns 이름 또는 파일 경로)
        resolution: 출력 래스터 해상도 (미터). reference 미지정 시 사용.
        max_distance: 최대 거리 (미터). 초과 셀은 max_distance로 클램프.
        reference: 기준 래스터 (ns_raster 이름 또는 TIF). 해상도/범위 결정.
        output_name: 결과 ns_raster 이름

    Returns:
        실행 결과 메시지
    """
    import rioxarray
    import xarray as xr
    from rasterio.features import rasterize as rio_rasterize
    from rasterio.transform import from_bounds
    from scipy.ndimage import distance_transform_edt

    # 벡터 로드 — vector.py의 _get_gdf() 사용 (Unicode 정규화, 다양한 형식 지원)
    try:
        from .vector import _get_gdf
    except ImportError:
        from vector import _get_gdf

    try:
        gdf = _get_gdf(source)
    except Exception as e:
        return f"에러: 벡터 데이터 로드 실패 — {e}"

    if len(gdf) == 0:
        return "에러: 벡터 데이터가 비어있습니다."

    # 그리드 범위/해상도 결정 + CRS 통일
    if reference and reference in ns_raster:
        ref = ns_raster[reference]
        transform = ref.rio.transform()
        width = ref.rio.width
        height = ref.rio.height
        bounds = ref.rio.bounds()
        minx, miny, maxx, maxy = bounds
        res_x = abs(transform[0])
        res_y = abs(transform[4])
        # CRS 통일: 벡터를 reference CRS로 재투영
        ref_crs = ref.rio.crs
        if gdf.crs and ref_crs and str(gdf.crs) != str(ref_crs):
            gdf = gdf.to_crs(ref_crs)
    elif reference:
        ref = rioxarray.open_rasterio(_resolve_file_path(reference))
        transform = ref.rio.transform()
        width = ref.rio.width
        height = ref.rio.height
        bounds = ref.rio.bounds()
        minx, miny, maxx, maxy = bounds
        res_x = abs(transform[0])
        res_y = abs(transform[4])
        ref_crs = ref.rio.crs
        if gdf.crs and ref_crs and str(gdf.crs) != str(ref_crs):
            gdf = gdf.to_crs(ref_crs)
    else:
        bounds = gdf.total_bounds
        buf = resolution * 10
        minx, miny, maxx, maxy = bounds[0] - buf, bounds[1] - buf, bounds[2] + buf, bounds[3] + buf
        width = int((maxx - minx) / resolution)
        height = int((maxy - miny) / resolution)
        res_x = resolution
        res_y = resolution

    transform = from_bounds(minx, miny, maxx, maxy, width, height)

    # 벡터 → 이진 래스터 (피처 위치 = 1, 나머지 = 0)
    shapes = [(geom, 1) for geom in gdf.geometry if geom is not None and not geom.is_empty]
    if not shapes:
        return "에러: 유효한 geometry가 없습니다."

    binary = rio_rasterize(
        shapes,
        out_shape=(height, width),
        transform=transform,
        fill=0,
        dtype='uint8',
    )

    # 유클리드 거리 변환
    # binary==0인 셀에 대해 가장 가까운 1까지의 거리 (픽셀 단위)
    dist_pixels = distance_transform_edt(binary == 0)

    # 픽셀 → 미터 변환
    dist_meters = dist_pixels * ((res_x + res_y) / 2)
    dist_meters = dist_meters.astype(np.float32)

    # max_distance 클램프
    if max_distance is not None:
        dist_meters = np.minimum(dist_meters, max_distance)

    # xarray DataArray 생성
    y_coords = np.linspace(maxy - res_y / 2, miny + res_y / 2, height)
    x_coords = np.linspace(minx + res_x / 2, maxx - res_x / 2, width)

    da = xr.DataArray(
        dist_meters[np.newaxis, :, :],
        dims=['band', 'y', 'x'],
        coords={'band': [1], 'y': y_coords, 'x': x_coords},
    )
    out_crs = gdf.crs  # reference가 있으면 이미 재투영된 CRS
    da = da.rio.write_crs(out_crs)
    da = da.rio.write_transform(transform)

    ns_raster[output_name] = da

    stats_str = (
        f"최소: {float(dist_meters.min()):.1f}m, "
        f"최대: {float(dist_meters.max()):.1f}m, "
        f"평균: {float(dist_meters.mean()):.1f}m"
    )

    return (
        f"proximity_raster 완료 → ns_raster['{output_name}'] (shape: {height}×{width})\n"
        f"해상도: {res_x:.1f}m, 거리 통계: {stats_str}\n\n"
        f"📌 [새로 생성된 데이터]\n"
        f"🗺️ '{output_name}' (래스터): shape=({height}, {width}), dtype=float32"
    )


def kde_density(
    source: str,
    resolution: float = 50.0,
    bandwidth: float = None,
    weight_col: str = None,
    clip_source: str = None,
    output_name: str = "kde_density",
) -> str:
    """
    포인트 데이터의 커널 밀도 추정(KDE) 래스터를 생성한다.

    각 셀에 포인트 밀도값을 부여. 히트맵/밀집 지역 분석용.

    Args:
        source: 포인트 벡터 (ns 이름 또는 파일 경로)
        resolution: 출력 래스터 해상도 (미터, 기본 50)
        bandwidth: 커널 대역폭 (미터). None이면 Silverman's rule 자동 계산.
        weight_col: 가중치 컬럼 (선택. 각 포인트에 다른 가중치 부여)
        clip_source: 클립 영역 (선택. 영역 밖은 NaN)
        output_name: 결과 ns_raster 이름
    """
    import pandas as pd
    import xarray as xr
    from scipy.stats import gaussian_kde
    from rasterio.transform import from_bounds

    # 파라미터 검증
    if resolution is not None and resolution <= 0:
        return "에러: resolution은 0보다 큰 양수여야 합니다."
    if bandwidth is not None and bandwidth <= 0:
        return "에러: bandwidth는 0보다 큰 양수여야 합니다."

    # 벡터 로드
    try:
        from .vector import _get_gdf
    except ImportError:
        from vector import _get_gdf

    try:
        gdf = _get_gdf(source)
    except Exception as e:
        return f"에러: 데이터 로드 실패 — {e}"

    if len(gdf) == 0:
        return "에러: 데이터가 비어있습니다."

    # 포인트 타입 확인
    geom_types = gdf.geometry.geom_type.unique()
    if not all(t in ('Point', 'MultiPoint') for t in geom_types):
        return f"에러: KDE는 포인트 레이어만 지원합니다. 현재: {list(geom_types)}"

    if len(gdf) < 2:
        return "에러: KDE에는 최소 2개 포인트가 필요합니다."

    crs = gdf.crs
    coords = np.array([[g.x, g.y] for g in gdf.geometry])

    # NaN 좌표 제거
    valid = np.isfinite(coords).all(axis=1)
    if not valid.all():
        coords = coords[valid]
        gdf = gdf[valid].copy()

    x, y = coords[:, 0], coords[:, 1]

    # 가중치
    weights = None
    if weight_col:
        if weight_col not in gdf.columns:
            return f"에러: 가중치 컬럼 '{weight_col}'이(가) 없습니다. 사용 가능: {[c for c in gdf.columns if c != 'geometry'][:10]}"
        w = pd.to_numeric(gdf[weight_col], errors='coerce').values
        w_valid = np.isfinite(w) & (w > 0)
        if w_valid.sum() == 0:
            return f"에러: 가중치 컬럼 '{weight_col}'에 유효한 양수 값이 없습니다."
        weights = np.where(w_valid, w, 0)

    # 그리드 생성
    buf = resolution * 5
    minx, maxx = x.min() - buf, x.max() + buf
    miny, maxy = y.min() - buf, y.max() + buf
    nx = max(int((maxx - minx) / resolution), 2)
    ny = max(int((maxy - miny) / resolution), 2)

    # 래스터 크기 가드 (10000×10000 = 1억 셀 제한)
    MAX_CELLS = 10_000 * 10_000
    if nx * ny > MAX_CELLS:
        return (f"에러: 래스터가 너무 큽니다 ({nx}×{ny} = {nx*ny:,}셀). "
                f"resolution을 높이거나 clip_source로 범위를 줄여주세요. (최대: {MAX_CELLS:,}셀)")

    grid_x = np.linspace(minx, maxx, nx)
    grid_y = np.linspace(miny, maxy, ny)
    gx, gy = np.meshgrid(grid_x, grid_y)
    grid_points = np.vstack([gx.ravel(), gy.ravel()])

    # KDE 계산
    try:
        if bandwidth:
            kde = gaussian_kde(coords.T, bw_method=bandwidth / np.std(coords, axis=0).mean(), weights=weights)
        else:
            # Silverman's rule (기본)
            kde = gaussian_kde(coords.T, bw_method='silverman', weights=weights)

        raw_density = kde(grid_points).reshape(gx.shape)
    except np.linalg.LinAlgError:
        return "에러: KDE 계산 실패 — 데이터가 일직선 상에 있거나 분산이 0입니다."

    # 확률 밀도 → 포인트 밀도 (개/km²) 변환
    # raw_density는 확률 밀도 (1/m²). n_points 곱하고 1e6 곱하면 개/km²
    # 확률 밀도 → 포인트 밀도 (개/km²)
    n_effective = float(np.sum(weights)) if weights is not None else float(len(gdf))
    density = (raw_density * n_effective * 1e6).astype(np.float32)

    # 클립 영역 적용
    if clip_source:
        try:
            clip_gdf = _get_gdf(clip_source)
            from shapely.geometry import Point as ShapelyPoint
            from shapely.ops import unary_union
            clip_geom = unary_union(clip_gdf.geometry)
            # 클립 마스크 생성
            mask = np.zeros_like(density, dtype=bool)
            for i in range(ny):
                for j in range(nx):
                    if clip_geom.contains(ShapelyPoint(grid_x[j], grid_y[i])):
                        mask[i, j] = True
            density[~mask] = np.nan
        except Exception as e:
            return f"에러: clip_source '{clip_source}' 처리 실패 — {e}"

    # xarray DataArray 생성
    y_coords = grid_y[::-1]  # 상단→하단
    density_flipped = density[::-1]  # y축 반전

    transform = from_bounds(minx, miny, maxx, maxy, nx, ny)

    da = xr.DataArray(
        density_flipped[np.newaxis, :, :],
        dims=['band', 'y', 'x'],
        coords={'band': [1], 'y': y_coords, 'x': grid_x},
    )
    da = da.rio.write_crs(crs)
    da = da.rio.write_transform(transform)

    ns_raster[output_name] = da

    # 통계
    valid_density = density[np.isfinite(density)]
    stats_str = (
        f"최소: {float(valid_density.min()):.6f}, "
        f"최대: {float(valid_density.max()):.6f}, "
        f"평균: {float(valid_density.mean()):.6f}"
    ) if len(valid_density) > 0 else "전체 NaN"

    bw_info = f"bandwidth={bandwidth}m (사용자 지정)" if bandwidth else "bandwidth=Silverman (자동)"

    return (
        f"kde_density 완료 → ns_raster['{output_name}'] (shape: {ny}×{nx})\n"
        f"포인트: {len(gdf)}개, 해상도: {resolution}m, {bw_info}\n"
        f"밀도 통계: {stats_str}\n\n"
        f"📌 [새로 생성된 데이터]\n"
        f"🗺️ '{output_name}' (래스터): shape=({ny}, {nx}), dtype=float32"
    )
