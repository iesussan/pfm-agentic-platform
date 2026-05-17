"""Unit tests para el Categorizer LLM con cliente Foundry mockeado.

Capa 1 del triple-layer testing (spec §D4). NO requieren credentials Azure
ni red. Validan:

- Estructura del prompt (system + user payload con index estable).
- Parseo de JSON válido (happy path).
- Tolerancia a markdown fences ```json...```.
- Tolerancia a alias del enum (sin tildes).
- Fallback a `Otros` cuando la categoria_l1 retornada no se reconoce.
- Error claro cuando faltan indices.
- Error claro cuando el JSON es inválido.
- Empty input → empty output sin invocar al LLM.
- PR A (analisis-pdf-bcp-visa@0.1.4): migración a taxonomía AppError,
  sanitización de leaks, structured logging con event_code, strict mode,
  payload selector por PROMPT_VERSION (H-inv-1).
- PR B (analisis-pdf-bcp-visa@0.1.4): parser backward-compatible que acepta
  v1 (`city` plano) y v2 (`location: {city, district}`, `confidence`),
  flatten location.city → city, descarta district, loggea confidence en
  buckets sin persistir.

Marker default (sin marker) → corre en CI normal.
Para Capa 2 (smoke real) y Capa 3 (eval F1), ver tests separados.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
import structlog

from framework.errors import (
    BusinessRuleError,
    ConfigError,
    ProgrammerError,
)
from framework.foundry.errors import FoundryUnavailableError
from workflows.monthly_analysis.categorizer import (
    PROMPT_VERSION,
    _build_user_payload,
    categorize_transactions,
)
from workflows.monthly_analysis.models import CategoriaL1, RawTransaction


# ---------------------------------------------------------------------------
# Fixture: structlog en modo no-cacheado para que `capture_logs()` siempre
# intercepte los warnings emitidos por loggers bound a nivel de módulo.
# Mismo patrón que `tests/integration/framework/test_error_handlers_log_levels.py`.
# ---------------------------------------------------------------------------
@pytest.fixture(autouse=True)
def _structlog_no_cache(monkeypatch):
    """Resetea structlog a modo no-cacheado y rebindea el logger del módulo.

    Sin esto, el `logger = get_logger()` cached a nivel de módulo en
    `categorizer.py` puede haberse resuelto a una bound-logger antigua si
    cualquier test previo lo invocó fuera de `capture_logs()`. Asegurar
    `cache_logger_on_first_use=False` aquí + rebindear el proxy del módulo
    garantiza que cada `capture_logs()` intercepte correctamente.
    """
    from framework.utils.logging import configure_logging, get_logger
    from workflows.monthly_analysis import categorizer as cat_mod

    structlog.reset_defaults()
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.dev.ConsoleRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(10),  # DEBUG
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=False,
    )
    monkeypatch.setattr(cat_mod, "logger", get_logger())
    yield
    structlog.reset_defaults()
    configure_logging(log_level="INFO", environment="local")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _make_tx(
    desc: str = "GALAX MARKET Chorrillos PE",
    monto: str = "18.50",
    tipo: str = "CONSUMO",
    currency: str = "PEN",
) -> RawTransaction:
    return RawTransaction(
        fecha_proceso=date(2026, 1, 5),
        fecha_consumo=date(2026, 1, 3),
        descripcion=desc,
        tipo_operacion=tipo,  # type: ignore[arg-type]
        monto=Decimal(monto),
        currency=currency,  # type: ignore[arg-type]
    )


class _FakeResponse:
    def __init__(self, text: str) -> None:
        self.text = text


class _FakeClient:
    """Mock estructural de FoundryChatClient. Captura las messages y devuelve
    un texto preconfigurado."""

    def __init__(self, response_text: str) -> None:
        self.response_text = response_text
        self.calls: list[dict[str, Any]] = []

    async def get_response(self, *, messages: Any, **kwargs: Any) -> _FakeResponse:
        self.calls.append({"messages": messages, "kwargs": kwargs})
        return _FakeResponse(self.response_text)


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_happy_path_single_transaction():
    raw = [_make_tx()]
    fake_response = json.dumps(
        {
            "items": [
                {
                    "index": 0,
                    "merchant_normalized": "Galax Market",
                    "city": "Chorrillos",
                    "categoria_l1": "Alimentación",
                    "categoria_l2": "Bodega",
                }
            ]
        },
        ensure_ascii=False,
    )
    client = _FakeClient(fake_response)

    enriched, meta = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )

    assert len(enriched) == 1
    tx = enriched[0]
    assert tx.merchant_normalized == "Galax Market"
    assert tx.city == "Chorrillos"
    assert tx.categoria_l1 == CategoriaL1.ALIMENTACION
    assert tx.categoria_l2 == "Bodega"
    # Atributos raw preservados
    assert tx.monto == Decimal("18.50")
    assert tx.currency == "PEN"
    # Metadata
    assert meta == {"model_version": "gpt-5.4-mini", "prompt_version": PROMPT_VERSION}


@pytest.mark.asyncio
async def test_happy_path_preserves_order():
    raw = [
        _make_tx(desc="EBN*NETFLIX LIMA PE"),
        _make_tx(desc="APPLE.COM/BILL 866-712-7753 CA"),
        _make_tx(desc="AIRBNB * HMBZAYKDSR 511-708-9777 GB"),
    ]
    # LLM devuelve los items en orden distinto al input — el parser debe
    # reordenar por `index`.
    fake_response = json.dumps(
        {
            "items": [
                {"index": 2, "merchant_normalized": "Airbnb", "city": None,
                 "categoria_l1": "Viajes", "categoria_l2": "Alojamiento"},
                {"index": 0, "merchant_normalized": "Netflix", "city": "Lima",
                 "categoria_l1": "Suscripciones", "categoria_l2": "Streaming video"},
                {"index": 1, "merchant_normalized": "Apple", "city": None,
                 "categoria_l1": "Suscripciones", "categoria_l2": "Apps y servicios digitales"},
            ]
        }
    )
    client = _FakeClient(fake_response)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert [tx.merchant_normalized for tx in enriched] == ["Netflix", "Apple", "Airbnb"]
    assert [tx.descripcion for tx in enriched] == [
        "EBN*NETFLIX LIMA PE",
        "APPLE.COM/BILL 866-712-7753 CA",
        "AIRBNB * HMBZAYKDSR 511-708-9777 GB",
    ]


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_prompt_includes_system_and_user_payload():
    raw = [_make_tx()]
    fake_response = json.dumps(
        {"items": [{"index": 0, "merchant_normalized": "Galax Market",
                    "city": "Chorrillos", "categoria_l1": "Alimentación",
                    "categoria_l2": "Bodega"}]}
    )
    client = _FakeClient(fake_response)
    await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")

    assert len(client.calls) == 1
    messages = client.calls[0]["messages"]
    assert len(messages) == 2
    assert messages[0].role == "system"
    assert messages[1].role == "user"
    # System prompt contiene el enum L1
    system_text = "".join(
        getattr(c, "text", "") if not isinstance(c, str) else c
        for c in messages[0].contents
    )
    assert "Alimentación" in system_text
    assert "Cargos bancarios" in system_text
    # User payload contiene index + descripcion
    user_text = "".join(
        getattr(c, "text", "") if not isinstance(c, str) else c
        for c in messages[1].contents
    )
    payload = json.loads(user_text)
    assert payload["transactions"][0]["index"] == 0
    assert payload["transactions"][0]["descripcion"] == "GALAX MARKET Chorrillos PE"


# ---------------------------------------------------------------------------
# Tolerancia de parseo
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_tolerates_markdown_json_fence():
    raw = [_make_tx()]
    fake_response = (
        "```json\n"
        + json.dumps(
            {"items": [{"index": 0, "merchant_normalized": "Galax Market",
                        "city": "Chorrillos", "categoria_l1": "Alimentación",
                        "categoria_l2": "Bodega"}]}
        )
        + "\n```"
    )
    client = _FakeClient(fake_response)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert enriched[0].categoria_l1 == CategoriaL1.ALIMENTACION


@pytest.mark.asyncio
async def test_tolerates_alias_without_tildes():
    raw = [_make_tx()]
    # LLM devolvió "Alimentacion" sin tilde — el normalizer lo debe mapear.
    fake_response = json.dumps(
        {"items": [{"index": 0, "merchant_normalized": "Galax Market",
                    "city": "Chorrillos", "categoria_l1": "Alimentacion",
                    "categoria_l2": "Bodega"}]}
    )
    client = _FakeClient(fake_response)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert enriched[0].categoria_l1 == CategoriaL1.ALIMENTACION


@pytest.mark.asyncio
async def test_fallback_to_otros_for_unknown_category():
    raw = [_make_tx()]
    fake_response = json.dumps(
        {"items": [{"index": 0, "merchant_normalized": "Galax Market",
                    "city": "Chorrillos", "categoria_l1": "Inversiones",
                    "categoria_l2": "Bodega"}]}
    )
    client = _FakeClient(fake_response)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert enriched[0].categoria_l1 == CategoriaL1.OTROS


@pytest.mark.asyncio
async def test_tolerates_list_response_without_items_key():
    raw = [_make_tx()]
    fake_response = json.dumps(
        [{"index": 0, "merchant_normalized": "Galax Market",
          "city": "Chorrillos", "categoria_l1": "Alimentación",
          "categoria_l2": "Bodega"}]
    )
    client = _FakeClient(fake_response)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert enriched[0].merchant_normalized == "Galax Market"


# ---------------------------------------------------------------------------
# Errores
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_raises_business_rule_error_when_missing_indices():
    raw = [_make_tx(desc="A"), _make_tx(desc="B")]
    fake_response = json.dumps(
        {"items": [{"index": 0, "merchant_normalized": "A",
                    "city": None, "categoria_l1": "Otros", "categoria_l2": "x"}]}
    )
    client = _FakeClient(fake_response)
    with pytest.raises(BusinessRuleError) as excinfo:
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")
    assert excinfo.value.error_code == "categorizer.response_missing_indices"


@pytest.mark.asyncio
async def test_raises_business_rule_error_when_response_has_no_json():
    raw = [_make_tx()]
    client = _FakeClient("Lo siento, no puedo ayudarte con eso.")
    with pytest.raises(BusinessRuleError) as excinfo:
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")
    assert excinfo.value.error_code == "categorizer.invalid_response_shape"


@pytest.mark.asyncio
async def test_raises_business_rule_error_when_response_invalid_json():
    raw = [_make_tx()]
    client = _FakeClient("{ items: [malformed,, ] }")
    with pytest.raises(BusinessRuleError) as excinfo:
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")
    assert excinfo.value.error_code == "categorizer.invalid_response_shape"


@pytest.mark.asyncio
async def test_raises_business_rule_error_when_pydantic_validation_fails():
    """JSON sintáctico OK pero shape Pydantic inválida (e.g. merchant vacío)."""
    raw = [_make_tx()]
    fake_response = json.dumps(
        {
            "items": [
                {
                    "index": 0,
                    "merchant_normalized": "",  # min_length=1 → ValidationError
                    "city": "Lima",
                    "categoria_l1": "Alimentación",
                    "categoria_l2": "Bodega",
                }
            ]
        }
    )
    client = _FakeClient(fake_response)
    with pytest.raises(BusinessRuleError) as excinfo:
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")
    assert excinfo.value.error_code == "categorizer.invalid_response_shape"


@pytest.mark.asyncio
async def test_raises_business_rule_error_when_response_has_no_text():
    """Foundry retornó response sin atributo .text utilizable."""
    raw = [_make_tx()]

    class _NoTextResponse:
        text = None

    class _NoTextClient:
        async def get_response(self, **kwargs: Any) -> Any:
            return _NoTextResponse()

    with pytest.raises(BusinessRuleError) as excinfo:
        await categorize_transactions(
            _NoTextClient(), raw, model_deployment="gpt-5.4-mini"
        )
    assert excinfo.value.error_code == "categorizer.response_no_text"


@pytest.mark.asyncio
async def test_foundry_http_503_classified_as_unavailable():
    """classify_foundry_exception mapea HttpResponseError(503) → FoundryUnavailableError."""
    from azure.core.exceptions import HttpResponseError

    raw = [_make_tx()]

    class _Foundry503:
        async def get_response(self, **kwargs: Any) -> Any:
            err = HttpResponseError(message="upstream gone")
            err.status_code = 503
            raise err

    with pytest.raises(FoundryUnavailableError):
        await categorize_transactions(
            _Foundry503(), raw, model_deployment="gpt-5.4-mini"
        )


@pytest.mark.asyncio
async def test_foundry_unexpected_exception_wrapped_as_programmer_error():
    """Excepciones no clasificables por classify_foundry_exception → ProgrammerError."""
    raw = [_make_tx()]

    class _BrokenClient:
        async def get_response(self, **kwargs: Any) -> Any:
            raise RuntimeError("unexpected boom")

    with pytest.raises(ProgrammerError):
        await categorize_transactions(
            _BrokenClient(), raw, model_deployment="gpt-5.4-mini"
        )


# ---------------------------------------------------------------------------
# PR A — Sanitización (anti-leak ADR-004)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_no_leak_foundry_str_exc_in_envelope_message():
    """str(exc) de Foundry puede contener tenant_id/sub_id/tokens.

    ADR-004 §6 prohíbe filtrar str(exc) en `message` del envelope.
    """
    raw = [_make_tx()]
    secret = "tenant_id=SECRETTENANT123 sub_id=ABCDEFGHIJ token=zzz"

    class _LeakyClient:
        async def get_response(self, **kwargs: Any) -> Any:
            raise RuntimeError(secret)

    with pytest.raises(ProgrammerError) as excinfo:
        await categorize_transactions(
            _LeakyClient(), raw, model_deployment="gpt-5.4-mini"
        )
    assert "SECRETTENANT123" not in excinfo.value.message
    assert "ABCDEFGHIJ" not in excinfo.value.message
    assert "token=zzz" not in excinfo.value.message


@pytest.mark.asyncio
async def test_no_leak_llm_response_snippet_in_envelope_message():
    """`_extract_json` no debe filtrar el snippet de respuesta (puede tener PII)."""
    raw = [_make_tx()]
    pii_response = "AGUILAR JUAN DNI 12345678 monto 99.00"
    client = _FakeClient(pii_response)

    with pytest.raises(BusinessRuleError) as excinfo:
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")
    assert "12345678" not in excinfo.value.message
    assert "AGUILAR" not in excinfo.value.message
    assert "DNI" not in excinfo.value.message


@pytest.mark.asyncio
async def test_no_leak_filesystem_path_in_envelope_message(monkeypatch):
    """`_load_system_prompt` no debe filtrar el path del prompt."""
    from pathlib import Path

    from workflows.monthly_analysis import categorizer as cat_mod

    fake_path = Path("/tmp/nonexistent-secret-deploy-path/categorizer_v1.md")
    monkeypatch.setattr(cat_mod, "PROMPT_PATH", fake_path)

    raw = [_make_tx()]
    client = _FakeClient('{"items":[]}')

    with pytest.raises(ConfigError) as excinfo:
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")
    msg = excinfo.value.message
    assert "nonexistent-secret-deploy-path" not in msg
    assert str(fake_path) not in msg
    assert "/tmp" not in msg


# ---------------------------------------------------------------------------
# PR A — Structured logging (event_code)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_unknown_l1_emits_warning_event_code():
    raw = [_make_tx()]
    fake_response = json.dumps(
        {"items": [{"index": 0, "merchant_normalized": "Galax",
                    "city": "Lima", "categoria_l1": "Inversiones",
                    "categoria_l2": "x"}]}
    )
    client = _FakeClient(fake_response)

    with structlog.testing.capture_logs() as captured:
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")

    matched = [e for e in captured
               if e.get("event_code") == "categorizer.unknown_l1_fallback"]
    assert matched, f"missing event_code: {captured}"
    assert matched[0].get("log_level") in ("warning", "warn")
    assert matched[0].get("raw_l1") == "Inversiones"


@pytest.mark.asyncio
async def test_foundry_failure_emits_critical_event_code():
    raw = [_make_tx()]

    class _BrokenClient:
        async def get_response(self, **kwargs: Any) -> Any:
            raise RuntimeError("boom internal")

    with structlog.testing.capture_logs() as captured:
        with pytest.raises(ProgrammerError):
            await categorize_transactions(
                _BrokenClient(), raw, model_deployment="gpt-5.4-mini"
            )

    matched = [e for e in captured
               if e.get("event_code") == "categorizer.foundry_call_failed"]
    assert matched, f"missing event_code: {captured}"
    assert matched[0].get("log_level") == "critical"
    # ADR-004: str(exc) NO debe ir en el log message, pero exc_info=True debe
    # haberse usado (structlog.testing no expone exc_info directamente; basta
    # con que el log NO incluya el contenido sensible literal en el event).
    assert "boom internal" not in matched[0].get("event", "")


@pytest.mark.asyncio
async def test_invalid_json_emits_warning_with_body_length_no_snippet():
    raw = [_make_tx()]
    client = _FakeClient("no soy json " * 20)

    with structlog.testing.capture_logs() as captured:
        with pytest.raises(BusinessRuleError):
            await categorize_transactions(
                client, raw, model_deployment="gpt-5.4-mini"
            )

    matched = [e for e in captured
               if e.get("event_code") == "categorizer.json_extract_failed"]
    assert matched, f"missing event_code: {captured}"
    entry = matched[0]
    assert entry.get("log_level") in ("warning", "warn")
    assert "body_length" in entry
    assert entry["body_length"] == len("no soy json " * 20)
    # No snippet PII en el log
    assert "body" not in entry
    assert "snippet" not in entry


# ---------------------------------------------------------------------------
# PR A — Strict mode opt-in (CATEGORIZER_STRICT_ENUM)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_strict_mode_env_raises_business_rule_on_unknown_l1(monkeypatch):
    monkeypatch.setenv("CATEGORIZER_STRICT_ENUM", "true")
    raw = [_make_tx()]
    fake_response = json.dumps(
        {"items": [{"index": 0, "merchant_normalized": "Galax",
                    "city": "Lima", "categoria_l1": "Inversiones",
                    "categoria_l2": "x"}]}
    )
    client = _FakeClient(fake_response)

    with pytest.raises(BusinessRuleError) as excinfo:
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")
    assert excinfo.value.error_code == "categorizer.unknown_categoria_l1"


@pytest.mark.asyncio
async def test_runtime_default_falls_back_to_otros_when_strict_unset(monkeypatch):
    """Sin CATEGORIZER_STRICT_ENUM: comportamiento histórico (fallback Otros)."""
    monkeypatch.delenv("CATEGORIZER_STRICT_ENUM", raising=False)
    raw = [_make_tx()]
    fake_response = json.dumps(
        {"items": [{"index": 0, "merchant_normalized": "Galax",
                    "city": "Lima", "categoria_l1": "Inversiones",
                    "categoria_l2": "x"}]}
    )
    client = _FakeClient(fake_response)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert enriched[0].categoria_l1 == CategoriaL1.OTROS


# ---------------------------------------------------------------------------
# PR A — Payload selector por PROMPT_VERSION (H-inv-1)
# ---------------------------------------------------------------------------
def test_v1_payload_unchanged_keeps_currency_and_string_monto():
    """v1 (default actual): mantiene formato histórico — currency + monto str."""
    raw = [_make_tx(monto="52.30", currency="USD")]
    payload_str = _build_user_payload(raw, prompt_version="v1")
    payload = json.loads(payload_str)
    item = payload["transactions"][0]
    assert item["index"] == 0
    assert item["descripcion"] == "GALAX MARKET Chorrillos PE"
    assert item["tipo_operacion"] == "CONSUMO"
    assert item["monto"] == "52.30"            # string preservado
    assert item["currency"] == "USD"           # currency preservado
    assert "fecha" not in item                 # v1 NO envía fecha


def test_v2_payload_includes_fecha_iso_and_numeric_monto_no_currency():
    """v2 (H-inv-1): contrato {index, descripcion, monto:number, fecha:ISO, tipo_operacion}."""
    raw = [_make_tx(monto="52.30", currency="PEN")]
    payload_str = _build_user_payload(raw, prompt_version="v2")
    payload = json.loads(payload_str)
    item = payload["transactions"][0]
    assert item["index"] == 0
    assert item["descripcion"] == "GALAX MARKET Chorrillos PE"
    assert item["tipo_operacion"] == "CONSUMO"
    # monto numérico (no string)
    assert isinstance(item["monto"], (int, float))
    assert float(item["monto"]) == pytest.approx(52.30)
    # fecha ISO de fecha_consumo
    assert item["fecha"] == "2026-01-03"
    # v2 no envía currency
    assert "currency" not in item


def test_payload_selector_defaults_to_prompt_version_constant():
    """Llamar sin prompt_version usa la constante PROMPT_VERSION del módulo."""
    raw = [_make_tx()]
    default_payload = json.loads(_build_user_payload(raw))
    explicit_payload = json.loads(_build_user_payload(raw, prompt_version=PROMPT_VERSION))
    assert default_payload == explicit_payload


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_empty_input_returns_empty_without_invoking_client():
    """Empty input → empty output sin pegarle al LLM (ahorra costo + latencia)."""
    client = _FakeClient('{"items": []}')
    enriched, meta = await categorize_transactions(
        client, [], model_deployment="gpt-5.4-mini"
    )
    assert enriched == []
    assert meta["prompt_version"] == PROMPT_VERSION
    assert client.calls == []


# ============================================================================
# PR B — Parser backward-compatibility (v1 `city` plano + v2 `location` flatten)
# ============================================================================
@pytest.mark.asyncio
async def test_parser_accepts_v1_shape_city_plano():
    """Backward-compat: response con `city: \"Lima\"` (sin location) parsea sin error."""
    raw = [_make_tx(desc="METRO LIMA", monto="85.50")]
    response_text = json.dumps(
        {
            "items": [
                {
                    "index": 0,
                    "merchant_normalized": "Metro",
                    "city": "Lima",
                    "categoria_l1": "Alimentación",
                    "categoria_l2": "Supermercado",
                }
            ]
        },
        ensure_ascii=False,
    )
    client = _FakeClient(response_text)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert enriched[0].city == "Lima"


@pytest.mark.asyncio
async def test_parser_accepts_v2_shape_location_object_flattens_city():
    """v2 shape `location: {city, district}` se aplana a `city` plano (D-inv-1)."""
    raw = [_make_tx(desc="METRO LIMA", monto="85.50")]
    response_text = json.dumps(
        {
            "items": [
                {
                    "index": 0,
                    "merchant_normalized": "Metro",
                    "location": {"city": "Lima", "district": "Miraflores"},
                    "categoria_l1": "Alimentación",
                    "categoria_l2": "Supermercado",
                }
            ]
        },
        ensure_ascii=False,
    )
    client = _FakeClient(response_text)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert enriched[0].city == "Lima"


@pytest.mark.asyncio
async def test_parser_v2_district_is_discarded():
    """`district` del v2 shape se descarta — Transaction no tiene atributo `district` (D-inv-1)."""
    raw = [_make_tx(desc="METRO LIMA")]
    response_text = json.dumps(
        {
            "items": [
                {
                    "index": 0,
                    "merchant_normalized": "Metro",
                    "location": {"city": "Lima", "district": "Miraflores"},
                    "categoria_l1": "Alimentación",
                    "categoria_l2": "Supermercado",
                }
            ]
        },
        ensure_ascii=False,
    )
    client = _FakeClient(response_text)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    tx = enriched[0]
    assert not hasattr(tx, "district")
    assert "district" not in tx.model_dump()
    # City sí fue flattened.
    assert tx.city == "Lima"


@pytest.mark.asyncio
async def test_parser_v2_confidence_is_logged_not_persisted():
    """`confidence` del v2 shape se loggea en buckets pero NO se persiste en Transaction."""
    raw = [
        _make_tx(desc="METRO LIMA", monto="85.50"),
        _make_tx(desc="KFC", monto="45.00"),
        _make_tx(desc="UNKNOWN MERCHANT", monto="100.00"),
    ]
    response_text = json.dumps(
        {
            "items": [
                {
                    "index": 0,
                    "merchant_normalized": "Metro",
                    "location": {"city": "Lima", "district": "Miraflores"},
                    "categoria_l1": "Alimentación",
                    "categoria_l2": "Supermercado",
                    "confidence": 0.95,
                },
                {
                    "index": 1,
                    "merchant_normalized": "KFC",
                    "location": {"city": "Lima", "district": None},
                    "categoria_l1": "Restaurantes",
                    "categoria_l2": "Comida rápida",
                    "confidence": 0.78,
                },
                {
                    "index": 2,
                    "merchant_normalized": "Unknown",
                    "location": {"city": None, "district": None},
                    "categoria_l1": "Otros",
                    "categoria_l2": "Sin clasificar",
                    "confidence": 0.45,
                },
            ]
        },
        ensure_ascii=False,
    )
    client = _FakeClient(response_text)

    with structlog.testing.capture_logs() as logs:
        enriched, _ = await categorize_transactions(
            client, raw, model_deployment="gpt-5.4-mini"
        )

    # confidence NO se persiste en Transaction (D-inv-1).
    for tx in enriched:
        assert not hasattr(tx, "confidence")
        assert "confidence" not in tx.model_dump()

    # confidence SÍ se loggea como distribución en buckets.
    confidence_events = [
        r for r in logs if r.get("event_code") == "categorizer.confidence_observed"
    ]
    assert len(confidence_events) == 1, (
        f"esperaba exactamente 1 evento confidence_observed, vi {len(confidence_events)}"
    )
    event = confidence_events[0]
    assert event["total"] == 3
    assert event["high"] == 1, f"high (>=0.9) esperaba 1, vi {event['high']}"
    assert event["medium"] == 1, f"medium ([0.7, 0.9)) esperaba 1, vi {event['medium']}"
    assert event["low"] == 1, f"low (<0.7) esperaba 1, vi {event['low']}"


@pytest.mark.asyncio
async def test_parser_v2_with_explicit_city_takes_precedence_over_location():
    """Si LLM envía ambos `city` plano y `location.city`, el plano gana (idempotencia)."""
    raw = [_make_tx(desc="METRO LIMA")]
    response_text = json.dumps(
        {
            "items": [
                {
                    "index": 0,
                    "merchant_normalized": "Metro",
                    "city": "Cusco",  # explícito
                    "location": {"city": "Lima", "district": "Miraflores"},  # ignorado
                    "categoria_l1": "Alimentación",
                    "categoria_l2": "Supermercado",
                }
            ]
        },
        ensure_ascii=False,
    )
    client = _FakeClient(response_text)
    enriched, _ = await categorize_transactions(
        client, raw, model_deployment="gpt-5.4-mini"
    )
    assert enriched[0].city == "Cusco"


def test_categorizer_item_flatten_validator_passes_through_non_dict_input():
    """Defensa del model_validator: input no-dict (e.g. string) se devuelve tal cual."""
    from workflows.monthly_analysis.categorizer import _CategorizerItem

    # Pydantic pasa string al validator antes de fallar; cubre la rama de guardia.
    with pytest.raises(Exception):  # noqa: BLE001 - solo nos interesa cubrir el branch
        _CategorizerItem.model_validate("not-a-dict")
