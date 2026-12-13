import os
from pathlib import Path
import pytest
from starlette.testclient import TestClient

from catscan.indico.integration import initialize_integration_config, reset_integration_cache
from catscan.main import create_app
from catscan.settings import get_settings

EXAMPLE_DIR = Path(__file__).resolve().parent.parent.parent / "example"


def load_example(name: str) -> bytes:
    """Read raw bytes of an example manuscript file."""
    path = EXAMPLE_DIR / name
    if not path.is_file():
        raise FileNotFoundError(f"Example file not found: {path}")
    return path.read_bytes()


@pytest.fixture
def example_dir() -> Path:
    return EXAMPLE_DIR


@pytest.fixture
def example_file():
    return load_example


@pytest.fixture
def client() -> TestClient:
    app = create_app()
    return TestClient(app)


@pytest.fixture(autouse=True)
def isolated_reports_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    Ensure every test operates on an isolated temporary reports directory and
    integration config file, preventing disk pollution and inter-test crosstalk.
    """
    reports_path = tmp_path / "reports"
    reports_path.mkdir(parents=True, exist_ok=True)
    integration_path = tmp_path / "indico-integration.json"
    monkeypatch.setenv("REPORTS_DIR", str(reports_path))
    monkeypatch.setenv("CATSCAN_INTEGRATION_FILE", str(integration_path))
    get_settings.cache_clear()
    reset_integration_cache()
    initialize_integration_config(
        indico_base_url="http://indico.example.com",
        indico_api_token="test-indico-api-token",
        internal_api_token="test-internal-token",
        path=integration_path,
    )
    yield reports_path
    reset_integration_cache()
    get_settings.cache_clear()
