"""FastAPI application factory."""

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from lestash_server import __version__
from lestash_server.deps import get_db
from lestash_server.models import HealthResponse
from lestash_server.routes import (
    audible_auth,
    collections,
    embeddings,
    enrich,
    google_auth,
    imports,
    intentions,
    items,
    library,
    media,
    people,
    profiles,
    sources,
    stats,
    themes,
    timeline,
    voice,
)


def create_app(static_dir: str | None = None) -> FastAPI:
    """Create and configure the FastAPI application.

    Args:
        static_dir: Directory to serve frontend files from. Falls back to
            LESTASH_STATIC_DIR env var if not provided.
    """
    import os

    if static_dir is None:
        static_dir = os.environ.get("LESTASH_STATIC_DIR") or None

    app = FastAPI(
        title="LeStash API",
        version=__version__,
        docs_url="/api/docs",
        redoc_url=None,
    )

    # CORS for Tauri app, browser access, and Chrome extension
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "tauri://localhost",
            "https://tauri.localhost",
            "http://tauri.localhost",  # Tauri Android WebView
            "http://localhost:1420",  # Tauri dev
            "http://localhost:5173",  # Vite dev
        ],
        allow_origin_regex=r"(https?://.*\.ts\.net(:\d+)?|chrome-extension://.+)",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Register route modules
    app.include_router(items.router)
    app.include_router(sources.router)
    app.include_router(profiles.router)
    app.include_router(stats.router)
    app.include_router(timeline.router)
    app.include_router(people.router)
    app.include_router(library.router)
    app.include_router(imports.router)
    app.include_router(voice.router)
    app.include_router(collections.router)
    app.include_router(themes.router)
    app.include_router(intentions.router)
    app.include_router(embeddings.router)
    app.include_router(media.router)
    app.include_router(enrich.router)
    app.include_router(audible_auth.router)
    app.include_router(google_auth.router)

    # Optional LinkedIn routes (only if lestash-linkedin is installed)
    try:
        from lestash_server.routes import linkedin

        app.include_router(linkedin.router)
    except ImportError:
        pass

    # Optional micro.blog routes (only if lestash-microblog is installed)
    try:
        from lestash_server.routes import microblog

        app.include_router(microblog.router)
    except ImportError:
        pass

    # arXiv routes; importing a paper answers 501 if lestash-arxiv isn't installed
    from lestash_server.routes import arxiv

    app.include_router(arxiv.router)

    # Optional YouTube routes (only if lestash-youtube is installed)
    try:
        from lestash_server.routes import youtube

        app.include_router(youtube.router)
    except ImportError:
        pass

    @app.get("/api/health", response_model=HealthResponse)
    def health():
        with get_db() as conn:
            count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        return HealthResponse(version=__version__, items=count)

    # Serve the frontend: static files, and index.html for client-side routes. This runs
    # as a 404 handler rather than a catch-all route, so routing is untouched: a known API
    # path called with the wrong method stays a 405, and an unknown /api path stays a JSON
    # 404 for every method, never HTTP 200 with the app page.
    if static_dir:
        from pathlib import Path

        from fastapi.exception_handlers import http_exception_handler
        from fastapi.responses import FileResponse
        from starlette.exceptions import HTTPException as StarletteHTTPException

        static_root = Path(static_dir).resolve()
        index_path = static_root / "index.html"

        app.mount("/static", StaticFiles(directory=static_dir), name="static")

        @app.exception_handler(StarletteHTTPException)
        async def spa_fallback(request: Request, exc: StarletteHTTPException):
            # The decoded path as routed (url.path is rebuilt and loses an encoded "?"),
            # without the app's root_path. Inside a mount (/static), root_path includes
            # the mount and app_root_path holds the app's own
            scope = request.scope
            path = scope["path"]
            root = scope.get("app_root_path", scope.get("root_path", "")).rstrip("/")
            if root and (path == root or path.startswith(root + "/")):
                path = path[len(root) :]  # /stash/x -> /x, but /stashed.js stays whole
            path = path.lstrip("/")  # "//api/x" is still an API path
            # /api and the /static mount answer for themselves: a missing endpoint or
            # asset is a 404, never the app page
            own_404 = any(path == p or path.startswith(p + "/") for p in ("api", "static"))
            if exc.status_code != 404 or own_404 or request.method not in ("GET", "HEAD"):
                return await http_exception_handler(request, exc)
            # Resolve first: a decoded "../" must not reach outside the static folder
            try:
                file_path = (static_root / path).resolve()
                is_asset = file_path.is_relative_to(static_root) and file_path.is_file()
            except (ValueError, OSError):  # a decoded NUL byte, a name too long, ...
                is_asset = False
            # The app's files change on every deploy: the browser must ask each time
            # (a cheap 304 when unchanged), or it can run old modules beside new ones
            fresh = {"Cache-Control": "no-cache"}
            if is_asset:
                return FileResponse(file_path, headers=fresh)
            return FileResponse(index_path, media_type="text/html", headers=fresh)

    return app
