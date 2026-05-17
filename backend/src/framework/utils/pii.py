"""Helpers PII — `hash_user_id`, `redact_blob_path`, `warn_if_salt_missing`.

Reglas (ADR-004 §4, spec §5.2):
- Nunca loguear `user_id` raw. Usar `hash_user_id(user_id, salt)` → ``"u_<hash12>"``.
- Nunca loguear paths blob identificables. Usar `redact_blob_path(path)`.
- En `environment == "prod"`, `log_salt` vacío debe fail-fast en startup
  (responsabilidad de `lifespan.py`). En `local`/`dev` emitimos warning una
  vez por proceso vía `warn_if_salt_missing`.
"""

from __future__ import annotations

import hashlib
import re

from framework.utils.logging import get_logger

_HASH_PREFIX = "u_"
_HASH_LENGTH = 12

# Set para tracking de "emitido al menos una vez por proceso".
# True como sentinel — usamos set para que clear() funcione sin re-asignar
# en tests (preservando la referencia compartida).
_SALT_WARNING_EMITTED: set[bool] = set()

# Container names known-safe (no contienen PII per se).
_SAFE_CONTAINERS: frozenset[str] = frozenset({"pdfs", "attachments", "exports"})

_BLOB_URL_RE = re.compile(r"^(https?://[^/]+/[^/]+/)(.*)$")


def hash_user_id(user_id: str, salt: str) -> str:
    """Devuelve hash determinístico ``u_<hex12>`` del `user_id` salado.

    - `salt` vacío es legal en local/dev (warning aparte). El hash sigue siendo
      determinístico aunque débil contra fuerza bruta — solo se usa para
      correlación de logs, no para autenticación.
    - `user_id` vacío es inválido (no tiene sentido hashear vacío).
    """
    if not user_id:
        raise ValueError("user_id must not be empty")
    digest = hashlib.sha256(f"{salt}:{user_id}".encode("utf-8")).hexdigest()
    return f"{_HASH_PREFIX}{digest[:_HASH_LENGTH]}"


def redact_blob_path(path: str) -> str:
    """Reemplaza segmentos identificables de un blob path por ``<redacted>``.

    Reglas:
    - Container name conocido (`pdfs`, `attachments`, `exports`) se preserva.
    - Cualquier otro segmento se reemplaza por ``<redacted>``.
    - Extensión del último segmento se preserva (`.pdf`, `.json`, etc.).
    - Soporta URLs blob absolutas: preserva `https://host/container/`.
    """
    if not path:
        return ""

    # Si es URL absoluta, separar prefijo (https://host/container/) del resto.
    m = _BLOB_URL_RE.match(path)
    if m:
        prefix, rest = m.group(1), m.group(2)
        return prefix + _redact_segments(rest)

    return _redact_segments(path)


def _redact_segments(path: str) -> str:
    segments = path.split("/")
    out: list[str] = []
    for idx, seg in enumerate(segments):
        if idx == 0 and seg in _SAFE_CONTAINERS:
            out.append(seg)
            continue
        if "." in seg and idx == len(segments) - 1:
            # Preservar extensión del último segmento.
            base, _, ext = seg.rpartition(".")
            out.append(f"<redacted>.{ext}" if ext else "<redacted>")
        else:
            out.append("<redacted>")
    return "/".join(out)


def warn_if_salt_missing(salt: str, environment: str) -> None:
    """Emite warning ``pii.salt_missing`` una vez por proceso en local/dev.

    En `prod` no emite: el fail-fast es responsabilidad de `lifespan.py`
    (AC14). Esta función es idempotente respecto al proceso.
    """
    if salt:
        return
    if environment == "prod":
        # No-op aquí; lifespan.py hace fail-fast.
        return
    if True in _SALT_WARNING_EMITTED:
        return
    _SALT_WARNING_EMITTED.add(True)
    # Lazy logger: obtener por llamada en vez de cachear a nivel módulo.
    # Razón: con `cache_logger_on_first_use=True` un logger module-level
    # se cachea con el processor chain al primer log call, y futuras
    # `structlog.testing.capture_logs()` no pueden interceptarlo.
    get_logger(component="pii").warning(
        "pii: log_salt empty — user_id hashes are weak against brute force",
        event_code="pii.salt_missing",
        environment=environment,
    )


__all__ = [
    "hash_user_id",
    "redact_blob_path",
    "warn_if_salt_missing",
]
