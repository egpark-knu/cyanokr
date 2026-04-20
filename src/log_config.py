"""
Unified logging configuration for all MCP servers.

Usage:
    from tools.common.log_config import setup_mcp_logger
    logger = setup_mcp_logger("geostat", log_path)

    from tools.common.log_config import format_tool_args
    logger.info("Tool called: %s | %s", name, format_tool_args(arguments))

Or standalone (MCP servers resolve path themselves):
    import sys, os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))
    from tools.common.log_config import setup_mcp_logger
"""
import logging
import sys

# Unified log format: timestamp + server name + level + message
LOG_FORMAT = "%(asctime)s [%(name)s] %(levelname)s: %(message)s"
LOG_DATEFMT = "%Y-%m-%d %H:%M:%S"

# Third-party loggers to suppress (WARNING level only)
NOISY_LOGGERS = (
    "matplotlib",
    "matplotlib.font_manager",
    "PIL",
    "fiona",
    "rasterio",
    "flopy",
    "flopy.mf6",
    "flopy.utils",
    "tensorflow",
    "keras",
    "absl",
    "h5py",
    "numba",
    "pykrige",
    "scipy",
    "pandas",
    "geopandas",
    "shapely",
    "pyproj",
    "urllib3",
    "httpx",
    "httpcore",
)

# Maximum length of an individual argument value in log output (longer values are truncated).
_ARG_VALUE_MAX_LEN = 200

# Sensitive keywords -- values matching these substrings are masked instead of logged.
_SENSITIVE_KEYS = frozenset({"api_key", "password", "secret", "token", "credential", "auth"})


def format_tool_args(arguments: dict | None) -> str:
    """Format a tool call's kwargs as a ``key=value`` log-friendly string.

    - Values whose key contains a sensitive keyword are replaced with a mask.
    - Values longer than ``_ARG_VALUE_MAX_LEN`` characters are truncated.
    """
    if not arguments or not isinstance(arguments, dict):
        return "(no args)"
    parts = []
    for k, v in arguments.items():
        if any(sk in k.lower() for sk in _SENSITIVE_KEYS):
            parts.append(f"{k}=***REDACTED***")
            continue
        s = str(v)
        if len(s) > _ARG_VALUE_MAX_LEN:
            s = s[:_ARG_VALUE_MAX_LEN] + "..."
        parts.append(f"{k}={s}")
    return " | ".join(parts)


def setup_mcp_logger(
    server_name: str,
    log_path: str,
    *,
    file_level: int = logging.INFO,
    stderr_level: int = logging.WARNING,
) -> logging.Logger:
    """Configure unified logging for an MCP server.

    - File handler: logs everything at file_level (default INFO)
    - Stderr handler: logs at stderr_level (default WARNING) for terminal
    - Noisy third-party loggers suppressed to WARNING
    - Configures root logger with handlers via basicConfig(force=True)
    - Returns the named logger (messages propagate to root logger's handlers)

    Args:
        server_name: e.g. "geostat", "geochem", "modflow"
        log_path: absolute path to the log file
        file_level: minimum log level for file output
        stderr_level: minimum log level for terminal output
    """
    fmt = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATEFMT)

    file_handler = logging.FileHandler(str(log_path), encoding="utf-8")
    file_handler.setLevel(file_level)
    file_handler.setFormatter(fmt)

    stream_handler = logging.StreamHandler(sys.stderr)
    stream_handler.setLevel(stderr_level)
    stream_handler.setFormatter(fmt)

    # Each MCP server runs as its own process, so basicConfig is always the
    # first call. force=True also allows handler replacement on re-invocation
    # inside the same process (used by tests).
    logging.basicConfig(
        level=file_level,
        handlers=[file_handler, stream_handler],
        force=True,
    )

    # Suppress noisy third-party loggers
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    return logging.getLogger(server_name)
