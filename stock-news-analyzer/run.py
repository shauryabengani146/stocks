"""
Convenience launcher so you can just `python run.py`.

Equivalent to:
    uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

Environment overrides:
    HOST, PORT, RELOAD (set RELOAD=0 to disable auto-reload)
"""

from __future__ import annotations

import os

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "backend.main:app",
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "8000")),
        reload=os.getenv("RELOAD", "1") != "0",
    )
