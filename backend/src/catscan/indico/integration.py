import json
import os
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

from ..errors import CatScanError
from ..settings import get_settings

MIN_INTERNAL_TOKEN_LENGTH = 16


@dataclass(frozen=True)
class IndicoIntegrationConfig:
    indico_base_url: str
    indico_api_token: str
    internal_api_token: str


_cache_lock = threading.Lock()
_cached_path: Optional[Path] = None
_cached_stat: Optional[tuple[int, int]] = None
_cached_config: Optional[IndicoIntegrationConfig] = None


def reset_integration_cache() -> None:
    """Clear the in-process integration configuration cache."""
    global _cached_path, _cached_stat, _cached_config
    with _cache_lock:
        _cached_path = None
        _cached_stat = None
        _cached_config = None


def _resolve_integration_file(path: Optional[Path] = None) -> Path:
    return path if path is not None else get_settings().indico_integration_file


def _validate_integration_values(
    indico_base_url: str,
    indico_api_token: str,
    internal_api_token: str,
) -> IndicoIntegrationConfig:
    normalized_url = (indico_base_url or "").strip().rstrip("/")
    parsed = urlparse(normalized_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise CatScanError("indico_base_url must be a valid http(s) URL.", status_code=400)

    clean_api_token = (indico_api_token or "").strip()
    if not clean_api_token:
        raise CatScanError("indico_api_token must not be empty.", status_code=400)

    clean_internal_token = (internal_api_token or "").strip()
    if len(clean_internal_token) < MIN_INTERNAL_TOKEN_LENGTH:
        raise CatScanError(
            f"internal_api_token must be at least {MIN_INTERNAL_TOKEN_LENGTH} characters.",
            status_code=400,
        )

    return IndicoIntegrationConfig(
        indico_base_url=normalized_url,
        indico_api_token=clean_api_token,
        internal_api_token=clean_internal_token,
    )


def _parse_integration_payload(raw_text: str) -> IndicoIntegrationConfig:
    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise CatScanError("Indico integration configuration file is invalid JSON.", status_code=503) from exc

    if not isinstance(payload, dict):
        raise CatScanError("Indico integration configuration file must be a JSON object.", status_code=503)

    try:
        return _validate_integration_values(
            indico_base_url=str(payload.get("indico_base_url", "")),
            indico_api_token=str(payload.get("indico_api_token", "")),
            internal_api_token=str(payload.get("internal_api_token", "")),
        )
    except CatScanError as exc:
        raise CatScanError(f"Indico integration configuration is invalid: {exc}", status_code=503) from exc


def get_integration_config(path: Optional[Path] = None) -> Optional[IndicoIntegrationConfig]:
    """
    Load the persisted Indico integration configuration, refreshing automatically
    whenever the backing file's mtime or size changes.
    """
    global _cached_path, _cached_stat, _cached_config

    target = _resolve_integration_file(path)
    try:
        st = target.stat()
    except FileNotFoundError:
        with _cache_lock:
            if _cached_path == target:
                _cached_path = None
                _cached_stat = None
                _cached_config = None
        return None

    stat_key = (st.st_mtime_ns, st.st_size)
    with _cache_lock:
        if _cached_path == target and _cached_stat == stat_key and _cached_config is not None:
            return _cached_config

        config = _parse_integration_payload(target.read_text(encoding="utf-8"))
        _cached_path = target
        _cached_stat = stat_key
        _cached_config = config
        return config


def require_integration_config(path: Optional[Path] = None) -> IndicoIntegrationConfig:
    """Return the initialized Indico integration config or fail closed with HTTP 503."""
    config = get_integration_config(path=path)
    if config is None:
        raise CatScanError(
            "Indico integration is not initialized. Run setup from the CatScan Indico plugin settings.",
            status_code=503,
        )
    return config


def initialize_integration_config(
    indico_base_url: str,
    indico_api_token: str,
    internal_api_token: str,
    path: Optional[Path] = None,
) -> IndicoIntegrationConfig:
    """
    Persist initial Indico integration credentials using Trust On First Use (TOFU).
    Refuses to overwrite an existing integration file (HTTP 409).
    """
    global _cached_path, _cached_stat, _cached_config

    config = _validate_integration_values(
        indico_base_url=indico_base_url,
        indico_api_token=indico_api_token,
        internal_api_token=internal_api_token,
    )
    target = _resolve_integration_file(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    payload = {
        "indico_base_url": config.indico_base_url,
        "indico_api_token": config.indico_api_token,
        "internal_api_token": config.internal_api_token,
    }
    serialized = json.dumps(payload, indent=2) + "\n"

    fd, tmp_name = tempfile.mkstemp(prefix=".indico-integration-", suffix=".tmp", dir=str(target.parent))
    tmp_path = Path(tmp_name)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(serialized)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.link(tmp_path, target)
        except FileExistsError as exc:
            raise CatScanError(
                "Indico integration is already initialized.",
                status_code=409,
            ) from exc
    finally:
        tmp_path.unlink(missing_ok=True)

    st = target.stat()
    with _cache_lock:
        _cached_path = target
        _cached_stat = (st.st_mtime_ns, st.st_size)
        _cached_config = config

    return config
