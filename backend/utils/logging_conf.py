"""Minimal logging setup: structured lines, no request bodies, no file paths of the host."""
from __future__ import annotations

import logging

def configure() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s :: %(message)s",
    )
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
