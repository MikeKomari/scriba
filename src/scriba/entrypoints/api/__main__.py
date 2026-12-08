"""`python -m scriba.entrypoints.api`: serve the HTTP API with uvicorn."""

from __future__ import annotations

import os

import uvicorn


def main() -> None:
    uvicorn.run(
        "scriba.entrypoints.api.app:create_app",
        factory=True,
        host=os.environ.get("API_HOST", "127.0.0.1"),
        port=int(os.environ.get("API_PORT", "8000")),
        log_config=None,
        access_log=False,  # URLs can carry search text; our handlers log ids only
        proxy_headers=False,
    )


if __name__ == "__main__":
    main()
