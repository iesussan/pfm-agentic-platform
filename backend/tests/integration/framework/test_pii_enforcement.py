"""PII enforcement test (T3.11, AC4, AC12).

Test programático que falla si algún módulo en `backend/src/framework/` loguea
identificadores PII (`user_id`, `blob_path`, `email`) sin usar los helpers
documentados (`hash_user_id`, `redact_blob_path`, `*_hash`, `blob_ref`).

Es un test de **guard estático** ejecutado por la suite — equivalente al grep
de AC12 pero integrado al CI para evitar drift silencioso entre releases.

Mutation: si alguien añade `logger.info(..., user_id=raw_value, ...)` en código
nuevo del framework, este test FAILS y bloquea el PR.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_FRAMEWORK_ROOT = Path(__file__).resolve().parents[3] / "src" / "framework"

# Identifica los kwargs PII directos en cualquier llamada a logger.
# Permite multilínea con `re.DOTALL`. El patrón captura ``logger.<level>(``
# seguido de cualquier cosa (incluso line breaks) hasta el cierre `)`.
_LOG_CALL_RE = re.compile(
    r"(?:_?logger|log)\.(?:info|warning|error|critical|debug|exception)\s*\((.*?)\)",
    re.DOTALL,
)

# Match `user_id=`, `blob_path=`, `email=` como kwarg al inicio o tras coma.
# EXCLUYE `user_id_hash=`, `user_email_hash=`, `blob_ref=`, etc., porque esos
# YA son redactados.
_PII_KWARG_RE = re.compile(
    r"(?<![A-Za-z0-9_])(user_id|blob_path|email)\s*="
)

# Allowlist: archivos cuyo dominio JUSTIFICA mencionar estos nombres
# (definen helpers o documentan PII en docstrings). Estos archivos NO
# loguean valores raw — los inspeccionamos manualmente al cambiarlos.
_ALLOWLIST = {
    "utils/pii.py",          # define los helpers
    "auth/current_user.py",  # CurrentUser model
}


def _iter_py_files() -> list[Path]:
    return [
        p for p in _FRAMEWORK_ROOT.rglob("*.py")
        if "__pycache__" not in p.parts
    ]


def _relative(p: Path) -> str:
    return p.relative_to(_FRAMEWORK_ROOT).as_posix()


def test_no_framework_module_logs_raw_pii_kwargs() -> None:
    """AC12: ningún logger.* en framework usa user_id=, blob_path=, email= raw."""
    offenders: list[tuple[str, int, str]] = []

    for path in _iter_py_files():
        rel = _relative(path)
        if rel in _ALLOWLIST:
            continue
        text = path.read_text(encoding="utf-8")
        for log_match in _LOG_CALL_RE.finditer(text):
            args = log_match.group(1)
            # Skip si la llamada ya marca explícitamente la excepción.
            if "# noqa: PII" in args:
                continue
            for kwarg_match in _PII_KWARG_RE.finditer(args):
                # Verificar que NO sea parte de `user_id_hash`, `blob_ref`, etc.
                start = kwarg_match.start()
                # Mira los siguientes ~10 chars para asegurar es el kwarg raw.
                snippet = args[start: start + 20]
                # Si el siguiente token después de `=` es `hash_user_id(...)`
                # o `redact_blob_path(...)`, el valor SÍ está redactado.
                value_start = kwarg_match.end()
                value_window = args[value_start: value_start + 80].lstrip()
                if value_window.startswith((
                    "hash_user_id",
                    "redact_blob_path",
                    "_hash",
                )):
                    continue
                # Localizar número de línea
                line_no = text.count("\n", 0, log_match.start() + start) + 1
                offenders.append((rel, line_no, snippet.strip()))

    if offenders:
        msg = "AC12 violations — raw PII in logger calls:\n" + "\n".join(
            f"  {f}:{ln}  →  {snip!r}" for f, ln, snip in offenders
        )
        pytest.fail(msg)


def test_pii_helpers_are_exported() -> None:
    """AC4: garantizar que los helpers existen y son importables."""
    from framework.utils.pii import hash_user_id, redact_blob_path

    assert callable(hash_user_id)
    assert callable(redact_blob_path)
