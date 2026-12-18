from importlib.metadata import PackageNotFoundError, version as pkg_version
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api.scan import router as scan_router
from .api.reports import router as reports_router
from .api.indico import router as indico_router, setup_router as indico_setup_router
from .errors import CatScanError, TemplateMismatchError
from .settings import get_settings


def _resolve_app_version() -> str:
    """Resolve backend version from release VERSION file or installed package metadata."""
    candidates = [Path.cwd() / "VERSION"]
    parents = Path(__file__).resolve().parents
    if len(parents) > 3:
        candidates.append(parents[3] / "VERSION")

    for version_file in candidates:
        if version_file.is_file():
            raw = version_file.read_text(encoding="utf-8").strip()
            if raw:
                return raw.lstrip("v")

    try:
        return pkg_version("catscan")
    except PackageNotFoundError:
        return "0.1.0"


def create_app() -> FastAPI:
    settings = get_settings()
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    app_version = _resolve_app_version()

    application = FastAPI(
        title="CatScan Backend API",
        description="Automated paper formatting validation service for PASJ & JACoW conferences.",
        version=app_version,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @application.exception_handler(CatScanError)
    def catscan_error_handler(request: Request, exc: CatScanError):
        content = {"error": str(exc)}
        if isinstance(exc, TemplateMismatchError):
            content.update(code="template_mismatch", selected_template=exc.selected, detected_template=exc.detected)
        return JSONResponse(
            status_code=exc.status_code,
            content=content,
        )

    application.include_router(scan_router)
    application.include_router(reports_router)
    application.include_router(indico_setup_router)
    application.include_router(indico_router)

    @application.get("/api/health")
    def health_check():
        return {"status": "ok", "service": "catscan-backend", "version": app_version}

    return application


app = create_app()
