from pathlib import Path
from unittest.mock import MagicMock, patch

from .conftest import load_example
from catscan.errors import CatScanError
from catscan.indico.client import IndicoClient, IndicoAPIError
from catscan.indico.integration import (
    get_integration_config,
    initialize_integration_config,
    reset_integration_cache,
)
from catscan.indico.service import IndicoScanService
from catscan.services import reports
from catscan.settings import get_settings


def test_indico_config_defaults():
    settings = get_settings()
    assert settings.catscan_base_url.startswith("http")
    assert settings.indico_integration_file.name == "indico-integration.json"
    integration = get_integration_config()
    assert integration is not None
    assert integration.indico_base_url == "http://indico.example.com"
    assert integration.indico_api_token == "test-indico-api-token"


def test_indico_client_headers():
    client = IndicoClient(base_url="http://indico.example.com/", api_token="test-token")
    assert client.base_url == "http://indico.example.com"
    assert client._client.headers["Authorization"] == "Bearer test-token"
    assert client._client.headers["Accept"] == "application/json"


def test_indico_service_mock_word():
    mock_client = MagicMock(spec=IndicoClient)
    mock_client.get_contribution_paper.return_value = {
        "id": 2,
        "contribution": {"id": 3, "code": "MOP001"},
        "revisions": [
            {
                "id": 1,
                "files": [
                    {
                        "id": 1,
                        "filename": "MOP001.docx",
                        "download_url": "/event/1/contributions/3/editing/paper/1/1/MOP001.docx",
                    }
                ],
            }
        ],
    }

    # Use actual sample docx bytes
    mock_client.download_file.return_value = load_example("JACoW_MSWord_Style_Guide.docx")

    mock_client.create_comment.return_value = True

    service = IndicoScanService(client=mock_client)
    res = service.scan_contribution_paper(event_id=1, contribution_id=3, post_comment=True)

    assert res["contribution_id"] == 3
    assert res["revision_id"] == 1
    assert res["filename"] == "MOP001.docx"
    assert res["doc_type"] == "word"
    assert res["comment_posted"] is True
    assert "report_id" in res
    assert "scores" in res["result"]
    assert "### 🐱 CatScan Automated Format Validation" in res["comment_text"]

    # Verify report is retrievable
    report = reports.load(res["report_id"])
    assert report is not None
    assert report["filename"] == "MOP001.docx"


def test_indico_service_mock_latex():
    mock_client = MagicMock(spec=IndicoClient)
    mock_client.get_contribution_paper.return_value = {
        "id": 3,
        "contribution": {"id": 4, "code": "MOP002"},
        "revisions": [
            {
                "id": 2,
                "files": [
                    {
                        "id": 2,
                        "filename": "MOP002.tex",
                        "download_url": "/event/1/contributions/4/editing/paper/2/2/MOP002.tex",
                    }
                ],
            }
        ],
    }

    mock_client.download_file.return_value = load_example("paper.tex")

    mock_client.create_comment.return_value = True

    service = IndicoScanService(client=mock_client)
    res = service.scan_contribution_paper(event_id=1, contribution_id=4, post_comment=True)

    assert res["contribution_id"] == 4
    assert res["revision_id"] == 2
    assert res["filename"] == "MOP002.tex"
    assert res["doc_type"] == "latex"
    assert res["comment_posted"] is True
    assert res["result"]["report_type"] == "latex"
    assert len(res["result"]["issues"]) > 0
    assert "### 🐱 CatScan Automated Format Validation" in res["comment_text"]

    # Verify report is retrievable
    report = reports.load(res["report_id"])
    assert report is not None
    assert report["report_type"] == "latex"


def test_api_indico_config_endpoint(client):
    unauth = client.get("/api/indico/config")
    assert unauth.status_code == 401

    forbidden = client.get("/api/indico/config", headers={"Authorization": "Bearer wrong-token"})
    assert forbidden.status_code == 403

    res = client.get("/api/indico/config", headers={"Authorization": "Bearer test-internal-token"})
    assert res.status_code == 200
    data = res.json()
    assert "indico_base_url" in data
    assert "token_configured" in data
    assert data["auth_required"] is True


def test_api_indico_fails_closed_without_integration_file(client):
    integration_file = get_settings().indico_integration_file
    integration_file.unlink()
    reset_integration_cache()

    status_res = client.get("/api/indico/setup/status")
    assert status_res.status_code == 200
    assert status_res.json() == {"initialized": False}

    res = client.get("/api/indico/config", headers={"Authorization": "Bearer test-internal-token"})
    assert res.status_code == 503


def test_api_indico_setup_tofu_and_hot_reload(client, tmp_path):
    integration_file = get_settings().indico_integration_file
    integration_file.unlink()
    reset_integration_cache()

    # Before setup: status is uninitialized and operational routes fail closed
    assert client.get("/api/indico/setup/status").json() == {"initialized": False}
    assert client.get("/api/indico/config", headers={"Authorization": "Bearer new-secret-token-1234"}).status_code == 503

    # Invalid payload should be rejected without creating integration file
    bad_res = client.post(
        "/api/indico/setup",
        json={
            "indico_base_url": "not-a-url",
            "indico_api_token": "indp_abc",
            "internal_api_token": "short",
        },
    )
    assert bad_res.status_code == 400
    assert not integration_file.exists()

    # Initial setup succeeds and persists with 0600 permissions
    setup_res = client.post(
        "/api/indico/setup",
        json={
            "indico_base_url": "https://indico.pasj.jp/",
            "indico_api_token": "indp_live_token_123456",
            "internal_api_token": "new-secret-token-123456",
        },
    )
    assert setup_res.status_code == 200
    assert setup_res.json() == {
        "status": "initialized",
        "indico_base_url": "https://indico.pasj.jp",
    }
    assert (integration_file.stat().st_mode & 0o777) == 0o600
    assert client.get("/api/indico/setup/status").json() == {"initialized": True}

    # Immediate hot reload on the same TestClient without recreating app
    cfg_res = client.get("/api/indico/config", headers={"Authorization": "Bearer new-secret-token-123456"})
    assert cfg_res.status_code == 200
    assert cfg_res.json()["indico_base_url"] == "https://indico.pasj.jp"
    assert cfg_res.json()["token_configured"] is True

    # Old token is rejected
    assert client.get("/api/indico/config", headers={"Authorization": "Bearer test-internal-token"}).status_code == 403

    # Subsequent setup attempt is locked out with 409 Conflict (TOFU)
    conflict_res = client.post(
        "/api/indico/setup",
        json={
            "indico_base_url": "https://evil.example.com",
            "indico_api_token": "indp_hijack",
            "internal_api_token": "hijack-token-12345678",
        },
    )
    assert conflict_res.status_code == 409

    # Simulate another worker writing the file externally: mtime change triggers reload
    other_file = Path(tmp_path) / "other-worker-integration.json"
    initialize_integration_config(
        indico_base_url="https://indico2.pasj.jp",
        indico_api_token="indp_worker2",
        internal_api_token="worker2-secret-token-1234",
        path=other_file,
    )
    integration_file.write_text(other_file.read_text(encoding="utf-8"), encoding="utf-8")
    cfg_res2 = client.get("/api/indico/config", headers={"Authorization": "Bearer worker2-secret-token-1234"})
    assert cfg_res2.status_code == 200
    assert cfg_res2.json()["indico_base_url"] == "https://indico2.pasj.jp"


def test_indico_client_fails_closed_when_uninitialized():
    integration_file = get_settings().indico_integration_file
    integration_file.unlink()
    reset_integration_cache()

    try:
        IndicoClient()
        assert False, "Expected CatScanError when integration is uninitialized"
    except CatScanError as exc:
        assert exc.status_code == 503


def test_api_indico_scan_endpoint_mock(client):
    docx_bytes = load_example("JACoW_MSWord_Style_Guide.docx")

    with patch.object(IndicoClient, "get_contribution_paper") as mock_get, \
         patch.object(IndicoClient, "download_file") as mock_dl, \
         patch.object(IndicoClient, "create_comment") as mock_comment:

        mock_get.return_value = {
            "id": 2,
            "contribution": {"id": 3, "code": "MOP001"},
            "revisions": [
                {
                    "id": 1,
                    "files": [
                        {"id": 1, "filename": "MOP001.docx", "download_url": "/test/url"}
                    ]
                }
            ]
        }
        mock_dl.return_value = docx_bytes
        mock_comment.return_value = True

        res = client.post(
            "/api/indico/events/1/contributions/3/scan",
            headers={"Authorization": "Bearer test-internal-token"},
        )
        assert res.status_code == 200
        data = res.json()
        assert data["doc_type"] == "word"
        assert data["comment_posted"] is True
        assert "report_id" in data
