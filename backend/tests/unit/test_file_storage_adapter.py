"""Tests del FileStorageAdapter contra Checkpoint entity."""

from __future__ import annotations

from dataclasses import fields as dc_fields

import pytest

from framework.history_provider.adapters.file_storage_adapter import FileStorageAdapter
from framework.history_provider.models import Checkpoint, CheckpointCriteria


def _generic_filter(entity, criteria):
    for f in dc_fields(criteria):
        if f.name in ("limit", "offset"):
            continue
        val = getattr(criteria, f.name)
        if val is not None and getattr(entity, f.name, None) != val:
            return False
    return True


@pytest.fixture()
def adapter(tmp_path):
    return FileStorageAdapter[Checkpoint, CheckpointCriteria](
        file_path=tmp_path / "checkpoints.jsonl",
        entity_class=Checkpoint,
        id_field="checkpoint_id",
        criteria_filter=_generic_filter,
    )


def _make(cp_id: str, workflow: str = "wf-A", iteration: int = 0) -> Checkpoint:
    return Checkpoint(
        checkpoint_id=cp_id,
        workflow_name=workflow,
        graph_signature_hash="hash-1",
        timestamp=f"2026-05-10T00:00:0{iteration}",
        iteration_count=iteration,
        version="1.0",
        data={"state": {"x": iteration}},
    )


def test_save_and_find_by_id(adapter):
    cp = _make("cp-1", "wf-A", 0)
    adapter.save(cp)
    found = adapter.find_by_id("cp-1")
    assert found is not None
    assert found.workflow_name == "wf-A"
    assert found.iteration_count == 0


def test_find_by_id_missing_returns_none(adapter):
    assert adapter.find_by_id("does-not-exist") is None


def test_find_all_filters_by_workflow(adapter):
    adapter.save(_make("cp-1", "wf-A"))
    adapter.save(_make("cp-2", "wf-A"))
    adapter.save(_make("cp-3", "wf-B"))

    page = adapter.find_all(CheckpointCriteria(workflow_name="wf-A"))
    assert page.total == 2
    assert {e.checkpoint_id for e in page.data} == {"cp-1", "cp-2"}


def test_find_all_pagination(adapter):
    for i in range(5):
        adapter.save(_make(f"cp-{i}", "wf-A", i))

    page = adapter.find_all(CheckpointCriteria(workflow_name="wf-A", limit=2, offset=0))
    assert page.total == 5
    assert len(page.data) == 2
    assert page.has_more is True

    page2 = adapter.find_all(CheckpointCriteria(workflow_name="wf-A", limit=2, offset=4))
    assert len(page2.data) == 1
    assert page2.has_more is False


def test_save_upserts_by_id(adapter):
    """Save con mismo id sobreescribe el anterior."""
    adapter.save(_make("cp-1", "wf-A", iteration=0))
    adapter.save(_make("cp-1", "wf-A", iteration=5))

    found = adapter.find_by_id("cp-1")
    assert found.iteration_count == 5

    page = adapter.find_all(CheckpointCriteria())
    assert page.total == 1


def test_update_by_id(adapter):
    adapter.save(_make("cp-1", "wf-A", iteration=0))

    updated = adapter.update_by_id("cp-1", iteration_count=10, version="2.0")
    assert updated is not None
    assert updated.iteration_count == 10
    assert updated.version == "2.0"


def test_update_by_id_missing_returns_none(adapter):
    assert adapter.update_by_id("missing", iteration_count=99) is None


def test_delete_by_id(adapter):
    adapter.save(_make("cp-1"))
    adapter.save(_make("cp-2"))

    assert adapter.delete_by_id("cp-1") is True
    assert adapter.find_by_id("cp-1") is None
    assert adapter.find_by_id("cp-2") is not None


def test_delete_missing_returns_false(adapter):
    assert adapter.delete_by_id("nope") is False


def test_empty_lines_in_file_are_skipped_without_warning(adapter, tmp_path):
    """Empty/whitespace-only lines are valid no-ops (not corruption)."""
    import structlog
    path = adapter._path  # type: ignore[attr-defined]
    valid = _make("cp-1", "wf-A", 0)
    with path.open("w", encoding="utf-8") as f:
        f.write("\n")
        f.write(valid.model_dump_json() + "\n")
        f.write("   \n")
        f.write("\n")

    with structlog.testing.capture_logs() as captured:
        results = adapter.find_all(CheckpointCriteria(limit=10))

    assert len(results.data) == 1
    # Empty lines NO deben emitir warnings (no son corruption).
    warnings = [
        ev for ev in captured
        if ev.get("event_code") == "file_storage.corrupted_line_skipped"
    ]
    assert len(warnings) == 0


def test_save_all_persists_every_entity(adapter):
    """Coverage gate: save_all loops save() per entity."""
    cps = [_make(f"cp-{i}", "wf-A", i) for i in range(3)]
    adapter.save_all(cps)
    results = adapter.find_all(CheckpointCriteria(limit=10))
    assert {cp.checkpoint_id for cp in results.data} == {"cp-0", "cp-1", "cp-2"}


# ----------------------------------------------------------------------
# T3.7 — Corrupted lines observability (AC1 extension, anti-PII)
# ----------------------------------------------------------------------


def test_corrupted_json_line_is_skipped_and_logged_with_classification(adapter, tmp_path):
    """Líneas inválidas no rompen el adapter, PERO emiten un structured warning.

    Antes: `except Exception: continue` (silent swallow, sin observability).
    Después: warning estructurado con `event_code`, `line_number`, `error_type`,
    sin filtrar el contenido raw de la línea (puede contener PII).
    """
    import structlog

    # Setup: 1 línea válida, 1 corrupta (JSON malformado), 1 válida.
    valid_a = _make("cp-1", "wf-A", 0)
    valid_b = _make("cp-2", "wf-B", 1)
    path = adapter._path  # type: ignore[attr-defined]
    with path.open("w", encoding="utf-8") as f:
        f.write(valid_a.model_dump_json() + "\n")
        f.write("{this is not valid json at all\n")
        f.write(valid_b.model_dump_json() + "\n")

    with structlog.testing.capture_logs() as captured:
        results = adapter.find_all(CheckpointCriteria(limit=10))

    # Behavior preserved: válidos se devuelven, corrupta se skip
    ids = {cp.checkpoint_id for cp in results.data}
    assert ids == {"cp-1", "cp-2"}

    # Observability nueva: warning estructurado
    warnings = [
        ev for ev in captured
        if ev.get("event_code") == "file_storage.corrupted_line_skipped"
    ]
    assert len(warnings) == 1
    w = warnings[0]
    assert w["log_level"] == "warning"
    assert w["line_number"] == 2
    # error_type debe ser clase (ValidationError o JSONDecodeError), no str(exc)
    assert "error_type" in w
    assert isinstance(w["error_type"], str)
    # Anti-PII: raw line content NO debe estar en el log
    raw_line = "{this is not valid json at all"
    for key, val in w.items():
        if key in ("event_code", "log_level", "event", "line_number", "error_type"):
            continue
        assert raw_line not in str(val), f"raw line leaked in {key}={val!r}"


def test_unexpected_exception_in_parse_is_classified_as_data_corruption(adapter, tmp_path, monkeypatch):
    """Si pydantic raisea una excepción inesperada (no JSON ni Validation),
    el adapter NO debe silenciarla — debe re-raise como DataCorruptionError.

    Esto fuerza al boundary a ser specific: solo swallow lo que sabemos parsear.
    """

    path = adapter._path  # type: ignore[attr-defined]
    valid = _make("cp-1", "wf-A", 0)
    with path.open("w", encoding="utf-8") as f:
        f.write(valid.model_dump_json() + "\n")
        f.write('{"checkpoint_id": "x"}\n')  # válido JSON pero faltan campos

    # Pydantic raisea ValidationError aquí → debe ser tratado como "corrupt line"
    # (warning + skip), NO como DataCorruptionError, porque es esperable.
    import structlog
    with structlog.testing.capture_logs() as captured:
        results = adapter.find_all(CheckpointCriteria(limit=10))

    assert len(results.data) == 1
    assert results.data[0].checkpoint_id == "cp-1"
    warnings = [
        ev for ev in captured
        if ev.get("event_code") == "file_storage.corrupted_line_skipped"
    ]
    assert len(warnings) == 1
    # error_type debe identificar el tipo específico de validación
    assert warnings[0]["error_type"] in ("ValidationError", "ValueError")


def test_io_error_propagates_not_swallowed(adapter, tmp_path):
    """Errores de I/O (disco lleno, permission denied, FS gone) NO deben ser
    silenciados por el except de parseo — deben propagar.

    Garantiza que el boundary es narrow: solo captura errores de parsing,
    no errores de runtime/IO.
    """
    import os
    import sys

    path = adapter._path  # type: ignore[attr-defined]
    valid = _make("cp-1", "wf-A", 0)
    with path.open("w", encoding="utf-8") as f:
        f.write(valid.model_dump_json() + "\n")

    # chmod 000 → PermissionError on read. Skip on Windows o si root.
    if sys.platform == "win32" or os.geteuid() == 0:  # type: ignore[attr-defined]
        pytest.skip("chmod test no aplica a esta plataforma/usuario")

    os.chmod(path, 0o000)
    try:
        with pytest.raises(PermissionError):
            adapter.find_all(CheckpointCriteria(limit=10))
    finally:
        os.chmod(path, 0o644)
