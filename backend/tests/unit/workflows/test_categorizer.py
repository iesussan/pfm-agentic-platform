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

Marker default (sin marker) → corre en CI normal.
Para Capa 2 (smoke real) y Capa 3 (eval F1), ver tests separados.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from workflows.monthly_analysis.categorizer import (
    CategorizerError,
    PROMPT_VERSION,
    categorize_transactions,
)
from workflows.monthly_analysis.models import CategoriaL1, RawTransaction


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
async def test_raises_when_missing_indices():
    raw = [_make_tx(desc="A"), _make_tx(desc="B")]
    fake_response = json.dumps(
        {"items": [{"index": 0, "merchant_normalized": "A",
                    "city": None, "categoria_l1": "Otros", "categoria_l2": "x"}]}
    )
    client = _FakeClient(fake_response)
    with pytest.raises(CategorizerError, match="faltan indices"):
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")


@pytest.mark.asyncio
async def test_raises_when_response_has_no_json():
    raw = [_make_tx()]
    client = _FakeClient("Lo siento, no puedo ayudarte con eso.")
    with pytest.raises(CategorizerError, match="no contiene JSON"):
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")


@pytest.mark.asyncio
async def test_raises_when_response_invalid_json():
    raw = [_make_tx()]
    client = _FakeClient("{ items: [malformed,, ] }")
    with pytest.raises(CategorizerError):
        await categorize_transactions(client, raw, model_deployment="gpt-5.4-mini")


@pytest.mark.asyncio
async def test_raises_when_foundry_client_throws():
    raw = [_make_tx()]

    class _BrokenClient:
        async def get_response(self, **kwargs: Any) -> Any:
            raise RuntimeError("foundry 503")

    with pytest.raises(CategorizerError, match="foundry get_response falló"):
        await categorize_transactions(
            _BrokenClient(), raw, model_deployment="gpt-5.4-mini"
        )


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
