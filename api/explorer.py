"""Serve the local browser interface alongside its recommendation API."""
from pathlib import Path

from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles


ROOT = Path(__file__).resolve().parents[1]
EXPLORER = ROOT / "web/api-explorer"


def mount_explorer(service):
    @service.get("/", include_in_schema=False)
    def explorer_home():
        return FileResponse(EXPLORER / "index.html", media_type="text/html")

    @service.get("/assets/store.css", include_in_schema=False)
    def shared_styles():
        return FileResponse(ROOT / "docs/recommendation-demo/demo.css", media_type="text/css")

    service.mount("/assets", StaticFiles(directory=EXPLORER), name="explorer-assets")
