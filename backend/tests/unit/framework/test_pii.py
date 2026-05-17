"""Tests TDD para `framework/utils/pii.py`.

Golden values calculados manualmente con SHA-256 para fijar la implementación.
"""

from __future__ import annotations

import hashlib

import pytest

from framework.utils import pii


# ---------------------------------------------------------------------------
# hash_user_id
# ---------------------------------------------------------------------------


def test_hash_user_id_with_salt_returns_prefixed_truncated_hash() -> None:
    salt = "test-salt-abc"
    user_id = "alice"
    expected_full = hashlib.sha256(f"{salt}:{user_id}".encode("utf-8")).hexdigest()
    expected = f"u_{expected_full[:12]}"
    assert pii.hash_user_id(user_id, salt) == expected


def test_hash_user_id_deterministic_for_same_inputs() -> None:
    assert pii.hash_user_id("alice", "salt") == pii.hash_user_id("alice", "salt")


def test_hash_user_id_different_for_different_users() -> None:
    a = pii.hash_user_id("alice", "salt")
    b = pii.hash_user_id("bob", "salt")
    assert a != b


def test_hash_user_id_different_for_different_salts() -> None:
    a = pii.hash_user_id("alice", "salt-1")
    b = pii.hash_user_id("alice", "salt-2")
    assert a != b


def test_hash_user_id_with_empty_salt_still_hashes() -> None:
    # En local/dev con salt vacío seguimos hasheando (con warning emitido aparte).
    out = pii.hash_user_id("alice", "")
    assert out.startswith("u_")
    assert len(out) == len("u_") + 12


def test_hash_user_id_handles_unicode() -> None:
    out = pii.hash_user_id("usuario-ñ-éxito", "salt-piña")
    assert out.startswith("u_")
    assert len(out) == 14


def test_hash_user_id_empty_user_id_raises() -> None:
    with pytest.raises(ValueError, match="user_id must not be empty"):
        pii.hash_user_id("", "salt")


# ---------------------------------------------------------------------------
# redact_blob_path
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "path,expected",
    [
        # Path típico: container/<user>/<analysis>/<file>.pdf
        ("pdfs/user-abc-123/analysis-xyz/visa.pdf", "pdfs/<redacted>/<redacted>/<redacted>.pdf"),
        # Path de un solo nivel se redacta entero excepto extensión
        ("secret.pdf", "<redacted>.pdf"),
        # Path sin extensión
        ("pdfs/user-1/data", "pdfs/<redacted>/<redacted>"),
        # Path absoluto blob URL — solo redactamos segmentos
        ("https://account.blob.core.windows.net/container/u-1/f.pdf",
         "https://account.blob.core.windows.net/container/<redacted>/<redacted>.pdf"),
    ],
)
def test_redact_blob_path_redacts_identifiable_segments(path: str, expected: str) -> None:
    assert pii.redact_blob_path(path) == expected


def test_redact_blob_path_preserves_known_prefixes() -> None:
    # Container names known-safe son preservados (pdfs, attachments, etc.)
    out = pii.redact_blob_path("pdfs/alice/file.pdf")
    assert out.startswith("pdfs/")


def test_redact_blob_path_empty_returns_empty() -> None:
    assert pii.redact_blob_path("") == ""


# ---------------------------------------------------------------------------
# warn_if_salt_missing — emite una vez por proceso
# ---------------------------------------------------------------------------


def test_warn_if_salt_missing_emits_once_per_process() -> None:
    pii._SALT_WARNING_EMITTED.clear()

    import structlog.testing
    with structlog.testing.capture_logs() as captured:
        pii.warn_if_salt_missing(salt="", environment="local")
        pii.warn_if_salt_missing(salt="", environment="local")
        pii.warn_if_salt_missing(salt="", environment="local")

    assert pii._SALT_WARNING_EMITTED == {True}
    # CONCERN-3 fix: además del sentinel, verificar exactly-one log emission
    # con el event_code canónico `pii.salt_missing` y level warning.
    warnings = [
        e for e in captured
        if e.get("log_level") == "warning" and e.get("event_code") == "pii.salt_missing"
    ]
    assert len(warnings) == 1, (
        f"Esperaba exactamente 1 warning con event_code=pii.salt_missing, "
        f"obtuve {len(warnings)}. Captured: {captured}"
    )


def test_warn_if_salt_missing_no_emit_when_salt_present() -> None:
    pii._SALT_WARNING_EMITTED.clear()
    pii.warn_if_salt_missing(salt="non-empty", environment="local")
    assert pii._SALT_WARNING_EMITTED == set()


def test_warn_if_salt_missing_no_emit_in_prod() -> None:
    # En prod no se emite warning: fail-fast en lifespan es responsabilidad
    # separada (AC14). Aquí solo validamos que no se emite warning ruidoso.
    pii._SALT_WARNING_EMITTED.clear()
    pii.warn_if_salt_missing(salt="", environment="prod")
    assert pii._SALT_WARNING_EMITTED == set()
