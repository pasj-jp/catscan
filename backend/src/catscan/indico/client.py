import logging
from typing import Any, Dict, List, Optional
import httpx

from ..errors import CatScanError, IndicoAPIError
from ..settings import get_settings
from .integration import require_integration_config

logger = logging.getLogger("catscan.indico.client")


class IndicoClient:
    """HTTP client for interacting with Indico paper editing and timeline APIs."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_token: Optional[str] = None,
        timeout: Optional[float] = None,
    ):
        settings = get_settings()
        if base_url is None or api_token is None:
            integration = require_integration_config()
            resolved_base_url = (base_url or integration.indico_base_url).rstrip("/")
            resolved_api_token = api_token if api_token is not None else integration.indico_api_token
        else:
            resolved_base_url = base_url.rstrip("/")
            resolved_api_token = api_token

        if not resolved_base_url or not resolved_api_token:
            raise CatScanError("Indico client requires a configured base URL and API token.", status_code=503)

        self.base_url = resolved_base_url
        self.api_token = resolved_api_token
        self.timeout = timeout if timeout is not None else settings.indico_timeout
        self._client = httpx.Client(
            base_url=self.base_url,
            headers={
                "Authorization": f"Bearer {self.api_token}",
                "Accept": "application/json",
            },
            timeout=self.timeout,
            follow_redirects=True,
        )

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        try:
            resp = self._client.request(method, path, **kwargs)
        except httpx.HTTPError as e:
            raise IndicoAPIError(f"HTTP request failed for {method} {path}: {e}") from e
        if not resp.is_success:
            raise IndicoAPIError(
                f"Indico API error for {method} {path}: HTTP {resp.status_code}",
                status_code=resp.status_code,
            )
        return resp

    def close(self):
        self._client.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def get_papers(self, event_id: int) -> List[Dict[str, Any]]:
        return self._request("GET", f"/event/{event_id}/editing/api/paper/list").json()

    def get_contribution_paper(self, event_id: int, contribution_id: int) -> Dict[str, Any]:
        return self._request("GET", f"/event/{event_id}/api/contributions/{contribution_id}/editing/paper").json()

    def download_file(self, download_url: str) -> bytes:
        return self._request("GET", download_url).content

    def create_comment(
        self,
        event_id: int,
        contribution_id: int,
        revision_id: int,
        text: str,
        internal: bool = False,
    ) -> bool:
        self._request(
            "POST",
            f"/event/{event_id}/api/contributions/{contribution_id}/editing/paper/{revision_id}/comments/",
            json={"text": text, "internal": internal},
        )
        return True
