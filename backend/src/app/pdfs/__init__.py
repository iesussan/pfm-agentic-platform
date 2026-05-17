"""Endpoints HTTP del feature `gestion-pdfs@v0.1.0`.

Re-exporta el router para `framework/api/server.py`.
"""

from app.pdfs.routes import router

__all__ = ["router"]
