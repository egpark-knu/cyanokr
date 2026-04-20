"""
GIS Vector Functions Registry

벡터 데이터 분석을 위한 GIS 함수 모음.
@gis_function 데코레이터로 자동 등록.

카테고리:
1. 오버레이: dissolve, clip, union, intersection, difference, symmetric_difference, erase
2. 지오메트리: buffer, centroid, simplify, convex_hull, envelope, explode, densify, point_on_surface
3. 조인: spatial_join, nearest_neighbor
4. 좌표계: reproject
5. 속성/선택: filter_by_area, filter_by_attribute, reclassify, select_by_location, calculate_area, calculate_length
6. 집계: aggregate, zonal_statistics_vector
7. 변환: points_to_line, line_to_polygon
8. 거리: distance_matrix, distance_to_nearest
9. 지오코딩: geocode, reverse_geocode
10. 탐색: explore

총 32개 함수
"""

import os
import inspect
import unicodedata
from typing import Callable, Any, Optional, List, Union
from functools import wraps

import geopandas as gpd
import dask_geopandas as dgpd
import pandas as pd
import numpy as np
import multiprocessing
from tools.common.io_utils import safe_read_csv
from utils.config import TARGET_CRS, GEOCODER_API_ENV_KEY
from shapely.geometry import Point, LineString, Polygon, MultiPoint
from shapely.ops import nearest_points


# ============================================================
# Dask Parallel Processing (병렬 처리)
# ============================================================

# CPU 코어 수 (최대 8개로 제한하여 메모리 안정성 확보)
_N_CORES = min(multiprocessing.cpu_count(), 8)


def _parallel_buffer(gdf: gpd.GeoDataFrame, distance: float, cap_style: int = 1) -> gpd.GeoSeries:
    """Dask를 사용한 병렬 buffer 연산 (3.7x faster)"""
    ddf = dgpd.from_geopandas(gdf, npartitions=_N_CORES)
    return ddf.buffer(distance, cap_style=cap_style).compute()


def _parallel_sjoin(left: gpd.GeoDataFrame, right: gpd.GeoDataFrame,
                    how: str = "inner", predicate: str = "intersects") -> gpd.GeoDataFrame:
    """Dask를 사용한 병렬 spatial_join 연산 (4.6x faster)"""
    ddf = dgpd.from_geopandas(left, npartitions=_N_CORES)
    return ddf.sjoin(right, how=how, predicate=predicate).compute()


# ============================================================
# Global State
# ============================================================

registry: dict[str, dict[str, Any]] = {}

# ============================================================
# Multi-turn Memory Management (멀티턴 메모리 관리)
# ============================================================

# 메타데이터: {name: {"turn": int, "is_base": bool}}
# - turn: 마지막 사용 턴
# - is_base: geodata/에서 로드한 원본이면 True (삭제 보호)
ns_meta: dict[str, dict] = {}

_current_turn: int = 0


class AutoRegisterDict(dict):
    """ns에 값 저장 시 자동으로 ns_meta에 등록하는 dict.

    또한 _로 시작하지 않는 키는 .shared_ns/에 자동 저장하여
    다른 MCP 서버 프로세스(geostat, geochem 등)가 접근할 수 있게 한다.
    """

    def __setitem__(self, key, value):
        super().__setitem__(key, value)
        # 자동으로 메타데이터 등록/갱신
        if key not in ns_meta:
            ns_meta[key] = {"turn": _current_turn, "is_base": False}
        else:
            # 기존 is_base는 유지하고 turn만 갱신
            ns_meta[key]["turn"] = _current_turn

        # Auto-sync: _로 시작하지 않는 키만 .shared_ns/에 저장
        if not key.startswith('_'):
            try:
                from tools.common.shared_ns import sync_to_file
                sync_to_file(key, value, turn=_current_turn)
            except Exception as e:
                # 저장 실패해도 ns 자체는 정상 동작 (graceful degradation)
                import sys; print(f"[shared_ns] sync failed for '{key}': {e}", file=sys.stderr)


ns: AutoRegisterDict = AutoRegisterDict()
MAX_TURN_SPAN: int = 10     # 10턴 이전 변수 삭제
MAX_NS_SIZE: int = 50       # 최대 변수 개수


def start_new_turn() -> int:
    """새 질문(턴) 시작 시 호출. 오래된 변수 자동 정리.

    Returns:
        현재 턴 번호
    """
    global _current_turn
    _current_turn += 1

    threshold = _current_turn - MAX_TURN_SPAN
    deleted = []

    for key in list(ns.keys()):
        meta = ns_meta.get(key, {})

        # 1. geodata/ 원본(is_base=True)은 절대 삭제 안 함
        if meta.get("is_base", False):
            continue

        # 2. 임시 변수(_로 시작)는 항상 삭제
        if key.startswith('_'):
            del ns[key]
            ns_meta.pop(key, None)
            deleted.append(key)
            continue

        # 3. 오래된 것 삭제 (threshold 미만에 마지막 사용)
        if meta.get("turn", 0) < threshold:
            del ns[key]
            ns_meta.pop(key, None)
            deleted.append(key)

    # 4. 용량 초과 시 오래된 것부터 삭제 (is_base 제외)
    non_base_keys = [k for k in ns.keys() if not ns_meta.get(k, {}).get("is_base", False)]
    while len(non_base_keys) > MAX_NS_SIZE:
        # 가장 오래된 것 찾기
        oldest_key = min(non_base_keys, key=lambda k: ns_meta.get(k, {}).get("turn", 0))
        del ns[oldest_key]
        ns_meta.pop(oldest_key, None)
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
            import sys; print(f"[shared_ns] GC cleanup failed: {e}", file=sys.stderr)
        import sys; print(f"[GC] 턴 {_current_turn}: {deleted} 삭제됨", file=sys.stderr)

    return _current_turn


def touch_ns(name: str):
    """변수 사용 시 턴 갱신 (수명 연장).

    Args:
        name: ns의 변수명
    """
    if name in ns_meta:
        ns_meta[name]["turn"] = _current_turn


def register_ns(name: str, data: gpd.GeoDataFrame, is_base: bool = False):
    """ns에 데이터 등록 + 메타데이터 기록.

    Args:
        name: 저장할 이름
        data: GeoDataFrame
        is_base: geodata/ 원본이면 True (삭제 보호)
    """
    # [FIX] Unicode 정규화 - 키를 NFC로 통일
    name = unicodedata.normalize('NFC', name)
    ns[name] = data
    ns_meta[name] = {
        "turn": _current_turn,
        "is_base": is_base
    }


def get_ns_status() -> dict:
    """현재 ns 상태 반환 (디버깅/컨텍스트용).

    Returns:
        {"current_turn": int, "variables": [...]}
    """
    variables = []
    for name, gdf in ns.items():
        meta = ns_meta.get(name, {})
        variables.append({
            "name": name,
            "rows": len(gdf),
            "turn": meta.get("turn", 0),
            "is_base": meta.get("is_base", False),
            "columns": [c for c in gdf.columns if c != "geometry"][:5]
        })
    return {
        "current_turn": _current_turn,
        "total_count": len(ns),
        "variables": variables
    }


# ============================================================
# Helper Functions
# ============================================================

# 표준 좌표계 (모든 연산은 config 기준으로 통일)
STANDARD_CRS = TARGET_CRS

# geodata 기본 경로 (tools/ → 부모 → geodata/)
from pathlib import Path
_BASE_DIR = Path(__file__).parent.parent
_GEODATA_DIR = _BASE_DIR / "geodata"


def _safe_source_name(source: str) -> str:
    """에러 메시지용 안전한 소스명 반환 (전체 경로 숨김).

    보안: 서버 디렉토리 구조가 노출되지 않도록 파일명만 표시.
    """
    if '/' in source:
        return os.path.basename(source)
    return source


def _resolve_file_path(source: str) -> str | None:
    """파일 경로 자동 탐색 (공용 source_resolver 사용).

    PROJECT_ROOT 기준 상대경로를 절대경로로 변환합니다.
    list_geodata 출력 경로를 그대로 넣으면 작동합니다.

    Returns:
        절대경로 문자열 또는 None (ns 이름인 경우)

    Raises:
        SourceNotFoundError: 파일처럼 보이지만 찾을 수 없는 경우 (힌트 포함)
        AmbiguousSourceError: 여러 파일이 매칭되는 경우
    """
    from tools.common.source_resolver import resolve_source, SourceNotFoundError, AmbiguousSourceError

    # 파일명처럼 보이지 않는 경우 (ns 이름)
    if '.' not in source and '/' not in source and '\\' not in source:
        return None

    resolved = resolve_source(source, project_root=_BASE_DIR, allow_absolute=True)
    return str(resolved)


def _get_gdf(source: str, allow_dataframe: bool = False):
    """파일 경로 또는 namespace 이름으로부터 GeoDataFrame 획득.

    모든 데이터는 EPSG:5186(미터 단위)으로 자동 변환됩니다.
    파일명만 입력해도 geodata/ 폴더에서 자동으로 찾습니다.

    [멀티턴 캐싱]
    - geodata/에서 로드한 파일은 ns에 캐시됨 (is_base=True)
    - 캐시된 원본은 턴 기반 GC에서 삭제되지 않음

    Args:
        source: 파일 경로 또는 namespace 이름
        allow_dataframe: True면 geometry 없는 DataFrame도 허용 (기본: False)

    Returns:
        GeoDataFrame (또는 allow_dataframe=True면 DataFrame도 가능)
    """
    import pandas as pd

    # ns/ 또는 ns_raster/ 또는 ns: 또는 ns:: 접두어 자동 제거 (잘못된 호출 패턴 보정)
    if source.startswith('ns/'):
        source = source[3:]  # 'ns/' 제거
    elif source.startswith('ns_raster/'):
        source = source[10:]  # 'ns_raster/' 제거
    elif source.startswith('ns_raster::'):
        source = source[11:]  # 'ns_raster::' 제거 (이중 콜론)
    elif source.startswith('ns_raster:'):
        source = source[10:]  # 'ns_raster:' 제거
    elif source.startswith('ns::'):
        source = source[4:]  # 'ns::' 제거 (이중 콜론)
    elif source.startswith('ns:'):
        source = source[3:]  # 'ns:' 제거

    # SQLite DB 지원: "db파일.db:테이블명" 형식
    if ':' in source and not source.startswith('http'):
        try:
            db_part, table_name = source.rsplit(':', 1)
            # 경로 해석: 직접 경로 또는 geodata 폴더에서 찾기
            if os.path.exists(db_part):
                db_path = db_part
            else:
                geodata_db_path = _GEODATA_DIR / db_part
                db_path = str(geodata_db_path) if geodata_db_path.exists() else None

            if db_path:
                ext = os.path.splitext(db_path)[1].lower()
                if ext in ['.db', '.sqlite', '.sqlite3']:
                    import sqlite3
                    import re
                    # SQL 인젝션 방지
                    if re.match(r'^[a-zA-Z_][a-zA-Z0-9_]*$', table_name):
                        safe_table = table_name
                    else:
                        safe_table = f'"{table_name.replace(chr(34), chr(34)+chr(34))}"'
                    with sqlite3.connect(db_path) as conn:
                        data = pd.read_sql_query(f"SELECT * FROM {safe_table}", conn)
                    if allow_dataframe:
                        return data
                    raise ValueError(f"'{source}'는 DB 테이블입니다 (geometry 없음). allow_dataframe=True 필요")
        except Exception as e:
            pass  # DB 처리 실패 시 일반 파일 경로로 시도

    # [FIX] Unicode 정규화 (macOS NFD vs NFC 불일치 문제 해결)
    source = unicodedata.normalize('NFC', source)

    # 1. ns에서 먼저 찾기 (캐시 히트)
    # NFC 정규화된 source와 NFC 정규화된 key 비교
    found_key = None
    for key in ns:
        if unicodedata.normalize('NFC', key) == source:
            found_key = key
            break

    if found_key is not None:
        touch_ns(found_key)  # 수명 연장
        data = ns[found_key].copy()
    else:
        # 2. 파일 경로 자동 탐색
        from tools.common.source_resolver import SourceNotFoundError, AmbiguousSourceError
        resolved_path = None
        resolve_error = None
        try:
            resolved_path = _resolve_file_path(source)
        except (SourceNotFoundError, AmbiguousSourceError) as e:
            resolve_error = e

        if resolved_path:
            ext = os.path.splitext(resolved_path)[1].lower()

            # CSV/TXT/Excel 파일 지원 (geometry 없는 테이블 데이터)
            if ext in ['.csv', '.txt', '.xlsx', '.xls']:
                if ext == '.csv':
                    data = safe_read_csv(resolved_path)
                elif ext == '.txt':
                    # txt는 탭 구분 먼저 시도, 실패 시 콤마
                    try:
                        data = safe_read_csv(resolved_path, sep='\t')
                        if len(data.columns) == 1:
                            data = safe_read_csv(resolved_path, sep=',')
                    except:
                        data = safe_read_csv(resolved_path)
                else:  # xlsx, xls
                    data = pd.read_excel(resolved_path)

                # YYYYMMDD 형식 날짜 자동 변환 (시계열 시각화 지원)
                # Date 컬럼이 8자리 정수(20170101)면 datetime으로 변환
                for col in data.columns:
                    if col.lower() == 'date' and data[col].dtype in ['int64', 'int32']:
                        try:
                            # 8자리 정수인지 확인 (YYYYMMDD)
                            sample = data[col].iloc[0]
                            if 19000101 <= sample <= 21001231:
                                data[col] = pd.to_datetime(data[col].astype(str), format='%Y%m%d')
                        except:
                            pass  # 변환 실패 시 원본 유지
            else:
                # 벡터 파일 (gpkg, shp, geojson 등)
                data = gpd.read_file(resolved_path)

            # 3. geodata/에서 로드한 것은 캐시 (is_base=True로 보호)
            # 캐시 키: 파일명에서 확장자 제거
            cache_key = Path(resolved_path).stem
            # geodata/ 폴더에서 온 것인지 확인
            is_from_geodata = str(_GEODATA_DIR) in str(resolved_path)

            if is_from_geodata and cache_key not in ns:
                # 원본은 캐시하고 is_base=True로 마킹 (삭제 보호)
                register_ns(cache_key, data.copy(), is_base=True)
        else:
            safe_name = _safe_source_name(source)

            try:
                from tools.common.ns_hint import format_available_sources_hint
                ns_hint_str = format_available_sources_hint("vector")
            except Exception:
                ns_hint_str = f"현재 로드된 데이터(ns): {list(ns.keys())[:5] or '(없음)'}"

            if resolve_error:
                raise ValueError(
                    f"'{safe_name}'를 찾을 수 없습니다.\n{resolve_error}\n{ns_hint_str}"
                )

            raise ValueError(
                f"'{safe_name}'를 찾을 수 없습니다.\n{ns_hint_str}"
            )

    # DataFrame인 경우 (geometry 없음)
    if isinstance(data, pd.DataFrame) and not isinstance(data, gpd.GeoDataFrame):
        if allow_dataframe:
            return data  # DataFrame 그대로 반환
        else:
            raise ValueError(
                f"에러: '{source}'는 비공간 데이터(Table)입니다.\n"
                f"💡 이 도구는 공간 데이터(geometry)가 필요합니다. "
                f"필요시 join_by_attribute를 통해 공간 데이터와 결합 후 사용하세요."
            )

    # GeoDataFrame인 경우 표준 좌표계로 변환
    gdf = data
    if gdf.crs and str(gdf.crs) != STANDARD_CRS:
        gdf = gdf.to_crs(STANDARD_CRS)
    elif gdf.crs is None:
        # CRS 없으면 기본값 설정
        gdf = gdf.set_crs(STANDARD_CRS)

    return gdf


def _validate_column(df, column: str, source_name: str = "데이터") -> str:
    """
    컬럼 존재 확인. 없으면 에러 메시지 반환, 있으면 None.

    Returns:
        None if valid, error message string if invalid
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

    # 점(.) 포함 시 속성 접근 오류 힌트 (geometry.x 같은 경우)
    if '.' in column:
        return (
            f"에러: '{column}'는 컬럼이 아닙니다.\n"
            f"[힌트] '{column.split('.')[0]}'의 속성에 직접 접근할 수 없습니다.\n"
            f"사용 가능한 컬럼: {available}"
        )

    # ns_raster['name'] 형식 오류 힌트
    if '[' in column and ']' in column:
        # ns_raster['slope'] → slope 추출
        import re
        match = re.search(r"\['?([^'\]]+)'?\]", column)
        if match:
            correct_name = match.group(1)
            return (
                f"에러: '{column}'는 잘못된 형식입니다.\n"
                f"[올바른 형식] source=\"{correct_name}\" (이름만 입력)"
            )

    return (
        f"에러: '{column}' 컬럼이 {source_name}에 없습니다.\n"
        f"사용 가능: {available}"
    )


def _smart_preview(df, max_num_cols: int = 3, max_cat_cols: int = 3) -> str:
    """
    데이터프레임의 핵심 정보를 경량 요약으로 반환합니다.

    Smart Preview는 LLM이 추가 조회 없이 데이터를 이해할 수 있도록
    숫자형 컬럼의 min/mean/max와 범주형 컬럼의 상위 값을 제공합니다.

    Args:
        df: GeoDataFrame 또는 DataFrame
        max_num_cols: 숫자형 요약할 최대 컬럼 수 (기본 3개)
        max_cat_cols: 범주형 요약할 최대 컬럼 수 (기본 3개)

    Returns:
        경량 요약 문자열
    """
    lines = []

    # 1. 숫자형 컬럼 요약 (min, mean, max)
    num_cols = df.select_dtypes(include=['number']).columns.tolist()
    # geometry 관련 컬럼 제외
    num_cols = [c for c in num_cols if c not in ['geometry', 'index']][:max_num_cols]

    if num_cols:
        num_summary = []
        for col in num_cols:
            try:
                col_min = df[col].min()
                col_mean = df[col].mean()
                col_max = df[col].max()
                # 적절한 포맷팅
                if abs(col_max) < 100:
                    num_summary.append(f"{col}({col_min:.1f}~{col_max:.1f})")
                else:
                    num_summary.append(f"{col}({col_min:.0f}~{col_max:.0f})")
            except:
                pass
        if num_summary:
            lines.append(f"📊 숫자: {', '.join(num_summary)}")

    # 2. 범주형 컬럼 요약 (상위 3개 값)
    cat_cols = df.select_dtypes(include=['object', 'category']).columns.tolist()
    # geometry 제외
    cat_cols = [c for c in cat_cols if c != 'geometry'][:max_cat_cols]

    if cat_cols:
        cat_summary = []
        for col in cat_cols:
            try:
                vc = df[col].value_counts()
                top3 = vc.head(3)
                unique_cnt = df[col].nunique()
                # 상위 3개 값과 빈도
                top_str = ", ".join([f"{k}({v})" for k, v in top3.items()])
                if unique_cnt > 3:
                    cat_summary.append(f"{col}: {top_str} (+{unique_cnt-3}개)")
                else:
                    cat_summary.append(f"{col}: {top_str}")
            except:
                pass
        if cat_summary:
            lines.append(f"📋 범주: {'; '.join(cat_summary)}")

    return '\n'.join(lines) if lines else ""


def _format_vector_result(
    func_name: str,
    output_name: str,
    result_gdf,
    original_count: int = None,
    extra_info: str = None
) -> str:
    """
    벡터 함수 결과를 표준 형식으로 포맷팅합니다.

    Args:
        func_name: 함수 이름
        output_name: 결과 저장 이름
        result_gdf: 결과 GeoDataFrame
        original_count: 원본 행 수 (변환 전/후 비교용)
        extra_info: 추가 정보 문자열

    Returns:
        포맷팅된 결과 문자열 (Smart Preview 포함)
    """
    row_count = len(result_gdf)

    # 기본 메시지
    if original_count is not None and original_count != row_count:
        msg = f"✅ {func_name} 완료 → ns['{output_name}'] [벡터|{original_count}→{row_count}행]"
    else:
        msg = f"✅ {func_name} 완료 → ns['{output_name}'] [벡터|{row_count}행]"

    # 추가 정보
    if extra_info:
        msg += f"\n{extra_info}"

    # Smart Preview 추가
    preview = _smart_preview(result_gdf)
    if preview:
        msg += f"\n{preview}"

    return msg


def _parse_docstring(docstring: str) -> tuple[str, dict[str, str]]:
    """Docstring에서 description과 파라미터 설명 추출."""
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
        elif stripped.lower().startswith(('returns:', 'raises:', 'examples:', 'example:')):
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
            if stripped and not stripped.startswith(('Args:', 'Returns:')):
                description_lines.append(stripped)

    description = ' '.join(description_lines)
    return description, param_descriptions


# ============================================================
# Decorator
# ============================================================

def gis_function(name: str = None, description: str = None, category: str = "general"):
    """GIS 함수를 registry에 자동 등록하는 데코레이터."""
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
                elif ann == dict:
                    param_type = "object"
                elif ann == list:
                    param_type = "array"

            parameters[param_name] = {
                "type": param_type,
                "required": param.default == inspect.Parameter.empty,
                "default": None if param.default == inspect.Parameter.empty else param.default,
                "description": param_docs.get(param_name, "")
            }

        registry[func_name] = {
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
# 1. OVERLAY OPERATIONS (오버레이)
# ============================================================

@gis_function(category="overlay")
def dissolve(
    source: str,
    output_name: str = "dissolved",
    group_by_column: str = None,
    by: str = None,
    filter_column: str = None,
    filter_value: str = None,
    aggfunc: str = "first"
) -> str:
    """
    동일한 속성값을 가진 피처들을 하나로 병합합니다.

    [언제 사용]
    - "중권역별로 병합", "유역별로 합쳐줘", "같은 종류끼리 묶어줘"
    - 여러 폴리곤을 그룹 기준으로 하나로 합칠 때

    [호출 예시]
    # 표준유역을 중권역 기준으로 병합
    dissolve(source="geodata/standard_watershed.gpkg", group_by_column="중권역", output_name="merged_watershed")

    # 서울시 구들만 하나로 병합 (경계 생성)
    dissolve(source="geodata/sigungu_all.gpkg", filter_column="SIGUNGU_NM", filter_value="서울특별시", output_name="seoul_boundary")

    # 지질도를 대분류(지층) 기준으로 병합
    dissolve(source="geodata/geology.gpkg", group_by_column="지층", output_name="geology_merged")

    Args:
        source: 입력 데이터 (파일 경로 "geodata/xxx.gpkg" 또는 ns 이름 "filtered_data")
        output_name: 결과 저장 이름 → ns['output_name']
        group_by_column: 그룹화 기준 컬럼명. None이면 전체를 하나로 병합
        by: group_by_column의 alias (GeoPandas 표준 호환)
        filter_column: 병합 전 필터링할 컬럼명 (선택)
        filter_value: 필터링할 값 - 부분일치 (선택)
        aggfunc: 속성 집계 방식 (first, sum, mean, count)

    [주의]
    - ⚠️ sigungu_all 컬럼: BASE_DATE, SIGUNGU_CD, SIGUNGU_NM (SIDO_NM 없음!)
    - SIGUNGU_NM 형식: "서울특별시 강남구" (시도+시군구 합쳐진 형태)
    - 시도별 병합: filter_column="SIGUNGU_NM", filter_value="서울특별시" → 전체 병합
    - group_by_column은 describe_data로 정확한 컬럼명 확인 후 사용!
    """
    # by는 group_by_column의 alias (GeoPandas 표준 호환)
    if by is not None and group_by_column is None:
        group_by_column = by

    # "None" 문자열 처리 (LLM이 문자열로 전달하는 경우)
    if group_by_column == "None":
        group_by_column = None

    gdf = _get_gdf(source)
    original_count = len(gdf)

    # dissolve 행 수 제한 제거 - geopandas dissolve는 효율적으로 동작
    # safety check (server.py)에서 vertex 기준으로 체크함 (50M vertex)

    if filter_column and filter_value:
        if filter_column not in gdf.columns:
            return f"에러: '{filter_column}' 컬럼 없음"
        gdf = gdf[gdf[filter_column].str.contains(filter_value, na=False)]
        if len(gdf) == 0:
            return f"에러: '{filter_value}' 일치 데이터 없음"

    if group_by_column:
        if group_by_column not in gdf.columns:
            return f"에러: '{group_by_column}' 컬럼 없음"
        result = gdf.dissolve(by=group_by_column, aggfunc=aggfunc).reset_index()
    else:
        result = gdf.dissolve(aggfunc=aggfunc).reset_index()

    ns[output_name] = result

    # 그룹별 고유값 목록 생성 (최대 10개)
    if group_by_column:
        unique_values = result[group_by_column].unique().tolist()
        values_preview = unique_values[:10]
        values_str = str(values_preview)
        if len(unique_values) > 10:
            values_str = values_str[:-1] + f", ... (+{len(unique_values)-10}개)]"
        msg = f"dissolve 완료 → ns['{output_name}'] ({original_count}행 → {len(result)}개 그룹으로 병합)\n✅ {group_by_column} 그룹: {values_str}"
    else:
        msg = f"dissolve 완료 → ns['{output_name}'] ({original_count}행 → {len(result)}행, 전체 병합)"

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        msg += f"\n미리보기:\n{preview}"

    return msg


@gis_function(category="overlay")
def clip(
    source: str,
    clip_by: str,
    output_name: str = "clipped"
) -> str:
    """
    대상 레이어를 경계 레이어 범위로 잘라냅니다.

    [언제 사용]
    - "서울시 내 토지이용", "한강유역 안에 있는", "경기도 지역만 추출"
    - 특정 영역 안에 있는 부분만 추출할 때

    [호출 예시]
    # 서울시 영역으로 토지이용 클립
    clip(source="geodata/landuse.gpkg", clip_by="seoul_aoi", output_name="landuse_seoul")

    Args:
        source: 잘라낼 대상 데이터 (파일 경로 또는 ns 이름)
        clip_by: 경계 영역 (파일 경로 또는 ns 이름) - 이 범위로 잘림
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - source가 clip_by 범위로 잘림 (순서 중요!)
    - 래스터 클립은 clip_raster 사용
    """
    target = _get_gdf(source)
    boundary = _get_gdf(clip_by)

    if target.crs != boundary.crs:
        target = target.to_crs(boundary.crs)

    # vanilla gpd.clip 사용 (Dask 이점 없음)
    result = gpd.clip(target, boundary)
    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"clip 완료 → ns['{output_name}'] ({len(target)}행 → {len(result)}행)\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"clip 완료 → ns['{output_name}'] ({len(target)}행 → 0행, 겹치는 영역 없음)"


@gis_function(category="overlay")
def union(
    source1: str,
    source2: str,
    output_name: str = "unioned"
) -> str:
    """
    두 레이어의 모든 피처를 하나로 합칩니다.

    [언제 사용]
    - "두 레이어를 합쳐줘", "모든 데이터를 하나로"
    - 서로 다른 두 영역을 하나의 레이어로 결합할 때

    [호출 예시]
    union(source1="seoul_aoi", source2="gyeonggi_aoi", output_name="seoul_gyeonggi")

    Args:
        source1: 첫 번째 레이어
        source2: 두 번째 레이어
        output_name: 결과 저장 이름 → ns['output_name']
    """
    gdf1 = _get_gdf(source1)
    gdf2 = _get_gdf(source2)

    if gdf1.crs != gdf2.crs:
        gdf2 = gdf2.to_crs(gdf1.crs)

    result = pd.concat([gdf1, gdf2], ignore_index=True)
    result = gpd.GeoDataFrame(result, crs=gdf1.crs)

    ns[output_name] = result

    # 결과 미리보기 추가
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    preview = result[preview_cols].head(5).to_string(index=False)
    return (
        f"union 완료 → ns['{output_name}'] ({len(gdf1)} + {len(gdf2)} = {len(result)}행)\n"
        f"미리보기:\n{preview}"
    )


@gis_function(category="overlay")
def intersection(
    source1: str,
    source2: str,
    output_name: str = "intersected"
) -> str:
    """
    두 레이어의 분포/면적 분석을 위한 교차 연산입니다. (geometry가 실제로 잘림!)

    [언제 사용] - 분포 분석, 면적 계산이 필요한 모든 경우!
    - "지질 분포 분석", "토지이용 분포", "~별 면적 비율"
    - "A 지역의 B 분포를 분석해줘" → intersection 사용!
    - "녹지의 지질별 면적", "경사지역의 토지이용 비율"

    [spatial_join 대신 intersection을 써야 하는 경우] ⚠️
    - 면적/비율 계산이 필요하면 → intersection 필수!
    - spatial_join은 geometry를 자르지 않아서 면적이 중복됨

    [호출 예시]
    # 녹지 지역의 지질 분포 분석
    intersection(source1="녹지영역", source2="geology", output_name="녹지_지질")
    → calculate_area(source="녹지_지질") → group_statistics(..., value_column="area", stats="sum")

    # 경사 15도 이상 지역의 토지이용 분포
    intersection(source1="steep_area", source2="landuse", output_name="steep_landuse")

    Args:
        source1: 분석 대상 레이어 (예: 녹지, 경사지역)
        source2: 분포를 알고 싶은 레이어 (예: 지질, 토지이용)
        output_name: 결과 저장 이름 → ns['output_name']

    [결과]
    - geometry가 실제로 잘림 → calculate_area()로 정확한 면적 계산 가능
    - 양쪽 레이어의 속성이 모두 포함됨
    """
    gdf1 = _get_gdf(source1)
    gdf2 = _get_gdf(source2)

    if gdf1.crs != gdf2.crs:
        gdf2 = gdf2.to_crs(gdf1.crs)

    # vanilla gpd.overlay 사용 (Dask 이점 없음)
    result = gpd.overlay(gdf1, gdf2, how='intersection')
    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"intersection 완료 → ns['{output_name}'] ({len(result)}행)\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"intersection 완료 → ns['{output_name}'] (0행, 겹치는 영역 없음)"


@gis_function(category="overlay")
def difference(
    source1: str,
    source2: str,
    output_name: str = "differenced"
) -> str:
    """
    첫 번째 레이어에서 두 번째 레이어 영역을 제외합니다 (A - B).
    ※ clip의 반대: clip은 영역 안쪽, difference는 영역 바깥쪽을 남김

    [언제 사용]
    - "A에서 B를 제외", "B 영역 밖의 A"
    - 전체 영역에서 특정 영역을 빼고 싶을 때
    - "이 영역을 제외한", "밖의 부분만" (erase와 동일)

    [호출 예시]
    difference(source1="total_area", source2="exclude_zone", output_name="remaining")
    difference(source1="landuse", source2="water_area", output_name="landuse_no_water")

    Args:
        source1: 기준 레이어 (A) - 이 레이어에서
        source2: 제외할 레이어 (B) - 이 영역을 뺌
        output_name: 결과 저장 이름 → ns['output_name']
    """
    gdf1 = _get_gdf(source1)
    gdf2 = _get_gdf(source2)

    if gdf1.crs != gdf2.crs:
        gdf2 = gdf2.to_crs(gdf1.crs)

    # vanilla gpd.overlay 사용 (Dask 이점 없음)
    result = gpd.overlay(gdf1, gdf2, how='difference')
    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"difference 완료 → ns['{output_name}'] (A - B = {len(result)}행)\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"difference 완료 → ns['{output_name}'] (A - B = 0행)"


@gis_function(category="overlay")
def symmetric_difference(
    source1: str,
    source2: str,
    output_name: str = "sym_diff"
) -> str:
    """
    두 레이어가 겹치지 않는 영역만 추출합니다 (A만 + B만, 교집합 제외).

    [언제 사용]
    - "겹치지 않는 부분만", "각각에만 있는 영역"
    - XOR 연산이 필요할 때

    [호출 예시]
    symmetric_difference(source1="area_a", source2="area_b", output_name="non_overlap")

    Args:
        source1: 첫 번째 레이어
        source2: 두 번째 레이어
        output_name: 결과 저장 이름 → ns['output_name']
    """
    gdf1 = _get_gdf(source1)
    gdf2 = _get_gdf(source2)

    if gdf1.crs != gdf2.crs:
        gdf2 = gdf2.to_crs(gdf1.crs)

    # vanilla gpd.overlay 사용 (Dask 이점 없음)
    result = gpd.overlay(gdf1, gdf2, how='symmetric_difference')
    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"symmetric_difference 완료 → ns['{output_name}'] ({len(result)}행)\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"symmetric_difference 완료 → ns['{output_name}'] (0행)"


# ============================================================
# 2. GEOMETRY OPERATIONS (지오메트리)
# ============================================================

@gis_function(category="geometry")
def buffer(
    source: str,
    distance: float,
    output_name: str = "buffered",
    cap_style: str = "round"
) -> str:
    """
    피처 주변에 일정 거리의 버퍼(영향권) 영역을 생성합니다.

    [언제 사용]
    - "반경 Nm 이내", "주변 500m", "1km 버퍼"
    - 특정 지점이나 영역으로부터 일정 거리 내 영역을 만들 때
    - 동심원(1km, 2km, 3km) 생성에도 사용

    [호출 예시]
    # 관정에서 500m 버퍼
    buffer(source="wells", distance=500, output_name="well_buffer_500m")

    # 서울역에서 1km 버퍼
    buffer(source="geocoded_seoul_station", distance=1000, output_name="seoul_1km")

    Args:
        source: 입력 레이어 (ns 이름 또는 파일 경로)
        distance: 버퍼 거리 (미터 단위! 1km=1000)
        output_name: 결과 저장 이름 → ns['output_name']
        cap_style: 버퍼 끝 스타일 (round/flat/square, 기본값 round)

    [주의]
    - distance는 반드시 미터 단위 (1km=1000, 500m=500)
    - 동심원 만들 때: 각 거리별로 buffer 호출 후 결과들을 합침
    """
    # 타입 변환 (문자열 "1000" → 숫자 1000.0)
    distance = float(distance)

    gdf = _get_gdf(source)  # 이미 EPSG:5186 (미터 단위)

    cap_style_map = {"round": 1, "flat": 2, "square": 3}
    cap = cap_style_map.get(cap_style, 1)

    buffered = gdf.copy()
    # Dask 병렬 처리 사용 (3.7x faster)
    buffered['geometry'] = _parallel_buffer(gdf, distance, cap_style=cap)

    ns[output_name] = buffered

    # 결과 미리보기 추가
    preview_cols = [c for c in buffered.columns if c != 'geometry'][:8]
    preview = buffered[preview_cols].head(5).to_string(index=False)
    return (
        f"buffer 완료 → ns['{output_name}'] (거리: {distance}m, {len(buffered)}행)\n"
        f"미리보기:\n{preview}"
    )


@gis_function(category="geometry")
def centroid(
    source: str,
    output_name: str = "centroids"
) -> str:
    """
    폴리곤/라인의 기하학적 중심점(무게중심)을 계산합니다.

    [언제 사용]
    - "중심점", "대표점", "무게중심" 계산
    - 폴리곤을 포인트로 변환할 때
    - 라벨 위치 지정이나 대표 좌표 추출 시

    [호출 예시]
    # 시군구 폴리곤의 중심점
    centroid(source="sigungu", output_name="sigungu_centers")

    Args:
        source: 입력 레이어 (폴리곤 또는 라인)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - centroid는 폴리곤 외부에 위치할 수 있음 (오목한 도형의 경우)
    - 반드시 폴리곤 내부 점이 필요하면 point_on_surface 사용
    """
    gdf = _get_gdf(source)
    result = gdf.copy()
    result['geometry'] = gdf.geometry.centroid
    ns[output_name] = result

    # 결과 미리보기 추가
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    preview = result[preview_cols].head(5).to_string(index=False)
    return (
        f"centroid 완료 → ns['{output_name}'] ({len(result)}행)\n"
        f"미리보기:\n{preview}"
    )


@gis_function(category="geometry")
def simplify(
    source: str,
    tolerance: float,
    output_name: str = "simplified",
    preserve_topology: bool = True
) -> str:
    """
    복잡한 지오메트리를 단순화합니다 (Douglas-Peucker 알고리즘).

    [언제 사용]
    - "단순화", "간략화", "일반화"
    - 파일 용량 줄이기, 표시 성능 향상
    - 복잡한 해안선이나 경계를 단순하게 만들 때

    [호출 예시]
    # 시군구 경계 단순화 (100m 허용오차)
    simplify(source="sigungu", tolerance=100, output_name="sigungu_simple")

    Args:
        source: 입력 레이어
        tolerance: 허용 오차 (미터 단위, 클수록 더 단순화됨)
        output_name: 결과 저장 이름 → ns['output_name']
        preserve_topology: 토폴로지 유지 여부 (기본값 True)

    [주의]
    - tolerance가 너무 크면 형태가 심하게 변형됨
    - 일반적으로 10~100m 권장
    """
    # 타입 변환 (문자열 → 숫자)
    tolerance = float(tolerance)

    gdf = _get_gdf(source)
    result = gdf.copy()
    result['geometry'] = gdf.geometry.simplify(tolerance, preserve_topology=preserve_topology)
    ns[output_name] = result

    # 결과 미리보기 추가
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    preview = result[preview_cols].head(5).to_string(index=False)
    return (
        f"simplify 완료 → ns['{output_name}'] (tolerance: {tolerance}, {len(result)}행)\n"
        f"미리보기:\n{preview}"
    )


@gis_function(category="geometry")
def convex_hull(
    source: str,
    output_name: str = "hull"
) -> str:
    """
    각 피처를 감싸는 가장 작은 볼록 다각형(Convex Hull)을 생성합니다.

    [언제 사용]
    - "외곽 경계", "감싸는 영역", "볼록 껍질"
    - 포인트 집합의 외곽 경계를 만들 때
    - 오목한 형태를 볼록하게 단순화할 때

    [호출 예시]
    # 관정들의 분포 범위를 볼록 껍질로
    convex_hull(source="wells", output_name="wells_boundary")

    Args:
        source: 입력 레이어
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 결과는 항상 볼록 다각형 (오목한 부분이 없음)
    - 여러 포인트를 하나의 영역으로 묶을 때 유용
    """
    gdf = _get_gdf(source)
    result = gdf.copy()
    result['geometry'] = gdf.geometry.convex_hull
    ns[output_name] = result

    # 결과 미리보기 추가
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    preview = result[preview_cols].head(5).to_string(index=False)
    return (
        f"convex_hull 완료 → ns['{output_name}'] ({len(result)}행)\n"
        f"미리보기:\n{preview}"
    )


@gis_function(category="geometry")
def envelope(
    source: str,
    output_name: str = "envelopes"
) -> str:
    """
    각 피처의 바운딩 박스(최소 외접 사각형, MBR)를 생성합니다.

    [언제 사용]
    - "바운딩 박스", "범위 사각형", "외접 사각형"
    - 피처의 범위를 사각형으로 단순화할 때
    - 공간 검색 최적화에 활용

    [호출 예시]
    # 시군구의 바운딩 박스
    envelope(source="sigungu", output_name="sigungu_bbox")

    Args:
        source: 입력 레이어
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 결과는 항상 축에 평행한 직사각형
    - 회전된 최소 사각형이 필요하면 별도 처리 필요
    """
    gdf = _get_gdf(source)
    result = gdf.copy()
    result['geometry'] = gdf.geometry.envelope
    ns[output_name] = result

    # 결과 미리보기 추가
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    preview = result[preview_cols].head(5).to_string(index=False)
    return (
        f"envelope 완료 → ns['{output_name}'] ({len(result)}행)\n"
        f"미리보기:\n{preview}"
    )


@gis_function(category="geometry")
def explode(
    source: str,
    output_name: str = "exploded"
) -> str:
    """
    멀티파트(MultiPolygon, MultiLine 등)를 싱글파트로 분리합니다.

    [언제 사용]
    - "분리", "개별 폴리곤으로"
    - MultiPolygon을 개별 Polygon으로 나눌 때
    - 하나의 피처가 여러 조각으로 구성된 경우 분리

    [호출 예시]
    # 멀티폴리곤 분리
    explode(source="islands", output_name="individual_islands")

    Args:
        source: 입력 레이어
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 행 수가 증가할 수 있음 (멀티파트 → 여러 싱글파트)
    - 속성은 원본 피처에서 복사됨
    """
    gdf = _get_gdf(source)
    original_count = len(gdf)
    result = gdf.explode(index_parts=False).reset_index(drop=True)
    ns[output_name] = result

    # 결과 미리보기 추가
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    preview = result[preview_cols].head(5).to_string(index=False)
    return (
        f"explode 완료 → ns['{output_name}'] ({original_count}행 → {len(result)}행)\n"
        f"미리보기:\n{preview}"
    )


@gis_function(category="geometry")
def point_on_surface(
    source: str,
    output_name: str = "points"
) -> str:
    """
    폴리곤 내부에 확실히 위치하는 대표점을 생성합니다.

    [언제 사용]
    - "내부 점", "대표점" (폴리곤 안에 반드시 위치해야 할 때)
    - centroid가 폴리곤 바깥에 나올 수 있는 오목한 형태에서 사용
    - 라벨 배치, 대표 좌표 추출

    [호출 예시]
    # 시군구의 내부 대표점
    point_on_surface(source="sigungu", output_name="sigungu_points")

    Args:
        source: 입력 레이어 (폴리곤)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - centroid와 달리 항상 폴리곤 내부에 위치함
    - 오목한 도형(초승달, U자형 등)에서 특히 유용
    """
    gdf = _get_gdf(source)
    result = gdf.copy()
    result['geometry'] = gdf.geometry.representative_point()
    ns[output_name] = result

    # 결과 미리보기 추가
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    preview = result[preview_cols].head(5).to_string(index=False)
    return (
        f"point_on_surface 완료 → ns['{output_name}'] ({len(result)}행)\n"
        f"미리보기:\n{preview}"
    )


@gis_function(category="geometry")
def densify(
    source: str,
    max_segment_length: float,
    output_name: str = "densified"
) -> str:
    """
    선/폴리곤 경계에 중간 버텍스를 추가하여 밀도를 높입니다.

    [언제 사용]
    - "정밀화", "버텍스 추가"
    - 곡선을 더 부드럽게 만들 때
    - 좌표계 변환 전 정밀도 향상

    [호출 예시]
    # 100m 간격으로 버텍스 추가
    densify(source="coastline", max_segment_length=100, output_name="dense_coastline")

    Args:
        source: 입력 레이어 (라인 또는 폴리곤)
        max_segment_length: 최대 세그먼트 길이 (미터)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 값이 작을수록 더 많은 버텍스 생성 → 파일 크기 증가
    - 일반적으로 필요한 정밀도에 맞게 설정
    """
    # 타입 변환 (문자열 → 숫자)
    max_segment_length = float(max_segment_length)

    gdf = _get_gdf(source)
    result = gdf.copy()
    result['geometry'] = gdf.geometry.segmentize(max_segment_length)
    ns[output_name] = result

    # 결과 미리보기 추가
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    preview = result[preview_cols].head(5).to_string(index=False)
    return (
        f"densify 완료 → ns['{output_name}'] (max_segment: {max_segment_length}, {len(result)}행)\n"
        f"미리보기:\n{preview}"
    )


# ============================================================
# 3. JOIN OPERATIONS (조인)
# ============================================================

@gis_function(category="join")
def spatial_join(
    source: str,
    join_with: str,
    how: str = "inner",
    predicate: str = "intersects",
    output_name: str = "joined"
) -> str:
    """
    공간 관계를 기반으로 두 레이어의 속성을 결합합니다. (geometry는 변경 안됨)

    [올바른 용도] ✅
    - "관정이 어느 시군구에 있는지" → 속성 전달
    - "시군구별 관정 개수" → 개수 세기 (group_statistics와 함께)
    - 포인트가 어느 폴리곤에 속하는지 파악

    [잘못된 용도] ❌ - 면적/비율 분석에 사용 금지!
    - "지질별 면적 비율" → intersection() 사용
    - "토지이용별 면적 분포" → intersection() 또는 zonal_category_proportion() 사용
    - 이유: 1:N 조인 시 면적이 중복 계산됨!

    [호출 예시]
    # 관정이 어느 시군구에 있는지 (속성 전달)
    spatial_join(source="wells", join_with="sigungu", how="left", output_name="wells_with_sigungu")

    # 시군구별 관정 개수 (개수 세기)
    spatial_join(source="sigungu", join_with="wells", predicate="contains", output_name="sigungu_wells")
    → group_statistics(source="sigungu_wells", group_column="SIGUNGU_NM", stats="count")

    Args:
        source: 기준 레이어 (결과의 geometry - 변경 안됨!)
        join_with: 조인할 레이어 (속성만 가져옴)
        how: 조인 방식 - inner(교집합), left(왼쪽 전체 유지), right
        predicate: 공간 조건
            - intersects: 겹치거나 접하는 (가장 많이 사용)
            - within: source가 join_with 안에 완전히 있는
            - contains: source가 join_with를 완전히 포함하는
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - geometry가 변경되지 않음 → 면적 분석에 부적합!
    - 1:N 관계면 행이 복제됨 (면적도 중복!)
    - 면적/비율 분석 → intersection() 사용 필수
    """
    left = _get_gdf(source).copy()
    right = _get_gdf(join_with).copy()

    if left.crs != right.crs:
        right = right.to_crs(left.crs)

    # sjoin이 생성하는 index_right/index_left 컬럼 충돌 방지
    # 기존에 이 컬럼들이 있으면 이름 변경 (삭제하면 데이터 손실 가능)
    for col in ['index_right', 'index_left']:
        if col in left.columns:
            # 고유한 이름 생성
            i = 1
            new_name = f"{col}_{i}"
            while new_name in left.columns:
                i += 1
                new_name = f"{col}_{i}"
            left = left.rename(columns={col: new_name})
        if col in right.columns:
            i = 1
            new_name = f"{col}_{i}"
            while new_name in right.columns:
                i += 1
                new_name = f"{col}_{i}"
            right = right.rename(columns={col: new_name})

    # Dask 병렬 처리 사용 (4.6x faster)
    result = _parallel_sjoin(left, right, how=how, predicate=predicate)

    # 결과 폭발 감지: Fail Fast 전략
    left_count = len(left)
    result_count = len(result)
    expansion_ratio = result_count / left_count if left_count > 0 else 0

    # 10배 이상 증가하고 5000행 초과 시 → 저장하지 않고 에러 반환
    if expansion_ratio > 10 and result_count > 5000:
        return (
            f"⛔ spatial_join 중단: 결과가 너무 큽니다 ({left_count}행 → {result_count}행, {expansion_ratio:.0f}배 증가)\n"
            f"원인: 1:N 관계로 인한 행 폭발 (후속 aggregate/dissolve에서 타임아웃 발생 예상)\n"
            f"💡 대안:\n"
            f"  - 영역별 통계 계산 → zonal_statistics_vector(zone=..., value=..., stats=[...])\n"
            f"  - 카테고리별 면적 비율 → zonal_category_proportion(zone=..., category_layer=..., category_column=...)\n"
            f"  - 단순 개수만 필요 → count_features_in_polygon(polygon=..., point=...)"
        )

    ns[output_name] = result

    # join_with에서 추가된 컬럼 식별 (group_statistics 등에 사용할 컬럼 안내)
    left_cols = set(left.columns) - {'geometry', 'index_right', 'index_left'}
    right_cols = set(right.columns) - {'geometry', 'index_right', 'index_left'}
    added_from_right = [c for c in result.columns if c in right_cols and c not in left_cols]
    # _right 접미사가 붙은 컬럼도 포함
    added_from_right += [c for c in result.columns if c.endswith('_right') and c.replace('_right', '') in right_cols]
    added_from_right = list(dict.fromkeys(added_from_right))  # 중복 제거, 순서 유지

    # 중복 컬럼 명시 (LLM이 변경된 컬럼명을 인지할 수 있도록)
    renamed_cols = [c for c in result.columns if c.endswith(('_left', '_right'))]
    msg = f"spatial_join 완료 → ns['{output_name}'] ({result_count}행)"

    # 1:N 조인 감지 - 면적 계산 경고 (강화)
    if result_count > left_count:
        msg += f"\n⛔ 1:N 조인 발생 ({left_count}→{result_count}행): 면적 합계 시 {result_count/left_count:.1f}배 중복 계산!"
        msg += f"\n   ❌ 면적/비율 분석에 이 결과 사용 금지!"
        msg += f"\n   ✅ 면적 분석 필요 시: intersection(source1=..., source2=...) 사용 후 calculate_area() 재계산"

    # 추가된 컬럼 안내 (group_statistics 등에서 사용)
    if added_from_right:
        shown_cols = added_from_right[:10]
        msg += f"\n✅ '{join_with}'에서 추가된 컬럼: {shown_cols}"
        if len(added_from_right) > 10:
            msg += f" ... (+{len(added_from_right)-10}개)"
        msg += f"\n💡 바로 group_statistics(source='{output_name}', group_column='{added_from_right[0]}', ...)로 집계 가능"

    if renamed_cols:
        msg += f"\n⚠️ 중복 컬럼명 변경됨: {renamed_cols[:10]}"
        if len(renamed_cols) > 10:
            msg += f" ... (+{len(renamed_cols)-10}개)"

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        msg += f"\n미리보기:\n{preview}"

    return msg


@gis_function(category="join")
def join_by_attribute(
    source: str,
    join_with: str,
    on: str = None,
    left_on: str = None,
    right_on: str = None,
    how: str = "left",
    output_name: str = "joined"
) -> str:
    """
    속성(컬럼) 값을 기준으로 두 테이블을 병합합니다. (Attribute Join / Table Join)

    [언제 사용]
    - "구별 녹지 면적과 총 면적을 합쳐서 비율 계산"
    - "시군구 이름으로 두 통계 테이블 결합"
    - 공간 위치가 아닌 텍스트/ID 값이 같은 행끼리 결합할 때

    [spatial_join과 차이]
    - spatial_join: 공간 관계(intersects, contains 등)로 결합
    - join_by_attribute: 속성 값(SIGUNGU_NM, ID 등)이 같은 행끼리 결합

    [호출 예시]
    # 같은 컬럼명으로 조인 (on 사용)
    join_by_attribute(source="green_area_by_gu", join_with="total_area_by_gu", on="SIGUNGU_NM")

    # 다른 컬럼명으로 조인 (left_on, right_on 사용)
    join_by_attribute(source="sigungu_all", join_with="well_stats", left_on="SIGUNGU_NM", right_on="시군구")

    Args:
        source: 기준 테이블 (결과의 geometry가 있다면 이 테이블 것 사용)
        join_with: 조인할 테이블
        on: 조인 기준 컬럼명 (양쪽 테이블에 동일한 이름일 때)
        left_on: source 테이블의 조인 컬럼 (컬럼명이 다를 때)
        right_on: join_with 테이블의 조인 컬럼 (컬럼명이 다를 때)
        how: 조인 방식 - left(기본, 왼쪽 전체 유지), inner(교집합), right, outer(합집합)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - on 또는 (left_on + right_on) 중 하나 필수
    - 중복 컬럼명은 _left, _right 접미사가 붙음
    """
    # source와 join_with 모두 DataFrame 허용 (group_statistics 결과 등)
    left = _get_gdf(source, allow_dataframe=True).copy()
    right = _get_gdf(join_with, allow_dataframe=True).copy()

    # 조인 컬럼 결정
    if on:
        left_key, right_key = on, on
    elif left_on and right_on:
        left_key, right_key = left_on, right_on
    else:
        return "에러: on 또는 (left_on + right_on)을 지정해주세요."

    # 컬럼 존재 확인
    if left_key not in left.columns:
        available = [c for c in left.columns if c != 'geometry'][:10]
        hint = "\n💡 컬럼명이 다르면 left_on/right_on을 사용하세요. 값 형식이 다르면 split_column으로 맞추세요."
        return f"에러: source('{source}')에 '{left_key}' 컬럼이 없습니다.\n사용 가능: {available}{hint}"
    if right_key not in right.columns:
        available = [c for c in right.columns if c != 'geometry'][:10]
        hint = "\n💡 컬럼명이 다르면 left_on/right_on을 사용하세요. 값 형식이 다르면 split_column으로 맞추세요."
        return f"에러: join_with('{join_with}')에 '{right_key}' 컬럼이 없습니다.\n사용 가능: {available}{hint}"

    # geometry 처리: right에서 geometry 제거 (left의 geometry 유지)
    right_cols = [c for c in right.columns if c != 'geometry']
    right_df = right[right_cols].copy()

    # 조인 수행
    try:
        if on:
            result = left.merge(right_df, on=on, how=how, suffixes=('_left', '_right'))
        else:
            result = left.merge(right_df, left_on=left_key, right_on=right_key, how=how, suffixes=('_left', '_right'))
    except Exception as e:
        return f"에러: 조인 실패 - {str(e)}"

    # 결과가 GeoDataFrame인지 확인
    if not isinstance(result, gpd.GeoDataFrame) and 'geometry' in left.columns:
        result = gpd.GeoDataFrame(result, geometry='geometry', crs=left.crs)

    ns[output_name] = result

    # 결과 메시지
    result_count = len(result)
    join_desc = f"on={on}" if on else f"left_on={left_key}, right_on={right_key}"

    # 0행 결과 경고 (컬럼값 형식 불일치 가능성)
    if result_count == 0 or (how == 'inner' and result_count == 0):
        left_sample = left[left_key].dropna().head(3).tolist()
        right_sample = right[right_key].dropna().head(3).tolist()

        # 두 데이터 모두 geometry가 있는지 확인
        has_both_geometry = ('geometry' in left.columns and 'geometry' in right.columns)

        msg = (
            f"⚠️ 경고: join 결과가 0행입니다. 컬럼값 형식이 다를 수 있습니다.\n"
            f"   source '{left_key}' 샘플: {left_sample}\n"
            f"   join_with '{right_key}' 샘플: {right_sample}\n"
        )
        if has_both_geometry:
            msg += f"💡 두 데이터 모두 geometry가 있으므로 spatial_join 사용을 고려하세요.\n"
        msg += f"💡 [해결방법] 값 형식이 다르면 split_column으로 형식을 맞추거나, calculate_field로 값을 변환하세요.\n"
        msg += f"   예: '서울특별시 강서구' → split_column(column='SIGUNGU_NM', delimiter=' ', index=-1) → '강서구'"

        ns[output_name] = result  # 빈 결과도 저장
        return msg

    msg = f"join_by_attribute 완료 → ns['{output_name}'] ({result_count}행, {join_desc})"

    # 행 수가 join_with보다 현저히 적을 경우 힌트 (부분집합 문제 가능성)
    left_count = len(left)
    right_count = len(right)
    if how == 'left' and result_count < right_count * 0.5 and right_count > 10:
        msg += (
            f"\n⚠️ 결과({result_count}행)가 join_with({right_count}행)보다 적습니다.\n"
            f"💡 모든 {join_with} 행을 유지하려면:\n"
            f"   - source와 join_with 순서를 바꾸거나\n"
            f"   - how='outer' 또는 how='right' 사용"
        )

    # 중복 컬럼 명시
    renamed_cols = [c for c in result.columns if c.endswith(('_left', '_right'))]
    if renamed_cols:
        msg += f"\n⚠️ 중복 컬럼명 변경됨: {renamed_cols[:10]}"
        if len(renamed_cols) > 10:
            msg += f" ... (+{len(renamed_cols)-10}개)"

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        msg += f"\n미리보기:\n{preview}"

    return msg


@gis_function(category="join")
def nearest_neighbor(
    source1: str,
    source2: str,
    output_name: str = "nearest",
    max_distance: float = None
) -> str:
    """
    각 피처에서 가장 가까운 피처를 찾아 조인합니다.

    [언제 사용]
    - "가장 가까운", "최근접"
    - 각 관정에서 가장 가까운 하천 찾기
    - 각 시설에서 가장 가까운 역 찾기

    [호출 예시]
    # 각 관정에서 가장 가까운 하천
    nearest_neighbor(source1="wells", source2="rivers", output_name="wells_nearest_river")

    # 1km 이내에서만 검색
    nearest_neighbor(source1="schools", source2="hospitals", max_distance=1000, output_name="school_hospital")

    Args:
        source1: 기준 레이어 (각 피처마다 최근접 검색)
        source2: 검색 대상 레이어
        output_name: 결과 저장 이름 → ns['output_name']
        max_distance: 최대 검색 거리 (미터, None이면 무제한)

    [주의]
    - 결과에 'distance' 컬럼이 자동 추가됨 (최근접 거리)
    - max_distance 설정 시 범위 내에 없으면 NaN
    """
    gdf1 = _get_gdf(source1).copy()
    gdf2 = _get_gdf(source2).copy()

    if gdf1.crs != gdf2.crs:
        gdf2 = gdf2.to_crs(gdf1.crs)

    # sjoin_nearest도 index_right/index_left 컬럼 생성 → 충돌 방지
    for col in ['index_right', 'index_left']:
        if col in gdf1.columns:
            i = 1
            new_name = f"{col}_{i}"
            while new_name in gdf1.columns:
                i += 1
                new_name = f"{col}_{i}"
            gdf1 = gdf1.rename(columns={col: new_name})
        if col in gdf2.columns:
            i = 1
            new_name = f"{col}_{i}"
            while new_name in gdf2.columns:
                i += 1
                new_name = f"{col}_{i}"
            gdf2 = gdf2.rename(columns={col: new_name})

    # 타입 변환 (문자열 → 숫자)
    if max_distance is not None:
        max_distance = float(max_distance)

    result = gpd.sjoin_nearest(gdf1, gdf2, how="left", max_distance=max_distance, distance_col="distance")
    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"nearest_neighbor 완료 → ns['{output_name}'] ({len(result)}행)\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"nearest_neighbor 완료 → ns['{output_name}'] (0행, 결과 없음)"


# ============================================================
# 4. COORDINATE OPERATIONS (좌표계)
# ============================================================

@gis_function(category="coordinate")
def reproject(
    source: str,
    target_crs: str,
    output_name: str = "reprojected"
) -> str:
    """
    데이터의 좌표계(CRS)를 변환합니다.

    [언제 사용]
    - "좌표계 변환", "EPSG 변경"
    - 위경도(4326)를 미터 단위(5186)로 변환
    - 다른 좌표계 데이터와 통합할 때

    [호출 예시]
    # 위경도를 한국 TM 좌표계로
    reproject(source="wgs84_data", target_crs="EPSG:5186", output_name="korea_tm")

    # 한국 TM을 위경도로
    reproject(source="korea_data", target_crs="EPSG:4326", output_name="wgs84")

    Args:
        source: 입력 레이어
        target_crs: 목표 좌표계 (예: "EPSG:4326", "EPSG:5186", "EPSG:5179")
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 시스템 기본 좌표계는 EPSG:5186 (한국 TM, 미터 단위)
    - EPSG:4326은 위경도 (도 단위, 거리 계산 부정확)
    - 대부분의 분석은 미터 단위 좌표계에서 수행하는 것이 좋음
    """
    gdf = _get_gdf(source)
    original_crs = gdf.crs
    result = gdf.to_crs(target_crs)
    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"reproject 완료 → ns['{output_name}'] ({original_crs} → {target_crs}, {len(result)}행)\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"reproject 완료 → ns['{output_name}'] ({original_crs} → {target_crs}, 0행)"


# ============================================================
# 5. ATTRIBUTE/SELECTION OPERATIONS (속성/선택)
# ============================================================

@gis_function(category="attribute")
def filter_by_area(
    source: str,
    min_area: float = None,
    max_area: float = None,
    output_name: str = "filtered"
) -> str:
    """
    폴리곤의 면적 범위로 피처를 필터링합니다.

    [언제 사용]
    - "면적이 N 이상", "면적 N~M 사이"
    - 작은 폴리곤 제거 (노이즈 제거)
    - 특정 규모의 영역만 추출

    [호출 예시]
    # 면적 1km² 이상 폴리곤만
    filter_by_area(source="polygons", min_area=1000000, output_name="large_polygons")

    # 면적 100~1000m² 사이
    filter_by_area(source="buildings", min_area=100, max_area=1000, output_name="medium_buildings")

    Args:
        source: 입력 레이어 (폴리곤)
        min_area: 최소 면적 (m², 이상)
        max_area: 최대 면적 (m², 이하)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 면적 단위는 m² (1km² = 1,000,000m²)
    - min_area, max_area 중 하나만 지정해도 됨
    """
    # 타입 변환 (문자열 → 숫자)
    if min_area is not None:
        min_area = float(min_area)
    if max_area is not None:
        max_area = float(max_area)

    gdf = _get_gdf(source)
    original_count = len(gdf)

    areas = gdf.geometry.area
    mask = pd.Series([True] * len(gdf), index=gdf.index)

    if min_area is not None:
        mask = mask & (areas >= min_area)
    if max_area is not None:
        mask = mask & (areas <= max_area)

    result = gdf[mask].copy()
    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"filter_by_area 완료 → ns['{output_name}'] ({original_count} → {len(result)}행)\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"filter_by_area 완료 → ns['{output_name}'] ({original_count} → 0행, 조건에 맞는 데이터 없음)"


@gis_function(category="attribute")
def filter_by_attribute(
    source: str,
    column: str,
    operator: str,
    value=None,
    output_name: str = "filtered"
) -> str:
    """
    속성값 조건으로 피처를 필터링합니다.

    [언제 사용]
    - "서울시만", "인구 100만 이상", "'시'로 끝나는"
    - 특정 조건의 데이터만 추출
    - 숫자 범위, 문자열 패턴 등 다양한 조건

    [호출 예시]
    # 서울시만 (정확히 일치)
    filter_by_attribute(source="sigungu", column="SIDO_NM", operator="==", value="서울특별시", output_name="seoul")

    # 인구 100만 이상
    filter_by_attribute(source="sigungu", column="POP", operator=">=", value=1000000, output_name="large_cities")

    # '시'로 끝나는 지역 (endswith)
    filter_by_attribute(source="sigungu", column="SGG_NM", operator="endswith", value="시", output_name="si_only")

    # '화강암' 포함 (contains)
    filter_by_attribute(source="geology", column="ROCK_NM", operator="contains", value="화강암", output_name="granite")

    # 인구 10만~50만 사이 (between)
    filter_by_attribute(source="sigungu", column="POP", operator="between", value=[100000, 500000], output_name="medium")

    # 여러 값 중 하나 (in)
    filter_by_attribute(source="sigungu", column="SIDO_NM", operator="in", value=["서울특별시", "부산광역시"], output_name="seoul_busan")

    Args:
        source: 입력 레이어 또는 DataFrame
        column: 필터링할 컬럼명 (describe_data로 먼저 확인!)
        operator: 연산자
            - 비교: ==, !=, >, <, >=, <=
            - 문자열: contains(포함), startswith(시작), endswith(끝), regex(정규식)
            - 다중값: in(포함), not_in(제외) - value는 리스트
            - 범위: between - value는 [min, max]
            - NULL: isnull, notnull (value 무시됨)
        value: 비교값 (연산자에 따라 다름)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - column은 반드시 describe_data나 explore로 정확한 이름 확인!
    - 숫자 비교 시 value는 숫자 타입으로 (문자열 "100" 아닌 100)
    - between, in, not_in은 value가 리스트 형태여야 함
    """
    # DataFrame도 허용 (group_statistics 결과 등)
    df = _get_gdf(source, allow_dataframe=True)
    original_count = len(df)

    if column not in df.columns:
        return f"에러: '{column}' 컬럼 없음. 가능한 컬럼: {list(df.columns)}"

    col = df[column]

    # 이중 따옴표 strip: LLM이 "\"금 강\"" 같은 형태로 전달할 경우 처리
    if isinstance(value, str):
        # \"...\" 패턴 제거 (escaped quotes)
        if value.startswith('\\"') and value.endswith('\\"'):
            value = value[2:-2]
        # "..." 패턴도 제거 (JSON 문자열)
        elif value.startswith('"') and value.endswith('"') and len(value) > 2:
            value = value[1:-1]

    # 타입 자동 변환: 컬럼 타입과 value 타입 맞추기
    is_numeric = False
    numeric_value = None
    converted_value = value

    if not isinstance(value, (list, tuple)):
        # 1. value → 숫자 변환 시도 (문자열 "100" → 100.0)
        try:
            numeric_value = float(value)
            is_numeric = True
        except:
            is_numeric = False

        # 2. 역방향: 컬럼이 문자열인데 value가 숫자(또는 숫자 문자열)면 → 문자열로 변환
        if pd.api.types.is_string_dtype(col.dtype) or col.dtype == object:
            if is_numeric:  # 숫자로 파싱 가능한 경우 (원본이 숫자든 문자열이든)
                converted_value = str(int(numeric_value) if numeric_value == int(numeric_value) else numeric_value)
                is_numeric = False  # 문자열 비교로 전환

    # 연산자별 마스크 생성
    if operator == "==":
        mask = col == (numeric_value if is_numeric else converted_value)
    elif operator == "!=":
        mask = col != (numeric_value if is_numeric else converted_value)
    elif operator == ">" and is_numeric:
        mask = col.astype(float) > numeric_value
    elif operator == "<" and is_numeric:
        mask = col.astype(float) < numeric_value
    elif operator == ">=" and is_numeric:
        mask = col.astype(float) >= numeric_value
    elif operator == "<=" and is_numeric:
        mask = col.astype(float) <= numeric_value
    elif operator == "contains":
        mask = col.astype(str).str.contains(str(value), na=False)
    elif operator == "startswith":
        mask = col.astype(str).str.startswith(str(value), na=False)
    elif operator == "endswith":
        mask = col.astype(str).str.endswith(str(value), na=False)
    elif operator == "regex":
        import re
        mask = col.astype(str).str.match(str(value), na=False)
    elif operator in ("in", "isin"):  # isin은 in의 별칭 (pandas 스타일)
        if not isinstance(value, (list, tuple)):
            return f"에러: 'in' 연산자는 리스트가 필요합니다. 예: [\"값1\", \"값2\"]"
        mask = col.isin(value)
    elif operator == "not_in":
        if not isinstance(value, (list, tuple)):
            return f"에러: 'not_in' 연산자는 리스트가 필요합니다. 예: [\"값1\", \"값2\"]"
        mask = ~col.isin(value)
    elif operator == "between":
        if not isinstance(value, (list, tuple)) or len(value) != 2:
            return f"에러: 'between' 연산자는 [min, max] 형태가 필요합니다."
        try:
            min_val, max_val = float(value[0]), float(value[1])
            mask = (col.astype(float) >= min_val) & (col.astype(float) <= max_val)
        except:
            return f"에러: 'between' 연산자는 숫자 범위가 필요합니다."
    elif operator == "isnull":
        mask = col.isna()
    elif operator == "notnull":
        mask = col.notna()
    else:
        return f"에러: 지원하지 않는 연산자 '{operator}'. 가능: ==, !=, >, <, >=, <=, contains, startswith, endswith, regex, in, not_in, between, isnull, notnull"

    result = df[mask].copy()
    ns[output_name] = result

    # 결과 메시지 (value가 리스트면 요약)
    value_str = str(value)
    if isinstance(value, (list, tuple)) and len(value) > 3:
        value_str = f"[{value[0]}, {value[1]}, ... +{len(value)-2}개]"

    # DataFrame인 경우 안내 추가
    data_type = "DataFrame" if not hasattr(result, 'geometry') or result.geometry.isna().all() else "GeoDataFrame"

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]  # 최대 8개 컬럼
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"filter_by_attribute 완료 → ns['{output_name}'] ({original_count} → {len(result)}행, {column} {operator} {value_str}) [{data_type}]\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"filter_by_attribute 완료 → ns['{output_name}'] ({original_count} → 0행, 조건에 맞는 데이터 없음) [{data_type}]"


@gis_function(category="attribute")
def remove_outliers(
    source: str,
    column: str = None,
    method: str = "iqr",
    threshold: float = 3.0,
    output_name: str = "cleaned"
) -> str:
    """
    수치 컬럼의 이상치를 제거하여 새 ns에 저장합니다.
    csv, txt, xlsx, gpkg, shp, geojson, db 등 모든 데이터 소스를 지원합니다.

    [언제 사용]
    - "이상치 제거해줘", "Ns에서 이상한 값 제거"
    - 분석 전 데이터 전처리 단계
    - 특정 컬럼의 극단값 제거
    - csv/txt 파일에서 이상치 제거 후 시각화

    [호출 예시]
    # ns 데이터에서 이상치 제거
    remove_outliers(source="water_data", column="Ns", method="iqr", output_name="water_cleaned")

    # csv 파일에서 직접 이상치 제거
    remove_outliers(source="geodata/monitoring.csv", column="NO3_N", method="3sigma", output_name="no3_cleaned")

    # 여러 방법 동시 적용 (하나라도 걸리면 제거)
    remove_outliers(source="water_data", column="Ns", method="3sigma+mad", output_name="water_cleaned")

    # 제거 후 시각화 (추세분석 아닌 단순 시각화)
    # → visualize_stats(source="water_cleaned", chart_type="line", x="Date", y="Ns")

    Args:
        source: 입력 데이터. ns 이름, 파일 경로(csv/txt/xlsx/gpkg/shp/geojson), db_path:table 모두 가능
        column: 이상치를 판별할 수치 컬럼명 (필수). describe_data로 먼저 확인!
        method: 이상치 판별 방법. '3sigma' (평균±k*σ), 'iqr' (Q1/Q3±k*IQR), 'mad' (중앙값±k*MAD*1.4826). '+'로 결합 가능: '3sigma+mad' (하나라도 걸리면 제거). 기본: iqr
        threshold: 배수/임계값 (기본: 3.0). 작을수록 엄격한 필터
        output_name: 결과 저장 이름 → ns['output_name']
    """
    df = _get_gdf(source, allow_dataframe=True)
    original_count = len(df)

    if not column:
        return "에러: column이 필요합니다. 이상치를 판별할 수치 컬럼을 지정하세요."
    if column not in df.columns:
        return f"에러: '{column}' 컬럼 없음. 가능한 컬럼: {list(df.columns)}"

    # 수치 변환
    df[column] = pd.to_numeric(df[column], errors="coerce")
    if not pd.api.types.is_numeric_dtype(df[column]):
        return f"에러: '{column}' 컬럼이 수치형이 아닙니다."

    vals = df[column].dropna().values
    if len(vals) < 4:
        return f"에러: 유효한 수치 데이터가 {len(vals)}건으로 부족합니다 (최소 4건)."

    # 방법 파싱
    methods = [m.strip().lower() for m in method.split("+") if m.strip()]
    if not methods:
        return "에러: method가 비어 있습니다."
    _valid = {"3sigma", "iqr", "mad"}
    for m in methods:
        if m not in _valid:
            return f"에러: 알 수 없는 방법 '{m}'. 사용 가능: 3sigma, iqr, mad"

    # 이상치 마스크 계산 (union)
    combined_mask = np.zeros(len(df), dtype=bool)
    details = []

    for m in methods:
        if m == "3sigma":
            mu, sigma = float(np.mean(vals)), float(np.std(vals))
            if sigma > 0:
                lo, hi = mu - threshold * sigma, mu + threshold * sigma
                m_mask = df[column].notna() & ((df[column] < lo) | (df[column] > hi))
                combined_mask |= m_mask
                details.append(f"3sigma: [{lo:.4g}, {hi:.4g}], flagged={m_mask.sum()}")
            else:
                details.append("3sigma: skipped (zero std)")
        elif m == "iqr":
            q1, q3 = float(np.percentile(vals, 25)), float(np.percentile(vals, 75))
            iqr_val = q3 - q1
            if iqr_val > 0:
                lo, hi = q1 - threshold * iqr_val, q3 + threshold * iqr_val
                m_mask = df[column].notna() & ((df[column] < lo) | (df[column] > hi))
                combined_mask |= m_mask
                details.append(f"iqr: [{lo:.4g}, {hi:.4g}], flagged={m_mask.sum()}")
            else:
                details.append("iqr: skipped (zero IQR)")
        elif m == "mad":
            median = float(np.median(vals))
            mad_val = float(np.median(np.abs(vals - median)))
            if mad_val > 0:
                lo = median - threshold * mad_val * 1.4826
                hi = median + threshold * mad_val * 1.4826
                m_mask = df[column].notna() & ((df[column] < lo) | (df[column] > hi))
                combined_mask |= m_mask
                details.append(f"mad: [{lo:.4g}, {hi:.4g}], flagged={m_mask.sum()}")
            else:
                details.append("mad: skipped (zero MAD)")

    result = df[~combined_mask]
    n_removed = original_count - len(result)
    ns[output_name] = result

    detail_str = "\n".join(f"  {d}" for d in details)
    preview_cols = [c for c in result.columns if c != 'geometry'][:8]
    if len(result) > 0:
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"remove_outliers 완료 → ns['{output_name}'] ({original_count} → {len(result)}행, {n_removed}건 제거)\n"
            f"방법: {'+'.join(methods)}, threshold={threshold}, 대상 컬럼: {column}\n"
            f"{detail_str}\n"
            f"미리보기:\n{preview}\n\n"
            f"💡 시각화: visualize_stats(source='{output_name}', chart_type='line', x='시간컬럼', y='{column}')\n"
            f"💡 추세분석(사용자 요청 시만): analyze_trend(source='{output_name}', value_col='{column}', ...)"
        )
    else:
        return (
            f"remove_outliers 완료 → ns['{output_name}'] ({original_count} → 0행, 모든 데이터가 이상치로 판별됨)\n"
            f"방법: {'+'.join(methods)}, threshold={threshold}\n"
            f"{detail_str}\n"
            f"⚠️ threshold를 높이거나 다른 방법을 시도하세요."
        )


@gis_function(category="attribute")
def reclassify(
    source: str,
    column: str = None,
    mapping: dict = None,
    rules: list = None,
    new_column: str = None,
    default_value: str = None,
    output_name: str = "reclassified",
    append: bool = False
) -> str:
    """
    속성값을 새로운 분류 체계로 재분류합니다.
    두 가지 모드를 지원합니다:

    ━━━ [모드 1: mapping 모드 - 단일 컬럼 정확 매칭] ━━━

    ⚠️ 중요: mapping은 **정확한 값 일치(exact match)**만 지원합니다!
       ❌ mapping={"주유소": ...} → "현대오일뱅크주유소"는 매칭 안 됨
       → 문자열 포함(contains), 숫자 비교(<=, >=)는 filter_by_attribute 사용

    [언제 사용]
    - "화성암/퇴적암/변성암으로 분류", "주거/상업/녹지로 재분류"
    - 세분류 → 대분류로 통합 (값이 정확히 일치할 때만)
    - 값들을 그룹화하여 새 카테고리 생성

    ⚠️ [대분류 매핑] ★ explore 고유값을 그대로 복사 ★
    N개의 고유값 → M개의 대분류로 통합할 때:
    1️⃣ explore(source, columns="컬럼명")으로 고유값 목록 확인
    2️⃣ explore 결과의 고유값을 **그대로 복사**하여 딕셔너리 키로 사용
    3️⃣ 각 키에 대분류 값 할당

    ❌ 절대 금지:
       - 고유값을 직접 타이핑하거나 추측 (오타, 공백 차이로 매핑 실패)
       - 비슷한 값을 지어내기 ("암회색 셰일..." 같은 값 반복 생성 금지)
       - 행(row) 단위로 나열하기 → 고유값 68개면 키도 68개! (379행 → 379키 ❌)
       - 같은 키를 반복 작성하면 안 됨!
    ✅ explore 결과에서 복사 → 붙여넣기 → 대분류 할당

    예시) explore 결과: {"화강암": 45, "반상화강암": 23, "사암": 31}
       → mapping={"화강암": "화성암", "반상화강암": "화성암", "사암": "퇴적암"}

    [mapping 호출 예시]
    reclassify(source="geology", column="ROCK_NM",
        mapping={"화강암": "화성암", "사암": "퇴적암"},
        default_value="기타", output_name="geology_major")

    ━━━ [모드 2: rules 모드 - 복합 조건 분류] ━━━

    여러 컬럼을 AND 조건으로 결합하여 분류합니다.
    rules 리스트를 순서대로 평가하여 첫 번째 매칭에 할당합니다.

    [언제 사용]
    - 2개 이상 컬럼의 복합 조건으로 점수/등급 부여
    - 조건 우선순위가 있는 분류 (높은 우선순위 rule을 먼저 배치)

    [rules 호출 예시]
    # 복합 조건으로 영향도 점수 부여
    reclassify(source="wells",
        rules=[
            {"if": [["음용여부", "==", "음용"]], "then": 5},
            {"if": [["용도", "==", "생활용"]], "then": 4},
            {"if": [["용도", "==", "농업용"]], "then": 3}
        ],
        new_column="R_Impact", default_value=3, output_name="wells_rated")

    # AND 조건 (모든 조건이 동시 충족)
    reclassify(source="wells",
        rules=[
            {"if": [["추세", "==", "상승"], ["p_value", "<", 0.05]], "then": 5},
            {"if": [["추세", "==", "상승"], ["p_value", "<", 0.1]], "then": 4},
            {"if": [["추세", "==", "하강"], ["p_value", "<", 0.1]], "then": 1}
        ],
        new_column="R_Risk", default_value=3, output_name="wells_rated")

    [rules 형식]
    rules: [{"if": [[컬럼, 연산자, 값], ...], "then": 할당값}, ...]
    - 연산자: ==, !=, <, >, <=, >=, contains, in
    - if 내 조건들은 AND로 결합
    - 순서대로 평가, 첫 매칭에 할당
    - 어떤 rule에도 안 맞으면 default_value 적용

    ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

    Args:
        source: 입력 레이어
        column: [mapping 모드] 재분류할 원본 컬럼명
        mapping: [mapping 모드] {원본값: 새값} 딕셔너리
        rules: [rules 모드] [{"if": [[col, op, val], ...], "then": value}, ...]
        new_column: 새 컬럼명 (mapping 모드 기본값: {column}_재분류)
        default_value: 매핑/규칙에 없는 값의 기본값
        output_name: 결과 저장 이름 → ns['output_name']
        append: True면 기존 매핑값 유지 (mapping 모드 전용)

    [주의]
    - mapping과 rules를 동시에 지정하면 에러
    - mapping 모드: explore(column)로 실제 값 확인 필수
    - rules 모드: 우선순위가 높은 조건을 먼저 배치
    """
    import traceback
    import json as json_module
    try:
        # --- 모드 판별 ---
        has_mapping = mapping is not None
        has_rules = rules is not None

        if has_mapping and has_rules:
            return "에러: mapping과 rules를 동시에 지정할 수 없습니다. 하나만 선택하세요."
        if not has_mapping and not has_rules:
            return "에러: mapping 또는 rules 중 하나를 지정해야 합니다."

        # GeoDataFrame과 DataFrame 모두 지원
        try:
            gdf = _get_gdf(source)
            is_geodataframe = True
        except:
            # DataFrame인 경우 (통계 결과 등)
            if source in ns and isinstance(ns[source], pd.DataFrame):
                gdf = ns[source]
                is_geodataframe = False
            else:
                raise

        # ============================================================
        # rules 모드: 복합 조건 분류
        # ============================================================
        if has_rules:
            if isinstance(rules, str):
                try:
                    rules = json_module.loads(rules)
                except json_module.JSONDecodeError:
                    return "에러: rules가 유효한 JSON이 아닙니다."

            if not isinstance(rules, list) or len(rules) == 0:
                return "에러: rules는 비어있지 않은 리스트여야 합니다."

            if new_column is None:
                return "에러: rules 모드에서는 new_column을 반드시 지정해야 합니다."

            result = gdf.copy()

            # default_value로 초기화
            if default_value is not None:
                result[new_column] = default_value
            else:
                result[new_column] = None

            # 역순으로 적용 (나중 rule이 먼저 덮어쓰이고, 앞 rule이 최종 우선)
            for rule in reversed(rules):
                if not isinstance(rule, dict) or "if" not in rule or "then" not in rule:
                    return f"에러: 각 rule은 {{'if': [...], 'then': 값}} 형태여야 합니다. 받은 값: {rule}"

                conditions = rule["if"]
                then_value = rule["then"]

                if not isinstance(conditions, list) or len(conditions) == 0:
                    return f"에러: rule의 'if'는 비어있지 않은 리스트여야 합니다. 받은 값: {conditions}"

                # AND 조건 마스크 구축
                mask = pd.Series(True, index=result.index)

                for cond in conditions:
                    if not isinstance(cond, (list, tuple)) or len(cond) != 3:
                        return f"에러: 조건은 [컬럼, 연산자, 값] 형태여야 합니다. 받은 값: {cond}"

                    col_name, op, val = cond

                    if col_name not in result.columns:
                        available = [c for c in result.columns if c != 'geometry']
                        return f"에러: '{col_name}' 컬럼 없음. 가능한 컬럼: {available}"

                    col_series = result[col_name]

                    # 숫자 비교 시 타입 맞춤
                    if op in ("<", ">", "<=", ">="):
                        col_series = pd.to_numeric(col_series, errors='coerce')
                        try:
                            val = float(val)
                        except (ValueError, TypeError):
                            return f"에러: 숫자 비교 연산자 '{op}'에 숫자가 아닌 값: {val}"

                    if op == "==":
                        cond_mask = col_series == val
                    elif op == "!=":
                        cond_mask = col_series != val
                    elif op == "<":
                        cond_mask = col_series < val
                    elif op == ">":
                        cond_mask = col_series > val
                    elif op == "<=":
                        cond_mask = col_series <= val
                    elif op == ">=":
                        cond_mask = col_series >= val
                    elif op == "contains":
                        cond_mask = col_series.astype(str).str.contains(str(val), na=False)
                    elif op == "in":
                        if isinstance(val, (list, tuple)):
                            cond_mask = col_series.isin(val)
                        else:
                            cond_mask = col_series.isin([val])
                    else:
                        return f"에러: 지원하지 않는 연산자 '{op}'. 지원: ==, !=, <, >, <=, >=, contains, in"

                    mask = mask & cond_mask

                result.loc[mask, new_column] = then_value

            ns[output_name] = result

            # 결과 요약
            assigned_count = result[new_column].notna().sum() if default_value is None else (result[new_column] != default_value).sum()
            value_counts = result[new_column].value_counts()
            counts_str = ", ".join(f"{v}={c}" for v, c in value_counts.head(10).items())
            if len(value_counts) > 10:
                counts_str += f", ... (+{len(value_counts)-10}개)"

            return (
                f"reclassify(rules) 완료 → ns['{output_name}'] "
                f"(새 컬럼: '{new_column}', {len(rules)}개 규칙 적용, {len(result)}행)\n"
                f"✅ 분포: {counts_str}"
            )

        # ============================================================
        # mapping 모드: 단일 컬럼 정확 매칭 (기존 동작)
        # ============================================================

        # mapping 입력 정규화: JSON 문자열이면 파싱
        if isinstance(mapping, str):
            try:
                mapping = json_module.loads(mapping)
            except json_module.JSONDecodeError:
                return f"에러: mapping이 유효한 JSON이 아닙니다. 딕셔너리 형태로 입력하세요. 예: {{\"원본값\": \"새값\"}}"

        if not isinstance(mapping, dict):
            return f"에러: mapping은 딕셔너리여야 합니다. 받은 타입: {type(mapping).__name__}. 예: {{\"화강암\": \"화성암\", \"편마암\": \"변성암\"}}"

        if column is None:
            return "에러: mapping 모드에서는 column을 반드시 지정해야 합니다."

        if column not in gdf.columns:
            return f"에러: '{column}' 컬럼 없음. 가능한 컬럼: {[c for c in gdf.columns if c != 'geometry']}"

        result = gdf.copy()

        # 새 컬럼명 설정
        if new_column is None:
            new_column = f"{column}_재분류"

        # 매핑 딕셔너리 확장 (튜플 키를 개별 키로 분리 + 타입 변환)
        expanded_mapping = {}
        col_dtype = result[column].dtype

        def convert_key(k):
            """매핑 키를 컬럼 dtype에 맞게 변환"""
            if pd.api.types.is_numeric_dtype(col_dtype):
                # 숫자 컬럼: 키를 숫자로 변환 시도
                try:
                    if pd.api.types.is_integer_dtype(col_dtype):
                        return int(float(k))
                    else:
                        return float(k)
                except (ValueError, TypeError):
                    return k
            else:
                # 문자열 컬럼: 키를 문자열로
                return str(k)

        for key, value in mapping.items():
            if isinstance(key, (list, tuple)):
                for k in key:
                    expanded_mapping[convert_key(k)] = value
            else:
                expanded_mapping[convert_key(key)] = value

        # 재분류 수행
        if append and new_column in result.columns:
            # append 모드: 기존 값 유지하면서 추가 매핑
            # 이미 매핑된 값(원본과 다른 값)은 유지, 원본과 같은 값만 새로 매핑
            original_col = None
            # 원본 컬럼 찾기 (new_column이 파생된 원본)
            for col in result.columns:
                if new_column.startswith(col) and col != new_column:
                    original_col = col
                    break

            if original_col:
                # 원본값과 같은 것만 매핑 (아직 미매핑된 것)
                is_unmapped = result[new_column] == result[original_col]
                mapped_values = result[column].map(expanded_mapping)
                result.loc[is_unmapped, new_column] = mapped_values[is_unmapped].fillna(result.loc[is_unmapped, new_column])
            else:
                # 원본 컬럼을 못 찾으면 현재 컬럼에서 직접 매핑
                mapped_values = result[column].map(expanded_mapping)
                # 매핑된 값만 업데이트 (NaN이 아닌 것만)
                mask = mapped_values.notna()
                result.loc[mask, new_column] = mapped_values[mask]
        elif default_value is not None:
            # 기본값이 있으면 먼저 기본값으로 채우고 매핑
            result[new_column] = result[column].map(expanded_mapping).fillna(default_value)
        else:
            # 기본값이 없으면 매핑되지 않은 값은 원본 유지
            result[new_column] = result[column].map(expanded_mapping).fillna(result[column])

        ns[output_name] = result

        # 결과 요약
        mapped_count = result[column].isin(expanded_mapping.keys()).sum()
        unique_new = result[new_column].nunique()

        append_msg = " (append 모드)" if append else ""

        # 분류된 고유값 목록 (최대 10개)
        unique_values = result[new_column].unique().tolist()
        values_preview = unique_values[:10]
        values_str = str(values_preview)
        if len(unique_values) > 10:
            values_str = values_str[:-1] + f", ... (+{len(unique_values)-10}개)]"

        # 0행 매핑 경고
        if mapped_count == 0 and len(result) > 0:
            actual_values = result[column].unique()[:5].tolist()
            mapping_keys = list(expanded_mapping.keys())[:5]
            return (
                f"⚠️ reclassify 경고: 0행 매핑됨!\n"
                f"   • 컬럼 '{column}'의 실제 값: {actual_values}\n"
                f"   • mapping 키: {mapping_keys}\n"
                f"💡 mapping 키와 컬럼 값이 일치하는지 확인하세요.\n"
                f"   → explore(source='{source}', columns='{column}')로 실제 값 확인"
            )

        return f"reclassify 완료{append_msg} → ns['{output_name}'] (새 컬럼: '{new_column}', {mapped_count}/{len(result)}행 매핑됨)\n✅ 분류 결과: {values_str}\n💡 Tip: create_map(source='{output_name}', style_column='{new_column}')으로 분류 결과를 시각화할 수 있습니다"

    except Exception as e:
        return f"reclassify 에러:\n{traceback.format_exc()}"


@gis_function(category="attribute")
def calculate_field(
    source: str,
    new_column: str,
    operation: str,
    source_column: str = None,
    second_column: str = None,
    constant_value: str = None,
    columns: list = None,
    output_name: str = "calculated"
) -> str:
    """
    연산 타입을 선택하여 새 컬럼을 계산합니다.

    [언제 사용]
    - "인구 밀도 계산", "면적당 가격", "비율 계산"
    - 기존 컬럼들의 사칙연산/비율 계산
    - 고정값/라벨 할당
    - "12개 월별 컬럼 합산", "여러 항목의 평균" (다중 컬럼 행 집계)

    [호출 예시]
    # 인구 밀도 계산 (인구/면적)
    calculate_field(
        source="population_data",
        new_column="density",
        operation="divide",
        source_column="POPULATION",
        second_column="area_km2",
        output_name="with_density"
    )

    # 면적 * 100 (상수 연산) - 숫자는 constant_value에!
    calculate_field(
        source="land_data",
        new_column="area_ha",
        operation="multiply",
        source_column="AREA",
        constant_value="0.0001",
        output_name="with_area_ha"
    )

    # 고정값 할당 (라벨 붙이기)
    calculate_field(
        source="buffer_1km",
        new_column="label",
        operation="assign",
        constant_value="1km",
        output_name="labeled_buffer"
    )

    # 컬럼값 복사
    calculate_field(
        source="data",
        new_column="name_backup",
        operation="copy",
        source_column="NAME",
        output_name="with_backup"
    )

    # ★ 12개 월별 강수량 합산 (다중 컬럼 행 집계)
    calculate_field(
        source="rainfall",
        new_column="annual_sum",
        operation="row_sum",
        columns=["1월","2월","3월","4월","5월","6월","7월","8월","9월","10월","11월","12월"],
        output_name="with_annual"
    )

    # ★ 여러 항목의 평균
    calculate_field(
        source="scores",
        new_column="avg_score",
        operation="row_mean",
        columns=["math","english","science"],
        output_name="with_avg"
    )

    Args:
        source: 입력 레이어
        new_column: 새로 생성할 컬럼명
        operation: 연산 타입
            - 2컬럼 연산: add, subtract, multiply, divide, mod, power
            - 다중 컬럼 행 집계: row_sum, row_mean, row_min, row_max, row_std (columns 필수)
            - 기타: assign, copy
        source_column: 첫 번째 피연산자 컬럼 (2컬럼 연산/copy 시)
        second_column: 두 번째 피연산자 컬럼 (없으면 constant_value 사용)
        constant_value: 상수값 (assign 시 할당할 값, 또는 second_column 대신 사용) ⚠️ 숫자도 여기에!
        columns: 다중 컬럼 리스트 (row_sum/row_mean/row_min/row_max/row_std 시 필수)
        output_name: 결과 저장 이름 → ns['output_name']

    [operation 설명]
    - add: source_column + second_column (또는 source_column + constant_value)
    - subtract: source_column - second_column (또는 source_column - constant_value)
    - multiply: source_column * second_column (또는 source_column * constant_value)
    - divide: source_column / second_column (또는 source_column / constant_value)
    - mod: source_column % second_column (나머지)
    - power: source_column ** second_column (거듭제곱)
    - assign: 모든 행에 constant_value 값 할당 (라벨 붙이기용)
    - copy: source_column 값을 그대로 복사
    - row_sum: columns에 지정된 여러 컬럼의 행별 합계
    - row_mean: columns에 지정된 여러 컬럼의 행별 평균
    - row_min: columns에 지정된 여러 컬럼의 행별 최솟값
    - row_max: columns에 지정된 여러 컬럼의 행별 최댓값
    - row_std: columns에 지정된 여러 컬럼의 행별 표준편차
    """
    import traceback
    import numpy as np

    try:
        # DataFrame도 허용 (속성 연산은 geometry 불필요)
        gdf = _get_gdf(source, allow_dataframe=True)
        result = gdf.copy()

        # columns가 문자열이면 JSON 파싱
        if isinstance(columns, str):
            import json as json_module
            try:
                columns = json_module.loads(columns)
            except Exception:
                return f"에러: columns를 JSON으로 파싱할 수 없습니다: {columns}"

        # operation 유효성 검사
        valid_ops = ["add", "subtract", "multiply", "divide", "mod", "power", "assign", "copy",
                     "row_sum", "row_mean", "row_min", "row_max", "row_std"]
        if operation not in valid_ops:
            return f"에러: operation은 {valid_ops} 중 하나여야 합니다. 입력값: '{operation}'"

        # === 다중 컬럼 행 집계 (row_sum/row_mean/row_min/row_max/row_std) ===
        row_ops = {"row_sum", "row_mean", "row_min", "row_max", "row_std"}
        if operation in row_ops:
            if not columns or not isinstance(columns, list) or len(columns) < 2:
                return f"에러: {operation} 연산에는 columns 리스트(2개 이상)가 필요합니다."

            # 중복 컬럼 제거 (순서 유지)
            columns = list(dict.fromkeys(columns))

            missing = [c for c in columns if c not in result.columns]
            if missing:
                available = [c for c in result.columns if c != 'geometry']
                return f"에러: 컬럼 없음 {missing}. 사용 가능: {available}"

            # 숫자형 변환
            numeric_df = result[columns].apply(pd.to_numeric, errors='coerce')

            if operation == "row_sum":
                result[new_column] = numeric_df.sum(axis=1, min_count=1)
            elif operation == "row_mean":
                result[new_column] = numeric_df.mean(axis=1)
            elif operation == "row_min":
                result[new_column] = numeric_df.min(axis=1)
            elif operation == "row_max":
                result[new_column] = numeric_df.max(axis=1)
            elif operation == "row_std":
                result[new_column] = numeric_df.std(axis=1)

            ns[output_name] = result

            if len(result) > 0:
                preview_cols = [new_column] + columns[:5]
                preview_cols = [c for c in preview_cols if c in result.columns][:8]
                preview = result[preview_cols].head(5).to_string(index=False)

                new_col_data = result[new_column]
                stats = f"최소={new_col_data.min():.4g}, 최대={new_col_data.max():.4g}, 평균={new_col_data.mean():.4g}"
                nan_count = int(new_col_data.isna().sum())
                nan_info = f", NaN={nan_count}건" if nan_count > 0 else ""

                return (
                    f"calculate_field 완료 → ns['{output_name}'] (새 컬럼: '{new_column}', "
                    f"operation={operation}, {len(columns)}개 컬럼 집계)\n"
                    f"대상 컬럼: {columns}\n"
                    f"통계: {stats}{nan_info}\n"
                    f"미리보기:\n{preview}"
                )
            else:
                return f"calculate_field 완료 → ns['{output_name}'] (새 컬럼: '{new_column}', 0행)"

        # === assign: 고정값 할당 ===
        if operation == "assign":
            if constant_value is None:
                return "에러: assign 연산에는 constant_value 값이 필요합니다."
            # 숫자 문자열이면 숫자로 변환
            try:
                if '.' in str(constant_value):
                    result[new_column] = float(constant_value)
                else:
                    result[new_column] = int(constant_value)
            except (ValueError, TypeError):
                # 문자열로 할당
                result[new_column] = str(constant_value)

        # === copy: 컬럼 복사 ===
        elif operation == "copy":
            if source_column is None:
                return "에러: copy 연산에는 source_column이 필요합니다."
            if source_column not in result.columns:
                available = [c for c in result.columns if c != 'geometry']
                return f"에러: '{source_column}' 컬럼이 없습니다. 사용 가능: {available}"
            result[new_column] = result[source_column]

        # === 사칙연산 ===
        else:
            if source_column is None:
                return f"에러: {operation} 연산에는 source_column이 필요합니다."
            if source_column not in result.columns:
                available = [c for c in result.columns if c != 'geometry']
                return f"에러: '{source_column}' 컬럼이 없습니다. 사용 가능: {available}"

            # 첫 번째 피연산자
            val_a = result[source_column].astype(float)

            # 두 번째 피연산자 (second_column 또는 constant_value)
            if second_column is not None:
                if second_column not in result.columns:
                    available = [c for c in result.columns if c != 'geometry']
                    return f"에러: '{second_column}' 컬럼이 없습니다. 사용 가능: {available}"
                val_b = result[second_column].astype(float)
            elif constant_value is not None:
                try:
                    val_b = float(constant_value)
                except (ValueError, TypeError):
                    return f"에러: constant_value '{constant_value}'를 숫자로 변환할 수 없습니다."
            else:
                return f"에러: {operation} 연산에는 second_column 또는 constant_value가 필요합니다."

            # 연산 수행
            with np.errstate(divide='ignore', invalid='ignore'):
                if operation == "add":
                    calc_result = val_a + val_b
                elif operation == "subtract":
                    calc_result = val_a - val_b
                elif operation == "multiply":
                    calc_result = val_a * val_b
                elif operation == "divide":
                    calc_result = val_a / val_b
                    # inf를 nan으로 변환
                    if hasattr(calc_result, 'replace'):
                        calc_result = calc_result.replace([np.inf, -np.inf], np.nan)
                elif operation == "mod":
                    calc_result = val_a % val_b
                elif operation == "power":
                    calc_result = val_a ** val_b

            result[new_column] = calc_result

        ns[output_name] = result

        # 결과 미리보기
        if len(result) > 0:
            preview_cols = [c for c in result.columns if c != 'geometry'][:8]
            if new_column not in preview_cols:
                preview_cols = [new_column] + preview_cols[:7]
            preview = result[preview_cols].head(5).to_string(index=False)
            op_desc = f"operation={operation}"
            if source_column:
                op_desc += f", source_column={source_column}"
            if second_column:
                op_desc += f", second_column={second_column}"
            if constant_value:
                op_desc += f", constant_value={constant_value}"

            # === 컬럼 통계 추가 ===
            # source_column과 new_column에 대한 통계 정보 제공 (비율 계산 등에 유용)
            stats_info = ""
            try:
                # source_column 통계 (숫자형일 경우)
                if source_column and source_column in result.columns:
                    src_col = result[source_column]
                    if np.issubdtype(src_col.dtype, np.number):
                        stats_info += f"\n\n📊 '{source_column}' 통계: 합계={src_col.sum():,.2f}, 평균={src_col.mean():,.2f}, 최소={src_col.min():,.2f}, 최대={src_col.max():,.2f}"

                # new_column 통계 (숫자형일 경우)
                new_col = result[new_column]
                if np.issubdtype(new_col.dtype, np.number):
                    stats_info += f"\n📊 '{new_column}' 통계: 합계={new_col.sum():,.2f}, 평균={new_col.mean():,.2f}, 최소={new_col.min():,.2f}, 최대={new_col.max():,.2f}"
            except Exception:
                pass  # 통계 계산 실패 시 무시

            return (
                f"calculate_field 완료 → ns['{output_name}'] (새 컬럼: '{new_column}', {op_desc})\n"
                f"미리보기:\n{preview}"
                f"{stats_info}"
            )
        else:
            return f"calculate_field 완료 → ns['{output_name}'] (새 컬럼: '{new_column}', 0행)"

    except Exception as e:
        return f"calculate_field 에러:\n{traceback.format_exc()}"


@gis_function(category="attribute")
def select_by_location(
    source: str,
    selector: str,
    predicate: str = "intersects",
    output_name: str = "selected"
) -> str:
    """
    공간 조건으로 피처를 선택(필터링)합니다.

    [언제 사용]
    - "서울시에 있는 관정", "한강 유역과 겹치는 시군구"
    - 특정 영역 내/겹치는 피처만 추출
    - spatial_join과 달리 속성 결합 없이 필터링만

    [호출 예시]
    # 서울시 영역에 있는 관정
    select_by_location(source="wells", selector="seoul_boundary", predicate="within", output_name="seoul_wells")

    # 한강 유역과 겹치는 시군구
    select_by_location(source="sigungu", selector="hangang_basin", predicate="intersects", output_name="hangang_sigungu")

    Args:
        source: 선택 대상 레이어 (이 레이어에서 조건에 맞는 것 추출)
        selector: 선택 기준 영역
        predicate: 공간 조건
            - intersects: 겹치거나 접하는 (가장 많이 사용)
            - within: 완전히 안에 있는
            - contains: 완전히 포함하는
            - touches: 경계만 접하는
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - spatial_join과 차이: 이 함수는 필터링만, spatial_join은 속성도 결합
    - 단순히 영역 내 피처 추출에는 이 함수가 더 효율적
    """
    target = _get_gdf(source)
    selector_gdf = _get_gdf(selector)
    original_count = len(target)

    if target.crs != selector_gdf.crs:
        selector_gdf = selector_gdf.to_crs(target.crs)

    # 선택자를 하나로 합침
    selector_union = selector_gdf.unary_union

    if predicate == "intersects":
        mask = target.geometry.intersects(selector_union)
    elif predicate == "contains":
        mask = target.geometry.contains(selector_union)
    elif predicate == "within":
        mask = target.geometry.within(selector_union)
    elif predicate == "touches":
        mask = target.geometry.touches(selector_union)
    else:
        return f"에러: 지원하지 않는 predicate '{predicate}'"

    result = target[mask].copy()
    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"select_by_location 완료 → ns['{output_name}'] ({original_count} → {len(result)}행, predicate={predicate})\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"select_by_location 완료 → ns['{output_name}'] ({original_count} → 0행, 조건에 맞는 데이터 없음)"


@gis_function(category="attribute")
def calculate_area(
    source: str,
    area_column: str = "area",
    output_name: str = "with_area"
) -> str:
    """
    각 폴리곤의 면적을 계산하여 속성 컬럼으로 추가합니다.

    [언제 사용]
    - "면적 계산", "크기 구하기"
    - 면적 기반 통계, 비율 계산의 전처리
    - 면적 순위 정렬에 필요

    [호출 예시]
    # 시군구 면적 계산
    calculate_area(source="sigungu", area_column="AREA_M2", output_name="sigungu_with_area")

    Args:
        source: 입력 레이어 (폴리곤)
        area_column: 면적 저장할 컬럼명 (기본값: area)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 면적 단위는 m² (좌표계가 EPSG:5186 미터 기준)
    - km²로 변환: area / 1000000
    - 기존에 같은 이름의 컬럼이 있으면 덮어씀
    """
    gdf = _get_gdf(source)
    result = gdf.copy()
    result[area_column] = gdf.geometry.area
    ns[output_name] = result

    # 결과 미리보기 추가 (면적 컬럼 포함)
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        # 면적 컬럼이 포함되도록 보장
        if area_column not in preview_cols:
            preview_cols = [area_column] + preview_cols[:7]
        preview = result[preview_cols].head(5).to_string(index=False)

        # === 면적 통계 추가 (비율 계산에 유용) ===
        area_col = result[area_column]
        total_area_m2 = area_col.sum()
        total_area_km2 = total_area_m2 / 1_000_000
        avg_area_m2 = area_col.mean()
        min_area_m2 = area_col.min()
        max_area_m2 = area_col.max()

        stats_info = (
            f"\n\n📊 '{area_column}' 통계:\n"
            f"   • 총 면적: {total_area_m2:,.2f} m² ({total_area_km2:,.4f} km²)\n"
            f"   • 평균: {avg_area_m2:,.2f} m², 최소: {min_area_m2:,.2f} m², 최대: {max_area_m2:,.2f} m²"
        )

        return (
            f"calculate_area 완료 → ns['{output_name}'] (컬럼: {area_column}, {len(result)}행)\n"
            f"미리보기:\n{preview}"
            f"{stats_info}"
        )
    else:
        return f"calculate_area 완료 → ns['{output_name}'] (0행)"


@gis_function(category="attribute")
def calculate_length(
    source: str,
    length_column: str = "length",
    output_name: str = "with_length"
) -> str:
    """
    라인/폴리곤 경계의 길이를 계산하여 컬럼으로 추가합니다.

    [언제 사용]
    - "길이 계산", "둘레 구하기"
    - 도로/하천의 총 길이 계산
    - 폴리곤 경계선 길이(둘레) 계산

    [호출 예시]
    # 하천 길이 계산
    calculate_length(source="rivers", length_column="LENGTH_M", output_name="rivers_with_length")

    Args:
        source: 입력 레이어 (라인 또는 폴리곤)
        length_column: 길이 저장할 컬럼명 (기본값: length)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 길이 단위는 미터 (좌표계가 EPSG:5186 미터 기준)
    - 폴리곤의 경우 경계선 길이(둘레)가 계산됨
    - km로 변환: length / 1000
    """
    gdf = _get_gdf(source)
    result = gdf.copy()
    result[length_column] = gdf.geometry.length
    ns[output_name] = result

    # 결과 미리보기 추가 (길이 컬럼 포함)
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        if length_column not in preview_cols:
            preview_cols = [length_column] + preview_cols[:7]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"calculate_length 완료 → ns['{output_name}'] (컬럼: {length_column})\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"calculate_length 완료 → ns['{output_name}'] (0행)"


# ============================================================
# 6. AGGREGATION OPERATIONS (집계)
# ============================================================

@gis_function(category="aggregation")
def aggregate(
    source: str,
    group_by_column: str,
    agg_column: str,
    agg_func: str = "sum",
    output_name: str = "aggregated"
) -> str:
    """
    그룹별로 속성값을 집계하고 지오메트리도 병합합니다.

    [언제 사용]
    - "시도별 총 인구", "유역별 평균 고도"
    - 그룹화 + 통계 계산 + 지오메트리 병합을 한번에
    - dissolve와 비슷하지만 통계 계산에 특화

    [호출 예시]
    # 시도별 총 인구
    aggregate(source="sigungu", group_by_column="SIDO_NM", agg_column="POP", agg_func="sum", output_name="sido_pop")

    # 유역별 평균 면적
    aggregate(source="watershed", group_by_column="대권역명", agg_column="AREA", agg_func="mean", output_name="basin_area")

    Args:
        source: 입력 레이어 또는 DataFrame (DB테이블, CSV 등도 가능!)
        group_by_column: 그룹화 기준 컬럼 (describe_data로 확인)
        agg_column: 집계할 숫자 컬럼
        agg_func: 집계 함수 - sum(합계), mean(평균), count(개수), nunique(고유값 개수), min, max, std(표준편차)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - GeoDataFrame: 결과의 지오메트리가 그룹별로 병합됨 (dissolve)
    - DataFrame: geometry 없이 순수 집계만 (pandas groupby, 대용량도 빠름)
    - agg_column은 숫자형 컬럼이어야 함
    - count는 전체 행 수, nunique는 고유값 개수 (예: 고유 관측소 수)

    [⚠️ 포인트 데이터 집계 후 spatial_join 주의]
    - 포인트 데이터를 aggregate하면 포인트들이 MultiPoint로 병합됨
    - 이 결과를 spatial_join의 join_with로 사용하면 predicate가 의미 없어짐!
    - ❌ 잘못된 패턴: aggregate(points) → spatial_join(polygons, aggregated_points)
    - ✅ 올바른 패턴: spatial_join(polygons, points) → aggregate(joined_result)
    - 예: "관정이 없는 시군구" → spatial_join(sigungu, wells, how="left") → filter null
    """
    # DataFrame도 허용 (DB 테이블, CSV 등)
    gdf = _get_gdf(source, allow_dataframe=True)
    is_geodataframe = hasattr(gdf, 'geometry') and 'geometry' in gdf.columns

    # 복수 컬럼 그룹화 시도 감지 및 안내
    if ',' in group_by_column:
        cols = [c.strip() for c in group_by_column.split(',')]
        return (
            f"에러: aggregate는 단일 컬럼 그룹화만 지원합니다.\n"
            f"💡 복수 컬럼({cols[0]}, {cols[1]}) 그룹화가 필요하면:\n"
            f"  - cross_tabulate(source='{source}', row_column='{cols[0]}', col_column='{cols[1]}', ...)\n"
            f"  - 또는 zonal_category_proportion(zones_source=..., category_column='{cols[1]}', ...)"
        )

    if group_by_column not in gdf.columns:
        return f"에러: '{group_by_column}' 컬럼 없음"
    if agg_column not in gdf.columns:
        return f"에러: '{agg_column}' 컬럼 없음"

    # DataFrame (geometry 없음) → pandas groupby 사용 (빠름)
    if not is_geodataframe:
        import pandas as pd
        agg_dict = {agg_column: agg_func}
        result = gdf.groupby(group_by_column).agg(agg_dict).reset_index()
        ns[output_name] = result
    else:
        # GeoDataFrame → dissolve로 geometry 병합
        # nunique는 dissolve가 미지원 → pandas groupby로 우회
        if agg_func == "nunique":
            import pandas as pd
            stats = gdf.groupby(group_by_column)[agg_column].nunique().reset_index()
            # geometry는 first로 대표값 유지
            geo = gdf.dissolve(by=group_by_column).reset_index()[[group_by_column, 'geometry']]
            result = geo.merge(stats, on=group_by_column)
            ns[output_name] = result
        else:
            # 대용량 데이터 차단: dissolve는 지오메트리 병합으로 매우 느림
            if len(gdf) > 10000:
                return (
                    f"⛔ aggregate 중단: 데이터가 너무 큽니다 ({len(gdf)}행)\n"
                    f"원인: dissolve의 지오메트리 병합이 매우 느림 (타임아웃 예상)\n"
                    f"💡 대안:\n"
                    f"  - 통계만 필요하면 geometry 없이 로드 후 aggregate\n"
                    f"  - 시각화 필요 → 작은 데이터로 필터링 후 시도"
                )

            agg_dict = {agg_column: agg_func}
            result = gdf.dissolve(by=group_by_column, aggfunc=agg_dict).reset_index()
            ns[output_name] = result

    # 결과 미리보기 추가 (집계 결과 표시)
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        # group_by_column과 agg_column이 포함되도록 보장
        if group_by_column not in preview_cols:
            preview_cols = [group_by_column] + preview_cols[:7]
        if agg_column not in preview_cols and len(preview_cols) < 8:
            preview_cols.append(agg_column)
        preview = result[preview_cols].head(5).to_string(index=False)

        # === 집계 결과 전체 통계 추가 (비율 계산에 유용) ===
        import numpy as np
        stats_info = ""
        try:
            agg_values = result[agg_column]
            if np.issubdtype(agg_values.dtype, np.number):
                total = agg_values.sum()
                mean_val = agg_values.mean()
                min_val = agg_values.min()
                max_val = agg_values.max()
                stats_info = (
                    f"\n\n📊 '{agg_column}' 전체 통계:\n"
                    f"   • 총합: {total:,.2f}\n"
                    f"   • 평균: {mean_val:,.2f}, 최소: {min_val:,.2f}, 최대: {max_val:,.2f}"
                )
        except Exception:
            pass  # 통계 계산 실패 시 무시

        return (
            f"aggregate 완료 → ns['{output_name}']\n"
            f"⚠️ 집계된 컬럼: '{agg_column}' ← 다음 호출에서 이 이름 그대로 사용\n"
            f"  그룹: {group_by_column}, 집계: {agg_func}, {len(result)}행\n"
            f"미리보기:\n{preview}"
            f"{stats_info}"
        )
    else:
        return f"aggregate 완료 → ns['{output_name}'] (0행)"


@gis_function(category="aggregation")
def zonal_statistics_vector(
    zone_source: str,
    value_source: str,
    value_column: str,
    stats: str = "mean",
    output_name: str = "zonal_stats",
    **kwargs
) -> str:
    """
    영역(zone) 폴리곤별로 다른 **벡터 레이어**의 속성값을 집계합니다.

    ⚠️ 파라미터 주의: source 아님! → zone_source(영역) + value_source(값 벡터)

    [언제 사용]
    - "시군구별 관정 개수", "유역별 평균 인구", "구별 시설물 수"
    - 영역 폴리곤 내에 있는 포인트/폴리곤의 **속성(컬럼값)**을 집계
    - 공간 조인 + 그룹별 집계를 한번에

    [호출 예시]
    # 시군구별 관정 개수 (count는 아무 컬럼이나 가능)
    zonal_statistics_vector(zone_source="sigungu", value_source="wells", value_column="관정", stats="count")

    # 유역별 평균 인구
    zonal_statistics_vector(zone_source="watershed", value_source="sigungu", value_column="인구", stats="mean")

    Args:
        zone_source: 영역 레이어 (폴리곤) - 이 영역별로 집계
        value_source: 값 레이어 (벡터만!) - 이 레이어의 속성값을 집계. ⚠️ 래스터(.tif) 불가!
        value_column: 집계할 컬럼명 (value_source의 컬럼)
        stats: 통계 종류 - mean, sum, count, nunique(고유값 개수), min, max
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 결과는 zone_source에 '{value_column}_{stats}' 컬럼이 추가된 형태
    - count는 영역 내 피처 개수 (아무 컬럼이나 지정 가능)

    [⚠️ 래스터 통계가 필요하면]
    - "시군구별 평균 고도", "유역별 평균 경사도" 등 **래스터 값** 통계는
    - → zonal_statistics(zones=..., raster=...) 사용!
    """
    # 잘못된 파라미터명 감지 (source 등)
    if kwargs:
        bad_params = list(kwargs.keys())
        return (
            f"⚠️ 잘못된 파라미터: {bad_params}\n"
            f"[이 함수의 파라미터]\n"
            f"  - zone_source: 영역 벡터 (폴리곤)\n"
            f"  - value_source: 값 벡터 (포인트/폴리곤)\n"
            f"  - value_column: 집계할 컬럼명\n"
            f"  ※ 'source'가 아닙니다!\n\n"
            f"[올바른 사용법]\n"
            f"  zonal_statistics_vector(zone_source='sigungu', value_source='wells', value_column='depth', stats='mean')"
        )

    # 래스터 소스 감지
    if value_source.endswith('.tif') or 'dem' in value_source.lower() or 'slope' in value_source.lower():
        return (
            f"⚠️ 에러: '{value_source}'는 래스터입니다.\n"
            f"[해결 방법]\n"
            f"  - 래스터 값 통계(고도, 경사도 등)는 zonal_statistics 사용:\n"
            f"    zonal_statistics(zone_source='{zone_source}', value_source='{value_source}', stats='mean')"
        )

    zones = _get_gdf(zone_source)
    values = _get_gdf(value_source)

    if value_column not in values.columns:
        available_cols = [c for c in values.columns if c != 'geometry'][:10]
        return (
            f"⚠️ 에러: '{value_column}' 컬럼이 '{value_source}'에 없습니다.\n"
            f"[사용 가능한 컬럼]: {available_cols}"
        )

    if zones.crs != values.crs:
        values = values.to_crs(zones.crs)

    # sjoin이 생성하는 index_right/index_left 컬럼 충돌 방지
    # 기존에 이 컬럼들이 있으면 이름 변경 (삭제하면 데이터 손실 가능)
    for col in ['index_right', 'index_left']:
        if col in values.columns:
            i = 1
            new_name = f"{col}_{i}"
            while new_name in values.columns:
                i += 1
                new_name = f"{col}_{i}"
            values = values.rename(columns={col: new_name})
        if col in zones.columns:
            i = 1
            new_name = f"{col}_{i}"
            while new_name in zones.columns:
                i += 1
                new_name = f"{col}_{i}"
            zones = zones.rename(columns={col: new_name})

    # 공간 조인
    joined = gpd.sjoin(values, zones, how="inner", predicate="intersects")

    # 그룹별 통계
    if stats == "mean":
        stats_result = joined.groupby('index_right')[value_column].mean()
    elif stats == "sum":
        stats_result = joined.groupby('index_right')[value_column].sum()
    elif stats == "count":
        stats_result = joined.groupby('index_right')[value_column].count()
    elif stats == "min":
        stats_result = joined.groupby('index_right')[value_column].min()
    elif stats == "max":
        stats_result = joined.groupby('index_right')[value_column].max()
    elif stats == "nunique":
        stats_result = joined.groupby('index_right')[value_column].nunique()
    else:
        return f"에러: 지원하지 않는 통계 '{stats}'"

    # 결과를 zones에 병합
    result = zones.copy()
    stats_col = f'{value_column}_{stats}'
    result[stats_col] = result.index.map(stats_result)

    ns[output_name] = result

    # 결과 미리보기 추가
    if len(result) > 0:
        preview_cols = [c for c in result.columns if c != 'geometry'][:8]
        # 통계 컬럼이 포함되도록 보장
        if stats_col not in preview_cols:
            preview_cols = [stats_col] + preview_cols[:7]
        preview = result[preview_cols].head(5).to_string(index=False)
        return (
            f"zonal_statistics_vector 완료 → ns['{output_name}']\n"
            f"⚠️ 생성된 컬럼: '{stats_col}' ← 다음 호출에서 이 이름 그대로 사용\n"
            f"미리보기:\n{preview}"
        )
    else:
        return f"zonal_statistics_vector 완료 → ns['{output_name}'] (0행)"


# ============================================================
# 7. CONVERSION OPERATIONS (변환)
# ============================================================

@gis_function(category="conversion")
def points_to_line(
    source: str,
    group_column: str = None,
    order_column: str = None,
    output_name: str = "lines"
) -> str:
    """
    포인트들을 순서대로 연결하여 라인을 생성합니다.

    [언제 사용]
    - GPS 포인트를 이동 경로로 변환
    - 측점들을 연결하여 선 생성
    - 그룹별로 별도 라인 생성 가능

    [호출 예시]
    # GPS 포인트를 경로로 (시간순 정렬)
    points_to_line(source="gps_points", order_column="timestamp", output_name="route")

    # 그룹별 별도 라인
    points_to_line(source="survey_points", group_column="route_id", order_column="seq", output_name="survey_routes")

    Args:
        source: 포인트 레이어
        group_column: 그룹화 컬럼 (그룹별 별도 라인 생성, 선택)
        order_column: 정렬 컬럼 (연결 순서 지정, 선택)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 최소 2개 포인트 필요
    - order_column 없으면 원본 순서대로 연결
    """
    gdf = _get_gdf(source)

    if order_column and order_column in gdf.columns:
        gdf = gdf.sort_values(order_column)

    if group_column and group_column in gdf.columns:
        lines = []
        groups = []
        for name, group in gdf.groupby(group_column):
            if len(group) >= 2:
                line = LineString(group.geometry.tolist())
                lines.append(line)
                groups.append(name)
        result = gpd.GeoDataFrame({group_column: groups, 'geometry': lines}, crs=gdf.crs)
    else:
        if len(gdf) >= 2:
            line = LineString(gdf.geometry.tolist())
            result = gpd.GeoDataFrame({'geometry': [line]}, crs=gdf.crs)
        else:
            return "에러: 라인을 만들려면 최소 2개의 포인트가 필요합니다"

    ns[output_name] = result
    return f"points_to_line 완료 → ns['{output_name}'] ({len(result)}개 라인)"


@gis_function(category="conversion")
def line_to_polygon(
    source: str,
    output_name: str = "polygons"
) -> str:
    """
    닫힌 라인(또는 라인을 닫아서)을 폴리곤으로 변환합니다.

    [언제 사용]
    - 경계선 라인을 영역 폴리곤으로 변환
    - 닫힌 라인 데이터를 면적 계산 가능한 폴리곤으로

    [호출 예시]
    # 경계 라인을 폴리곤으로
    line_to_polygon(source="boundary_lines", output_name="boundary_polygons")

    Args:
        source: 라인 레이어
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 열린 라인은 시작점과 끝점을 연결하여 닫음
    - 자기 교차하는 라인은 유효하지 않은 폴리곤이 될 수 있음
    - MultiLineString도 지원 (각 파트를 개별 폴리곤으로)
    """
    from shapely.geometry import LineString, MultiLineString, LinearRing
    from shapely.ops import polygonize

    gdf = _get_gdf(source)

    def line_to_poly(geom):
        """단일 지오메트리를 폴리곤으로 변환"""
        if geom is None or geom.is_empty:
            return None

        # LinearRing은 직접 폴리곤으로
        if isinstance(geom, LinearRing):
            return Polygon(geom)

        # LineString 처리
        if isinstance(geom, LineString):
            coords = list(geom.coords)
            if len(coords) < 3:
                return None
            # 닫히지 않았으면 닫음
            if coords[0] != coords[-1]:
                coords.append(coords[0])
            return Polygon(coords)

        # MultiLineString 처리 - polygonize 사용
        if isinstance(geom, MultiLineString):
            try:
                # polygonize는 라인들로부터 폴리곤을 생성
                polys = list(polygonize(geom))
                if polys:
                    # 여러 폴리곤이면 가장 큰 것 반환 (외곽선)
                    return max(polys, key=lambda p: p.area)
                else:
                    # polygonize 실패시 convex_hull로 대체
                    return geom.convex_hull
            except:
                return geom.convex_hull

        # 그 외 (이미 Polygon 등)
        return geom

    polygons = []
    for geom in gdf.geometry:
        poly = line_to_poly(geom)
        polygons.append(poly)

    result = gdf.copy()
    result['geometry'] = polygons

    # None 제거
    result = result[result.geometry.notna()]

    ns[output_name] = result
    return f"line_to_polygon 완료 → ns['{output_name}'] ({len(result)}개 폴리곤)"


@gis_function(category="conversion")
def split_column(
    source: str,
    column: str,
    delimiter: str = " ",
    index: int = 0,
    new_column: str = None,
    output_name: str = None
) -> str:
    """
    문자열 컬럼을 구분자로 분리하여 특정 부분을 추출합니다.

    [언제 사용]
    - "서울특별시 강남구" → "서울특별시" (시도만 추출)
    - "서울특별시 강남구" → "강남구" (시군구만 추출)
    - "2024-01-15" → "2024" (연도만 추출)
    - 복합 문자열에서 일부만 필요할 때

    [호출 예시]
    # "서울특별시 강남구"에서 시도만 추출
    split_column(source="sigungu", column="FULL_NM", delimiter=" ", index=0, new_column="SIDO")

    # "서울특별시 강남구"에서 시군구만 추출
    split_column(source="sigungu", column="FULL_NM", delimiter=" ", index=1, new_column="SGG")

    # 날짜에서 연도만 추출
    split_column(source="data", column="DATE", delimiter="-", index=0, new_column="YEAR")

    Args:
        source: 입력 데이터 (파일 경로 또는 ns 이름)
        column: 분리할 문자열 컬럼명
        delimiter: 구분자 (기본값: 공백 " ")
        index: 가져올 위치 (0=첫번째, 1=두번째, -1=마지막)
        new_column: 결과를 저장할 새 컬럼명 (생략시 원본 컬럼명_split)
        output_name: 결과 저장 이름 (생략시 원본 이름 덮어씀)

    [주의]
    - index가 범위를 벗어나면 빈 문자열 또는 None 반환
    - 구분자가 없는 행은 원본 값 그대로 유지 (index=0일 때)
    """
    # 빈 delimiter → 공백으로 자동 대체 (graceful fallback)
    if not delimiter:
        delimiter = " "

    # index 타입 변환 (문자열 → 정수)
    index = int(index)

    gdf = _get_gdf(source, allow_dataframe=True)

    if column not in gdf.columns:
        return f"에러: '{column}' 컬럼이 없습니다. 가능한 컬럼: {list(gdf.columns)}"

    # 새 컬럼명 결정
    result_column = new_column if new_column else f"{column}_split"

    # 문자열 분리 및 인덱스 추출
    def safe_split(val, delim, idx):
        if pd.isna(val):
            return None
        parts = str(val).split(delim)
        try:
            return parts[idx].strip() if abs(idx) < len(parts) or idx == -1 else (parts[0] if idx == 0 else "")
        except IndexError:
            return parts[0] if parts else ""

    result = gdf.copy()
    result[result_column] = result[column].apply(lambda x: safe_split(x, delimiter, index))

    # 결과 저장
    out_name = output_name if output_name else (source if source in ns else "split_result")
    ns[out_name] = result

    # 샘플 출력
    sample = result[[column, result_column]].head(3).to_string(index=False)
    return f"split_column 완료 → ns['{out_name}']\n새 컬럼: {result_column}\n샘플:\n{sample}"


# ============================================================
# 8. DISTANCE OPERATIONS (거리)
# ============================================================

@gis_function(category="distance")
def distance_matrix(
    source1: str,
    source2: str,
    output_name: str = "distances"
) -> str:
    """
    두 레이어 간 모든 쌍의 거리 행렬을 계산합니다.

    [언제 사용]
    - 모든 지점 간 거리 계산
    - OD(Origin-Destination) 매트릭스 생성
    - N개 vs M개의 전체 거리 관계 분석

    [호출 예시]
    # 학교와 병원 간 전체 거리
    distance_matrix(source1="schools", source2="hospitals", output_name="school_hospital_dist")

    Args:
        source1: 첫 번째 레이어 (행)
        source2: 두 번째 레이어 (열)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 결과는 DataFrame (N x M 행렬) - GeoDataFrame 아님
    - 피처 수가 많으면 계산량이 급증 (N×M)
    - 단위는 미터
    """
    gdf1 = _get_gdf(source1)
    gdf2 = _get_gdf(source2)

    # 대용량 차단: O(N×M) 복잡도
    MAX_MATRIX_SIZE = 10000  # 100×100 = 10,000
    matrix_size = len(gdf1) * len(gdf2)
    if matrix_size > MAX_MATRIX_SIZE:
        return (
            f"⛔ distance_matrix 중단: 행렬이 너무 큽니다 ({len(gdf1)}×{len(gdf2)} = {matrix_size:,})\n"
            f"원인: O(N×M) 복잡도로 {matrix_size:,}번 거리 계산 필요 (타임아웃 예상)\n"
            f"💡 대안:\n"
            f"  - 최단 거리만 필요 → distance_to_nearest(target='{source1}', reference='{source2}')\n"
            f"  - 가장 가까운 피처 조인 → nearest_neighbor(source='{source1}', join_with='{source2}')"
        )

    if gdf1.crs != gdf2.crs:
        gdf2 = gdf2.to_crs(gdf1.crs)

    # 거리 행렬 계산
    distances = []
    for i, geom1 in enumerate(gdf1.geometry):
        row = []
        for j, geom2 in enumerate(gdf2.geometry):
            row.append(geom1.distance(geom2))
        distances.append(row)

    df = pd.DataFrame(distances)
    df.index = gdf1.index
    df.columns = gdf2.index

    # DataFrame을 GeoDataFrame으로 저장 (geometry 없음)
    ns[output_name] = df

    min_dist = df.values.min()
    max_dist = df.values.max()
    mean_dist = df.values.mean()

    return f"distance_matrix 완료 → ns['{output_name}'] ({len(gdf1)}x{len(gdf2)} 행렬, 최소: {min_dist:.2f}, 최대: {max_dist:.2f}, 평균: {mean_dist:.2f})"


@gis_function(category="distance")
def distance_to_nearest(
    target_source: str,
    reference_source: str,
    output_name: str = "with_distance"
) -> str:
    """
    각 피처에서 참조 레이어까지의 최단 거리를 계산합니다.

    [언제 사용]
    - "도로까지 거리", "하천으로부터 거리"
    - 참조 레이어 전체를 하나로 보고 최단 거리 계산
    - nearest_neighbor와 달리 조인 없이 거리만 계산

    [호출 예시]
    # 각 관정에서 가장 가까운 하천까지 거리
    distance_to_nearest(target_source="wells", reference_source="rivers", output_name="wells_river_dist")

    Args:
        target_source: 대상 레이어 (이 피처들에 거리 컬럼 추가)
        reference_source: 참조 레이어 (전체를 하나로 합쳐서 거리 계산)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 결과에 'nearest_distance' 컬럼 추가
    - nearest_neighbor와 차이: 이 함수는 조인 없이 거리만, nearest_neighbor는 조인도 함께
    - 단위는 미터
    """
    target = _get_gdf(target_source)
    reference = _get_gdf(reference_source)

    if target.crs != reference.crs:
        reference = reference.to_crs(target.crs)

    # 참조 레이어를 하나로 합침
    ref_union = reference.unary_union

    result = target.copy()
    result['nearest_distance'] = target.geometry.distance(ref_union)

    ns[output_name] = result
    return f"distance_to_nearest 완료 → ns['{output_name}'] (컬럼: nearest_distance, 평균: {result['nearest_distance'].mean():.2f})"


def _parse_location(source: str):
    """
    다양한 입력을 지오메트리로 변환합니다.

    지원 형식:
    - ns 이름: "seoul_station"
    - EPSG:5186 좌표: "953000,1952000"
    - 주소: "서울역" (자동 geocode)

    Returns:
        (geometry, name) 튜플
    """
    import re

    # 1. ns에 있는 경우
    if source in ns:
        gdf = ns[source].copy()
        geom = gdf.geometry.iloc[0]
        # 폴리곤이면 중심점
        if geom.geom_type in ['Polygon', 'MultiPolygon']:
            geom = geom.centroid
        name = gdf['name'].iloc[0] if 'name' in gdf.columns else source
        return geom, name

    # 2. 좌표 형식 (EPSG:5186): "953000,1952000" 또는 "953000, 1952000"
    coord_pattern = re.match(r'^(-?\d+\.?\d*)\s*,\s*(-?\d+\.?\d*)$', source.strip())
    if coord_pattern:
        x, y = float(coord_pattern.group(1)), float(coord_pattern.group(2))
        geom = Point(x, y)
        return geom, f"({x:.0f}, {y:.0f})"

    # 3. 주소/장소명으로 간주 → geocode (keyword → address fallback)
    try:
        result = _resolve_one(source)
        if result is not None:
            name, lon, lat, _addr = result
            from pyproj import Transformer
            transformer = Transformer.from_crs("EPSG:4326", "EPSG:5186", always_xy=True)
            x, y = transformer.transform(lon, lat)
            geom = Point(x, y)
            return geom, name
    except Exception:
        pass

    raise ValueError(f"'{source}'를 해석할 수 없습니다. ns 이름, 좌표(x,y), 또는 주소/장소명을 입력하세요.")


@gis_function(category="distance")
def calculate_distance(
    point1: str,
    point2: str
) -> str:
    """
    두 지점 간 직선 거리를 계산합니다.

    [언제 사용]
    - "서울역에서 부산역까지 거리"
    - "A 지점과 B 지점 사이 거리"
    - 두 좌표 간 거리

    [호출 예시]
    # 주소/장소명으로 (자동 geocode)
    calculate_distance(point1="서울역", point2="부산역")

    # ns 이름으로
    calculate_distance(point1="seoul_centroid", point2="busan_centroid")

    # EPSG:5186 좌표로 (미터 단위)
    calculate_distance(point1="953000,1952000", point2="1100000,1750000")

    Args:
        point1: 첫 번째 지점 (주소, ns 이름, 또는 "x,y" 좌표)
        point2: 두 번째 지점 (주소, ns 이름, 또는 "x,y" 좌표)

    [입력 형식]
    - 주소/장소명: "서울역", "강남역", "인천공항"
    - ns 이름: geocode나 centroid 등으로 생성한 데이터
    - 좌표: "953000,1952000" (EPSG:5186, 미터 단위)

    [주의]
    - 결과는 미터/km 단위
    - 폴리곤이면 중심점 사용
    """
    geom1, name1 = _parse_location(point1)
    geom2, name2 = _parse_location(point2)

    # 거리 계산 (미터, EPSG:5186 기준)
    distance_m = geom1.distance(geom2)
    distance_km = distance_m / 1000

    if distance_km >= 1:
        return f"📏 거리: {distance_km:.2f} km ({distance_m:,.0f} m)\n  - {name1} ↔ {name2}"
    else:
        return f"📏 거리: {distance_m:.1f} m\n  - {name1} ↔ {name2}"


# ============================================================
# 9. GEOCODING (지오코딩)
# ============================================================

def _geocode_headers():
    """지오코딩 API 인증 헤더"""
    import os
    key = os.getenv(GEOCODER_API_ENV_KEY)
    if not key:
        raise RuntimeError(f"{GEOCODER_API_ENV_KEY} 환경변수가 설정되지 않았습니다")
    return {"Authorization": f"KakaoAK {key}"}


def _geocode_request(url: str, params: dict, timeout: int = 7) -> list:
    """지오코딩 API 요청"""
    import requests
    r = requests.get(url, headers=_geocode_headers(), params=params, timeout=timeout)
    r.raise_for_status()
    return r.json().get("documents", [])


def _resolve_one(query: str):
    """단일 쿼리 지오코딩 — 도로명주소 포함 반환"""
    docs = _geocode_request(
        "https://dapi.kakao.com/v2/local/search/keyword.json",
        {"query": query, "size": 1}
    ) or _geocode_request(
        "https://dapi.kakao.com/v2/local/search/address.json",
        {"query": query, "size": 1}
    )
    if not docs:
        return None
    d = docs[0]
    x = float(d.get("x") or (d.get("address") or {}).get("x"))
    y = float(d.get("y") or (d.get("address") or {}).get("y"))
    name = d.get("place_name") or d.get("address_name") or query
    # 도로명주소 추출 (keyword 검색: road_address_name, address 검색: road_address.address_name)
    address = (
        d.get("road_address_name")
        or (d.get("road_address") or {}).get("address_name")
        or d.get("address_name")
        or ""
    )
    return name, x, y, address


@gis_function(category="geocoding")
def geocode(
    queries,
    output_name: str = "geocoded"
) -> str:
    """
    주소/장소명을 좌표로 변환하여 포인트 레이어를 생성합니다.

    [언제 사용]
    - "서울역 위치", "강남역 좌표"
    - 주소/장소명 → 좌표 변환
    - 특정 위치를 기준으로 분석할 때 (버퍼 등)

    [호출 예시]
    # 단일 장소
    geocode(queries="서울역", output_name="seoul_station")

    # 여러 장소
    geocode(queries=["서울역", "부산역", "대전역"], output_name="stations")

    Args:
        queries: 검색할 주소/장소명
            - 단일 문자열: "서울시청", "강남역"
            - 리스트: ["서울시청", "강남역", "부산역"]
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - ⚠️ 주소는 반드시 한국어로 입력해야 합니다 (사용자가 다른 언어로 요청해도 한국어 주소로 변환하여 호출)
    - 결과는 EPSG:5186 좌표계로 저장됨
    - 검색 실패한 항목은 결과에서 제외
    - 지오코딩 API 사용 (KAKAO_MAPS_API_KEY 환경변수 필요)
    """
    import traceback
    try:
        from shapely.geometry import Point

        # 단일 문자열이면 리스트로 변환
        if isinstance(queries, str):
            queries = [queries]

        rows = []
        failed = []

        for query in queries:
            result = _resolve_one(query)
            if not result:
                failed.append(query)
                continue
            name, x, y, address = result
            rows.append({
                "name": name,
                "address": address,
                "query": query,
                "lon": x,
                "lat": y,
                "geometry": Point(x, y)
            })

        if not rows:
            failed_text = failed[0] if len(failed) == 1 else ", ".join(map(str, failed))
            return (
                f"geocode 실패: 입력한 위치를 찾지 못했습니다: '{failed_text}'. "
                "정확한 기관명 또는 정확한 주소를 다시 입력해 주세요. "
                "인근 지명이나 추정 표현은 사용할 수 없습니다."
            )

        gdf = gpd.GeoDataFrame(rows, crs="EPSG:4326")
        # 표준 좌표계로 변환 후 저장
        gdf = gdf.to_crs(STANDARD_CRS)
        ns[output_name] = gdf

        # 결과 메시지 (EPSG:5186 좌표 + 주소 표시)
        if len(rows) == 1:
            r = rows[0]
            pt = gdf.geometry.iloc[0]
            addr_info = f", 주소='{r['address']}'" if r.get("address") else ""
            return f"geocode 완료 → ns['{output_name}'] ('{r['name']}'{addr_info}, x={pt.x:.0f}, y={pt.y:.0f})"
        else:
            msg = f"geocode 완료 → ns['{output_name}'] ({len(rows)}개 성공"
            if failed:
                msg += f", {len(failed)}개 실패"
            msg += ")"
            return msg

    except Exception as e:
        return f"geocode 에러:\n{traceback.format_exc()}"


@gis_function(category="geocoding")
def reverse_geocode(
    x: float,
    y: float,
    output_name: str = "address_info"
) -> str:
    """
    좌표를 주소로 변환합니다 (역지오코딩).

    [언제 사용]
    - "이 좌표의 주소", "위치 정보 확인"
    - 분석 결과 포인트의 주소 조회

    [호출 예시]
    # EPSG:5186 투영좌표 (자동 변환됨)
    reverse_geocode(x=318121, y=668978, output_name="location_info")

    # WGS84 경위도도 가능
    reverse_geocode(x=126.9784, y=37.5665, output_name="location_info")

    Args:
        x: x좌표 (경도 또는 EPSG:5186 easting)
        y: y좌표 (위도 또는 EPSG:5186 northing)
        output_name: 결과 저장 이름

    [주의]
    - 투영좌표(EPSG:5186)와 경위도(WGS84) 모두 자동 인식
    - 결과에 road_address(도로명), jibun_address(지번) 포함
    """
    import traceback
    from pyproj import Transformer

    try:
        # 문자열로 들어온 경우 float으로 변환
        if isinstance(x, str):
            x = float(x)
        if isinstance(y, str):
            y = float(y)

        # 좌표계 자동 감지: 한국 WGS84 범위 (lon: 124~132, lat: 33~43)
        is_wgs84 = (124 <= x <= 132) and (33 <= y <= 43)

        if is_wgs84:
            lon, lat = x, y
        else:
            # EPSG:5186 → WGS84 변환
            transformer = Transformer.from_crs("EPSG:5186", "EPSG:4326", always_xy=True)
            lon, lat = transformer.transform(x, y)

        docs = _geocode_request(
            "https://dapi.kakao.com/v2/local/geo/coord2address.json",
            {"x": lon, "y": lat}
        )

        if not docs:
            return f"reverse_geocode 실패: 좌표 ({lon}, {lat})에 대한 주소를 찾을 수 없습니다"

        d = docs[0]
        road = (d.get("road_address") or {}).get("address_name")
        jibun = (d.get("address") or {}).get("address_name")

        if not road and not jibun:
            return f"reverse_geocode 실패: 주소 정보가 없습니다"

        # GeoDataFrame 생성
        from shapely.geometry import Point
        gdf = gpd.GeoDataFrame(
            [{
                "road_address": road,
                "jibun_address": jibun,
                "lon": lon,
                "lat": lat
            }],
            geometry=[Point(lon, lat)],
            crs="EPSG:4326"
        )
        # 표준 좌표계로 변환 후 저장
        gdf = gdf.to_crs(STANDARD_CRS)
        ns[output_name] = gdf
        addr_display = road or jibun
        return f"reverse_geocode 완료 → ns['{output_name}'] ('{addr_display}')"

    except Exception as e:
        return f"reverse_geocode 에러:\n{traceback.format_exc()}"


# ============================================================
# 10. EXPLORE (탐색)
# ============================================================

@gis_function(category="explore")
def explore(
    source: str,
    columns,
    top_n: int = 100,
    sample_n: int = 30
) -> str:
    """
    컬럼의 값 분포(어떤 값이 몇 개인지)를 확인합니다.

    [언제 사용]
    - filter_by_attribute, reclassify 전에 실제 값 확인
    - "어떤 값들이 있는지", "분포가 어떤지"
    - 컬럼의 고유값 목록, 개수 파악
    - 여러 컬럼 간의 관계 확인 (sample_rows로 실제 조합 확인)

    [호출 예시]
    # 시군구의 SIDO_NM 컬럼 값 분포
    explore(source="geodata/sigungu_all.gpkg", columns="SIDO_NM")

    # 지질도에서 여러 컬럼 동시 탐색 (관계 확인)
    explore(source="geodata/geology.gpkg", columns=["ROCK_NM", "ERA_NM"])

    # 초과항목과 지점명의 관계 확인
    explore(source="daegu_exceeded", columns=["지점명r", "초과항목"])

    Args:
        source: 탐색할 레이어 (파일 경로 또는 ns 이름)
        columns: 탐색할 컬럼명 (문자열 하나 또는 리스트)
        top_n: 상위 N개 값만 반환 (기본값: 100)
        sample_n: 샘플 행 개수 (기본값: 5, 0이면 비활성화)

    [주의]
    - 필터링/재분류 전에 반드시 이 함수로 실제 값 확인!
    - 결과: 값별 개수, 고유값 수, null 수, 샘플 행(다양한 조합)
    - describe_data는 컬럼 목록, explore는 값 분포 + 샘플
    - sample_rows: 첫 번째 컬럼 기준 다양한 샘플 (컬럼 간 관계 파악용)
    """
    import json

    # DataFrame도 허용 (group_statistics 결과 등) - 값 분포 탐색에 geometry 불필요
    gdf = _get_gdf(source, allow_dataframe=True)
    available = [c for c in gdf.columns if c != 'geometry']

    # columns 입력 정규화: 다양한 형태를 리스트로 변환
    if isinstance(columns, str):
        # 콤마 구분 문자열 처리: "col1, col2" → ["col1", "col2"]
        if ',' in columns:
            columns = [c.strip() for c in columns.split(',') if c.strip()]
        else:
            columns = [columns]
    elif columns is None:
        columns = available[:5]  # None이면 처음 5개 컬럼 탐색

    # 유효한 컬럼만 필터링
    valid_columns = [c for c in columns if c in gdf.columns]

    results = {
        "layer": source,
        "total_rows": len(gdf),
        "columns": {}
    }

    for column in columns:
        if column not in gdf.columns:
            results["columns"][column] = {
                "error": f"컬럼 '{column}'을 찾을 수 없습니다",
                "available_columns": available[:20]
            }
            continue

        col_data = gdf[column]
        vc = col_data.value_counts().head(top_n)
        values = {str(k): int(v) for k, v in vc.items()}

        results["columns"][column] = {
            "dtype": str(col_data.dtype),
            "null_count": int(col_data.isna().sum()),
            "unique_count": int(col_data.nunique()),
            "top_values": values
        }

    # sample_rows: 다양한 샘플 행 추가 (컬럼 간 관계 파악용)
    if sample_n > 0 and valid_columns:
        try:
            # 첫 번째 컬럼 기준으로 다양한 샘플 추출 (diverse sampling)
            first_col = valid_columns[0]

            if len(gdf) <= sample_n:
                # 데이터가 작으면 전체 반환
                sample_df = gdf[valid_columns]
            else:
                # 첫 번째 컬럼의 고유값별로 1개씩 샘플링 (다양성 확보)
                unique_vals = gdf[first_col].dropna().unique()
                sample_indices = []

                for val in unique_vals[:sample_n]:
                    idx = gdf[gdf[first_col] == val].index[0]
                    sample_indices.append(idx)

                # 부족하면 나머지에서 추가
                if len(sample_indices) < sample_n:
                    remaining = gdf.index.difference(sample_indices)
                    additional = remaining[:sample_n - len(sample_indices)]
                    sample_indices.extend(additional)

                sample_df = gdf.loc[sample_indices[:sample_n], valid_columns]

            # dict 형태로 변환 (JSON 직렬화 가능하게)
            sample_rows = []
            for _, row in sample_df.iterrows():
                row_dict = {}
                for col in valid_columns:
                    val = row[col]
                    # NaN, None 처리
                    if pd.isna(val):
                        row_dict[col] = None
                    else:
                        row_dict[col] = str(val) if not isinstance(val, (int, float, bool)) else val
                sample_rows.append(row_dict)

            results["sample_rows"] = sample_rows
        except Exception as e:
            results["sample_rows_error"] = str(e)

    return json.dumps(results, ensure_ascii=False, indent=2)


# ============================================================
# Rating & Scoring Functions (가중치 평가용)
# ============================================================

@gis_function(category="attribute")
def calculate_rating(
    source: str,
    source_column: str,
    new_column: str,
    thresholds: list,
    scores: list,
    output_name: str = "rated"
) -> str:
    """
    숫자 컬럼을 임계값 기준으로 나누어 점수를 부여합니다.

    [언제 사용]
    - "경사도 등급화", "거리 점수화", "농도별 위험도"
    - 연속형 수치를 구간별 점수로 변환

    [호출 예시]
    # 경사도 등급 (높을수록 낮은 점수)
    calculate_rating(
        source="terrain",
        source_column="slope",
        new_column="R_Slope",
        thresholds=[15, 7, 3],      # 내림차순
        scores=[1, 2, 3, 5],        # 15이상=1, 7이상=2, 3이상=3, 나머지=5
        output_name="rated_terrain"
    )

    # HI_max 위해도 점수 (gis_agent_haiku 스타일)
    calculate_rating(
        source="wells",
        source_column="HI_max",
        new_column="R_Risk_max",
        thresholds=[7.776, 4.24, 2.596, 1.0],
        scores=[5, 4, 3, 2, 1],
        output_name="rated_wells"
    )

    Args:
        source: 입력 레이어 또는 DataFrame
        source_column: 점수를 매길 숫자 컬럼명
        new_column: 새로 생성될 점수 컬럼명
        thresholds: 임계값 리스트 (내림차순 권장, 예: [10, 5, 0])
        scores: 각 구간별 점수 (len = thresholds + 1)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - thresholds는 내림차순 권장 (큰 값부터)
    - scores 개수 = thresholds 개수 + 1 (마지막은 else 값)
    - 예: thresholds=[10,5], scores=[A,B,C] → 10이상=A, 5이상=B, 나머지=C
    """
    import traceback

    try:
        gdf = _get_gdf(source, allow_dataframe=True).copy()

        # 유효성 검사
        if source_column not in gdf.columns:
            available = [c for c in gdf.columns if c != 'geometry']
            return f"에러: '{source_column}' 컬럼 없음. 가능한 컬럼: {available}"

        if len(scores) != len(thresholds) + 1:
            return f"에러: scores 개수({len(scores)})는 thresholds({len(thresholds)})보다 1개 많아야 합니다."

        values = gdf[source_column].astype(float)

        # np.select로 조건별 점수 할당 (eval 미사용, 보안 안전)
        conditions = [values >= t for t in thresholds]
        gdf[new_column] = np.select(conditions, scores[:-1], default=scores[-1])

        ns[output_name] = gdf

        # 결과 미리보기
        preview_cols = [source_column, new_column]
        if 'geometry' in gdf.columns:
            preview_cols = [c for c in preview_cols if c in gdf.columns]
        preview = gdf[preview_cols].head(5).to_string(index=False)

        # 점수 분포 통계
        score_dist = gdf[new_column].value_counts().sort_index()
        dist_str = ", ".join([f"{int(k)}점:{v}개" for k, v in score_dist.items()])

        return (
            f"calculate_rating 완료 → ns['{output_name}'] (새 컬럼: '{new_column}')\n"
            f"임계값: {thresholds} → 점수: {scores}\n"
            f"점수 분포: {dist_str}\n"
            f"미리보기:\n{preview}"
        )

    except Exception as e:
        return f"calculate_rating 에러:\n{traceback.format_exc()}"


@gis_function(category="attribute")
def calculate_weighted_sum(
    source: str,
    factors: dict,
    new_column: str,
    output_name: str = "weighted"
) -> str:
    """
    여러 컬럼의 가중 합계를 계산합니다.

    [언제 사용]
    - "최종 점수 계산", "가중 평균", "종합 평가"
    - 여러 평가 항목을 가중치로 합산

    [호출 예시]
    # 7개 항목 가중합 (gis_agent_haiku 스타일)
    calculate_weighted_sum(
        source="rated_wells",
        factors={
            "R_Impact": 0.30,
            "R_Risk_max": 0.25,
            "R_Risk_Future": 0.15,
            "R_Source": 0.10,
            "R_Population": 0.10,
            "R_Infiltration": 0.05,
            "R_Usage": 0.05
        },
        new_column="Final_Score",
        output_name="scored_wells"
    )

    # 두 항목 평균
    calculate_weighted_sum(
        source="data",
        factors={"R_Drainage": 0.5, "R_Slope": 0.5},
        new_column="R_Infiltration",
        output_name="with_infiltration"
    )

    Args:
        source: 입력 레이어 또는 DataFrame
        factors: 컬럼명과 가중치 딕셔너리 (예: {"colA": 0.5, "colB": 0.5})
        new_column: 결과 컬럼명
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - 가중치 합계가 1.0이 되도록 설정 권장
    - 모든 factor 컬럼은 숫자형이어야 함
    """
    import traceback

    try:
        gdf = _get_gdf(source, allow_dataframe=True).copy()

        # factors가 문자열이면 JSON 파싱
        if isinstance(factors, str):
            import json as json_module
            try:
                factors = json_module.loads(factors)
            except:
                return f"에러: factors를 JSON으로 파싱할 수 없습니다: {factors}"

        # 컬럼 존재 확인
        missing = [c for c in factors.keys() if c not in gdf.columns]
        if missing:
            available = [c for c in gdf.columns if c != 'geometry']
            return f"에러: 컬럼 없음 {missing}. 가능한 컬럼: {available}"

        # 가중합 계산 (eval 미사용)
        gdf[new_column] = 0.0
        formula_parts = []

        for col, weight in factors.items():
            gdf[new_column] = gdf[new_column] + (gdf[col].astype(float) * float(weight))
            formula_parts.append(f"{col}×{weight}")

        ns[output_name] = gdf

        # 결과 미리보기
        preview_cols = list(factors.keys()) + [new_column]
        preview_cols = [c for c in preview_cols if c in gdf.columns][:6]
        preview = gdf[preview_cols].head(5).to_string(index=False)

        # 통계
        new_col_data = gdf[new_column]
        stats = f"최소={new_col_data.min():.2f}, 최대={new_col_data.max():.2f}, 평균={new_col_data.mean():.2f}"

        formula_str = " + ".join(formula_parts)
        weight_sum = sum(factors.values())

        return (
            f"calculate_weighted_sum 완료 → ns['{output_name}'] (새 컬럼: '{new_column}')\n"
            f"수식: {formula_str} (가중치 합계: {weight_sum})\n"
            f"통계: {stats}\n"
            f"미리보기:\n{preview}"
        )

    except Exception as e:
        return f"calculate_weighted_sum 에러:\n{traceback.format_exc()}"


@gis_function(category="attribute")
def select_top(
    source: str,
    sort_by: str,
    ascending: bool = False,
    limit: int = 10,
    output_name: str = "top_selected"
) -> str:
    """
    데이터를 정렬하고 상위 N개를 추출합니다.

    [언제 사용]
    - "상위 10개", "우선순위 높은 지점", "점수 높은 순"
    - 최종 점수 기준 상위 후보 선정

    [호출 예시]
    # Final_Score 높은 순 상위 10개
    select_top(
        source="scored_wells",
        sort_by="Final_Score",
        ascending=False,
        limit=10,
        output_name="top10_wells"
    )

    # 거리 가까운 순 상위 5개
    select_top(
        source="nearby_facilities",
        sort_by="distance",
        ascending=True,
        limit=5,
        output_name="closest_5"
    )

    Args:
        source: 입력 레이어 또는 DataFrame
        sort_by: 정렬 기준 컬럼
        ascending: True=오름차순, False=내림차순 (기본값: False)
        limit: 추출할 행 수 (기본값: 10)
        output_name: 결과 저장 이름 → ns['output_name']

    [주의]
    - ascending=False (기본): 큰 값이 위로 (점수 높은 순)
    - ascending=True: 작은 값이 위로 (거리 가까운 순)
    """
    import traceback

    try:
        gdf = _get_gdf(source, allow_dataframe=True).copy()

        if sort_by not in gdf.columns:
            available = [c for c in gdf.columns if c != 'geometry']
            return f"에러: '{sort_by}' 컬럼 없음. 가능한 컬럼: {available}"

        original_count = len(gdf)

        # 정렬
        gdf = gdf.sort_values(by=sort_by, ascending=ascending)

        # 상위 N개 추출
        if limit and limit > 0:
            gdf = gdf.head(limit)

        ns[output_name] = gdf

        # 결과 미리보기
        preview_cols = [c for c in gdf.columns if c != 'geometry'][:8]
        if sort_by not in preview_cols:
            preview_cols = [sort_by] + preview_cols[:7]
        preview = gdf[preview_cols].head(limit).to_string(index=False)

        order_str = "오름차순" if ascending else "내림차순"

        return (
            f"select_top 완료 → ns['{output_name}'] ({original_count}행 → {len(gdf)}행)\n"
            f"정렬: {sort_by} {order_str}, 상위 {limit}개\n"
            f"결과:\n{preview}"
        )

    except Exception as e:
        return f"select_top 에러:\n{traceback.format_exc()}"


# ============================================================
# Utility Functions (for MCP server)
# ============================================================

def list_functions() -> dict:
    """등록된 모든 GIS 함수 목록 반환 (카테고리별)"""
    result = {}
    for name, info in registry.items():
        category = info.get("category", "general")
        if category not in result:
            result[category] = {}
        result[category][name] = {
            "description": info["description"],
            "parameters": list(info["parameters"].keys())
        }
    return result


def get_function_schema(function_name: str) -> dict:
    """특정 함수의 상세 스키마 반환"""
    if function_name not in registry:
        return {"error": f"함수 '{function_name}'을 찾을 수 없습니다"}

    info = registry[function_name]
    return {
        "name": function_name,
        "description": info["description"],
        "category": info.get("category", "general"),
        "parameters": info["parameters"]
    }


def execute_function(function_name: str, params: dict = None) -> str:
    """함수 실행"""
    if function_name not in registry:
        return f"에러: 함수 '{function_name}'을 찾을 수 없습니다"

    func = registry[function_name]["function"]
    params = params or {}

    try:
        result = func(**params)
        return result
    except TypeError as e:
        error_msg = str(e)
        # 잘못된 파라미터 사용 시 올바른 사용법 안내
        if "unexpected keyword argument" in error_msg or "missing" in error_msg.lower():
            func_info = registry[function_name]
            valid_params = list(func_info["parameters"].keys())
            return (
                f"에러 [{function_name}]: {error_msg}\n"
                f"[해결 방법] list_gis_functions()로 올바른 파라미터 확인 후 직접 호출\n"
                f"유효한 파라미터: {valid_params}"
            )
        return f"실행 에러: TypeError: {error_msg}"
    except Exception as e:
        return f"실행 에러: {type(e).__name__}: {str(e)}"


def list_namespace() -> dict:
    """현재 namespace 상태 반환"""
    result = {}
    for name, data in ns.items():
        if isinstance(data, gpd.GeoDataFrame):
            result[name] = {
                "type": "GeoDataFrame",
                "rows": len(data),
                "crs": str(data.crs) if data.crs else "None",
                "columns": list(data.columns)[:10]
            }
        elif isinstance(data, pd.DataFrame):
            result[name] = {
                "type": "DataFrame",
                "shape": data.shape,
                "columns": list(data.columns)[:10]
            }
        else:
            result[name] = {"type": type(data).__name__}
    return result


def clear_namespace() -> str:
    """namespace 초기화"""
    ns.clear()
    return "namespace가 초기화되었습니다"


# ============================================================
# 초기화 시 등록된 함수 확인
# ============================================================

if __name__ == "__main__":
    print("=== 등록된 GIS 벡터 함수 ===\n")

    funcs = list_functions()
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
# 공간 분할/생성 도구
# ============================================================


def voronoi_polygons(
    source: str,
    clip_source: str = None,
    output_name: str = "voronoi"
) -> str:
    """
    포인트 레이어로부터 Voronoi(Thiessen) 폴리곤을 생성한다.

    각 포인트의 "영향 범위"를 폴리곤으로 분할.
    폴리곤 안의 모든 위치는 해당 포인트가 가장 가까움.

    Args:
        source: 포인트 레이어 (ns 이름 또는 파일 경로)
        clip_source: 클립 영역 (선택. 없으면 convex hull 버퍼)
        output_name: 결과 ns 이름
    """
    from scipy.spatial import Voronoi
    from shapely.geometry import Polygon, MultiPoint, box
    from shapely.ops import unary_union

    gdf = _get_gdf(source)
    if len(gdf) < 2:
        return "에러: Voronoi 생성에는 최소 2개 포인트가 필요합니다."

    # 포인트가 아닌 geometry 체크
    geom_types = gdf.geometry.geom_type.unique()
    if not all(t in ('Point', 'MultiPoint') for t in geom_types):
        return f"에러: Voronoi는 포인트 레이어만 지원합니다. 현재: {list(geom_types)}"

    # 중복 좌표 제거 (경고)
    coords_check = np.array([[g.x, g.y] for g in gdf.geometry])
    _, unique_idx = np.unique(coords_check, axis=0, return_index=True)
    if len(unique_idx) < len(gdf):
        n_dup = len(gdf) - len(unique_idx)
        gdf = gdf.iloc[sorted(unique_idx)].copy()
        if len(gdf) < 2:
            return f"에러: 중복 제거 후 포인트가 {len(gdf)}개뿐입니다."

    # 포인트 좌표 추출
    coords = np.array([[g.x, g.y] for g in gdf.geometry])

    # Voronoi 계산 (무한 영역 처리를 위해 경계 확장 포인트 추가)
    bounds = gdf.total_bounds  # [minx, miny, maxx, maxy]
    x_range = bounds[2] - bounds[0]
    y_range = bounds[3] - bounds[1]
    buf = max(x_range, y_range) * 2

    far_points = np.array([
        [bounds[0] - buf, bounds[1] - buf],
        [bounds[2] + buf, bounds[1] - buf],
        [bounds[2] + buf, bounds[3] + buf],
        [bounds[0] - buf, bounds[3] + buf],
    ])
    all_coords = np.vstack([coords, far_points])
    vor = Voronoi(all_coords)

    # Voronoi 영역 → 폴리곤
    polygons = []
    for i in range(len(coords)):
        region_idx = vor.point_region[i]
        region = vor.regions[region_idx]
        if -1 in region or len(region) == 0:
            polygons.append(None)
            continue
        verts = vor.vertices[region]
        try:
            polygons.append(Polygon(verts))
        except Exception:
            polygons.append(None)

    # 클립 영역 결정
    if clip_source:
        clip_gdf = _get_gdf(clip_source)
        clip_geom = unary_union(clip_gdf.geometry)
    else:
        clip_geom = MultiPoint(coords).convex_hull.buffer(x_range * 0.1)

    # 클립 + 결과 GeoDataFrame 생성
    clipped = []
    valid_indices = []
    for i, poly in enumerate(polygons):
        if poly is not None and poly.is_valid:
            clipped_poly = poly.intersection(clip_geom)
            if not clipped_poly.is_empty:
                clipped.append(clipped_poly)
                valid_indices.append(i)

    if not clipped:
        return "에러: Voronoi 폴리곤 생성 실패."

    result_gdf = gdf.iloc[valid_indices].copy()
    result_gdf = result_gdf.drop(columns=['geometry'])
    result_gdf = gpd.GeoDataFrame(result_gdf, geometry=clipped, crs=gdf.crs)

    ns[output_name] = result_gdf
    cols = [c for c in result_gdf.columns if c != 'geometry']
    return (
        f"voronoi_polygons 완료 → ns['{output_name}'] ({len(result_gdf)}개 폴리곤)\n"
        f"컬럼: {cols[:10]}\n\n"
        f"📌 [새로 생성된 데이터]\n"
        f"📊 '{output_name}' (벡터): {len(result_gdf)}행, 컬럼={cols[:5]}"
    )


def create_grid(
    source: str,
    cell_size: float,
    shape: str = "square",
    output_name: str = "grid"
) -> str:
    """
    영역을 규칙 격자(사각형/육각형)로 분할한다.

    Args:
        source: 영역 폴리곤 (ns 이름 또는 파일 경로)
        cell_size: 셀 크기 (미터)
        shape: 'square' 또는 'hex'
        output_name: 결과 ns 이름
    """
    from shapely.geometry import box as shapely_box, Polygon
    from shapely.ops import unary_union

    if cell_size is None or cell_size <= 0:
        return "에러: cell_size는 0보다 큰 양수여야 합니다."
    if shape not in ("square", "hex"):
        return f"에러: shape은 'square' 또는 'hex'만 가능합니다. (입력: '{shape}')"

    gdf = _get_gdf(source)
    boundary = unary_union(gdf.geometry)
    bounds = boundary.bounds  # minx, miny, maxx, maxy
    minx, miny, maxx, maxy = bounds

    cells = []

    if shape == "hex":
        # 육각형 격자
        w = cell_size
        h = cell_size * np.sqrt(3) / 2
        row = 0
        y = miny
        while y < maxy + h:
            x_offset = (w / 2) if row % 2 == 1 else 0
            x = minx + x_offset
            while x < maxx + w:
                # 정육각형 꼭짓점
                cx, cy = x, y
                hex_pts = []
                for angle_deg in range(0, 360, 60):
                    angle_rad = np.radians(angle_deg + 30)
                    hx = cx + (w / 2) * np.cos(angle_rad)
                    hy = cy + (w / 2) * np.sin(angle_rad)
                    hex_pts.append((hx, hy))
                hex_poly = Polygon(hex_pts)
                if hex_poly.intersects(boundary):
                    clipped = hex_poly.intersection(boundary)
                    if not clipped.is_empty:
                        cells.append(clipped)
                x += w
            y += h
            row += 1
    else:
        # 사각형 격자
        x = minx
        while x < maxx:
            y = miny
            while y < maxy:
                cell = shapely_box(x, y, x + cell_size, y + cell_size)
                if cell.intersects(boundary):
                    clipped = cell.intersection(boundary)
                    if not clipped.is_empty:
                        cells.append(clipped)
                y += cell_size
            x += cell_size

    if not cells:
        return f"에러: cell_size={cell_size}로 격자를 생성할 수 없습니다."

    result_gdf = gpd.GeoDataFrame(
        {'cell_id': range(len(cells))},
        geometry=cells,
        crs=gdf.crs,
    )

    ns[output_name] = result_gdf
    return (
        f"create_grid 완료 → ns['{output_name}'] ({len(result_gdf)}개 {shape} 셀, {cell_size}m)\n"
        f"영역: {minx:.0f},{miny:.0f} ~ {maxx:.0f},{maxy:.0f}\n\n"
        f"📌 [새로 생성된 데이터]\n"
        f"📊 '{output_name}' (벡터): {len(result_gdf)}행, 컬럼=[cell_id]"
    )
