"""Serve just the published Angular build beside the local API."""
from pathlib import Path

import uvicorn
from fastapi.staticfiles import StaticFiles

from .app import app

if __name__ == "__main__":
    site = Path(__file__).resolve().parents[2] / "profile/dist/profile/browser"
    if not (site / "rag-agents/index.html").is_file():
        raise SystemExit("Build the Angular app first with npm run build:local in profile/.")
    app.mount("/", StaticFiles(directory=site, html=True))
    uvicorn.run(app, host="127.0.0.1", port=8010, access_log=False)
