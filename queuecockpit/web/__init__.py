"""Packaging anchor for the compiled single-page app served by the API layer."""

from __future__ import annotations

from pathlib import Path

#: Directory holding the compiled SPA assets. Populated by the Vite build and
#: force-included into the wheel; may be empty during local development.
STATIC_DIR = Path(__file__).parent / "static"
