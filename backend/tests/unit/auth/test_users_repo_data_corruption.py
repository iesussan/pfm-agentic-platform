"""T2.16 (RD11-4) — users_repo.upsert_on_login DataCorruptionError + grep guard.

Cubre:
- mock cursor.fetchone() retorna None → raise DataCorruptionError con error_code estable
- error_code respeta convención canónica `data.users_upsert_returned_no_row`
- mensaje no incluye datos sensibles (provider_subject, email)
- grep guard: ningún `raise RuntimeError(` queda en framework/auth/
- mutation: si el código revierte a RuntimeError, este test debe fallar
- happy path: cursor.fetchone() retorna fila → retorna UserRow correctamente
"""

from __future__ import annotations

import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from framework.auth.users_repo import UsersRepo
from framework.errors import AppError, DataCorruptionError


def _valid_row(user_id: str = "00000000-0000-0000-0000-000000000001") -> dict:
    return {
        "id": uuid.UUID(user_id),
        "email": "valid@gmail.com",
        "provider": "google",
        "provider_subject": "sub-valid",
        "display_name": "Jane",
        "picture_url": "",
        "created_at": datetime.now(tz=timezone.utc),
        "last_login_at": datetime.now(tz=timezone.utc),
    }


class TestUpsertReturnsNone:
    """Cuando psycopg cursor.fetchone() retorna None tras RETURNING, debe
    raisarse DataCorruptionError (no RuntimeError pre-T2.16, no swallow)."""

    def _patched_repo(self, fetchone_return):
        repo = UsersRepo(connection_string="postgresql://fake/db")

        fake_cursor = MagicMock()
        fake_cursor.fetchone.return_value = fetchone_return
        fake_cursor.__enter__ = lambda self: self
        fake_cursor.__exit__ = lambda *args: None

        fake_conn = MagicMock()
        fake_conn.cursor.return_value = fake_cursor
        fake_conn.__enter__ = lambda self: fake_conn
        fake_conn.__exit__ = lambda *args: None

        return repo, fake_conn

    def test_raises_data_corruption_when_fetchone_none(self):
        repo, fake_conn = self._patched_repo(fetchone_return=None)
        with patch.object(repo, "_connect", return_value=fake_conn), \
             pytest.raises(DataCorruptionError) as exc_info:
            repo.upsert_on_login(
                provider="google",
                provider_subject="sub-LEAKY-SECRET-123",
                email="user-LEAKY-SECRET@gmail.com",
            )

        raised = exc_info.value
        assert isinstance(raised, AppError), (
            "DataCorruptionError debe heredar AppError para preservación catch-all"
        )
        assert raised.error_code == "data.users_upsert_returned_no_row", (
            "T2.16: error_code estable obligatorio"
        )

    def test_message_does_not_leak_provider_subject_or_email(self):
        """Anti PII/secret leak: message NO debe contener el provider_subject
        ni el email del request — son datos del usuario que podrían terminar
        en logs si str(exc) se propaga."""
        repo, fake_conn = self._patched_repo(fetchone_return=None)
        with patch.object(repo, "_connect", return_value=fake_conn), \
             pytest.raises(DataCorruptionError) as exc_info:
            repo.upsert_on_login(
                provider="google",
                provider_subject="sub-LEAKY-SECRET-123",
                email="user-LEAKY-SECRET@gmail.com",
            )

        msg = exc_info.value.message
        assert "LEAKY-SECRET" not in msg, (
            f"PII leak: provider_subject/email aparece en message={msg!r}"
        )

    def test_happy_path_returns_user_row(self):
        """Mutation defensive: si alguien rompe el path normal y todo es DataCorruptionError,
        este test debe fallar."""
        row = _valid_row()
        repo, fake_conn = self._patched_repo(fetchone_return=row)
        with patch.object(repo, "_connect", return_value=fake_conn):
            user = repo.upsert_on_login(
                provider="google",
                provider_subject="sub-happy",
                email="happy@gmail.com",
            )
        assert user.email == "valid@gmail.com"
        assert user.id == "00000000-0000-0000-0000-000000000001"


class TestGrepGuardNoRuntimeErrorInAuth:
    """Defensa anti-regresión: ningún `raise RuntimeError(` debe quedar en
    framework/auth/ después de T2.9 + T2.15 + T2.16. Toda excepción auth
    debe ser AppError clasificada (D6 + RD11)."""

    def test_no_runtime_error_in_framework_auth(self):
        backend_root = Path(__file__).parents[3]
        auth_dir = backend_root / "src" / "framework" / "auth"
        assert auth_dir.is_dir(), f"sanity check: {auth_dir} debe existir"

        result = subprocess.run(
            ["grep", "-rn", "raise RuntimeError(", str(auth_dir)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 1, (
            "T2.16 + D6 + RD11: ningún `raise RuntimeError(` debe quedar en "
            f"framework/auth/. Encontrado:\n{result.stdout}"
        )
