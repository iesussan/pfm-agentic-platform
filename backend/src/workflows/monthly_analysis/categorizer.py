"""Categorizer LLM — analisis-pdf-bcp-visa v0.1.0.

Toma una lista de `RawTransaction` (output del Extractor) y produce una lista
de `Transaction` enriquecida con `merchant_normalized`, `city`, `categoria_l1`
y `categoria_l2`.

Usa `agent_framework.foundry.FoundryChatClient` con deployment configurable
(default `gpt-5.4-mini`). El cliente Foundry se **inyecta** desde el caller
(provider del framework) para mantener testabilidad y lifecycle correcto.

Estrategia de testing (spec §D4):
- Capa 1 (unit, CI): mock del client → valida prompt + parseo + fallback.
- Capa 2 (smoke, opt-in `pytest -m foundry_real`): llamada real mínima.
- Capa 3 (eval, `pytest -m eval_llm`): F1 ≥ 0.95 vs ground truth de 31 tx.

Versionado:
- `PROMPT_VERSION` y `MODEL_VERSION_FALLBACK` se exponen para checkpoints
  livianos del orquestador (D2 retry inteligente).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Protocol

from agent_framework import Message
from pydantic import BaseModel, Field, ValidationError

from workflows.monthly_analysis.models import (
    CategoriaL1,
    RawTransaction,
    Transaction,
)


PROMPT_VERSION = "v1"
PROMPT_PATH = Path(__file__).parent / "prompts" / "categorizer_v1.md"


class CategorizerError(RuntimeError):
    """Error de invocación o parseo del Categorizer."""


class FoundryClientProtocol(Protocol):
    """Subset estructural de `FoundryChatClient` que usamos."""

    async def get_response(self, messages: Any, **kwargs: Any) -> Any: ...


class _CategorizerItem(BaseModel):
    """Item individual del JSON que esperamos del LLM."""

    index: int
    merchant_normalized: str = Field(min_length=1, max_length=60)
    city: str | None = None
    categoria_l1: CategoriaL1
    categoria_l2: str = Field(min_length=1, max_length=40)


class _CategorizerResponse(BaseModel):
    items: list[_CategorizerItem]


def _load_system_prompt() -> str:
    if not PROMPT_PATH.exists():
        raise CategorizerError(f"prompt no encontrado en {PROMPT_PATH}")
    return PROMPT_PATH.read_text(encoding="utf-8")


def _build_user_payload(transactions: list[RawTransaction]) -> str:
    """Serializa las transacciones de input como JSON compacto con `index`."""
    items = [
        {
            "index": i,
            "descripcion": tx.descripcion,
            "tipo_operacion": tx.tipo_operacion,
            "monto": str(tx.monto),
            "currency": tx.currency,
        }
        for i, tx in enumerate(transactions)
    ]
    return json.dumps({"transactions": items}, ensure_ascii=False)


_JSON_BLOCK_RE = re.compile(r"\{[\s\S]*\}")


def _extract_json(text: str) -> dict[str, Any]:
    """Extrae el primer JSON object del texto del LLM.

    Tolerante a respuestas envueltas en markdown ```json ... ``` o con texto
    explicativo alrededor (degradación graceful).
    """
    text = text.strip()
    # Remover fences markdown
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = _JSON_BLOCK_RE.search(text)
        if not m:
            raise CategorizerError(f"respuesta LLM no contiene JSON: {text[:200]!r}")
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError as exc:
            raise CategorizerError(f"JSON inválido: {exc}") from exc


def _normalize_to_enum(raw: str) -> CategoriaL1:
    """Mapea variantes razonables al enum L1 cerrado.

    Tolera mayúsculas/minúsculas, sin tildes, y aliases comunes que el LLM
    podría retornar (e.g. 'Alimentacion' sin tilde).
    """
    # Match exacto primero
    for cat in CategoriaL1:
        if cat.value == raw:
            return cat

    norm = raw.strip().lower()
    # Quitar tildes
    replacements = {"á": "a", "é": "e", "í": "i", "ó": "o", "ú": "u", "ñ": "n"}
    for k, v in replacements.items():
        norm = norm.replace(k, v)

    alias_map: dict[str, CategoriaL1] = {
        "alimentacion": CategoriaL1.ALIMENTACION,
        "restaurantes": CategoriaL1.RESTAURANTES,
        "salud": CategoriaL1.SALUD,
        "bienestar": CategoriaL1.BIENESTAR,
        "transporte": CategoriaL1.TRANSPORTE,
        "suscripciones": CategoriaL1.SUSCRIPCIONES,
        "viajes": CategoriaL1.VIAJES,
        "hogar y servicios": CategoriaL1.HOGAR_SERVICIOS,
        "hogar": CategoriaL1.HOGAR_SERVICIOS,
        "compras": CategoriaL1.COMPRAS,
        "entretenimiento": CategoriaL1.ENTRETENIMIENTO,
        "educacion": CategoriaL1.EDUCACION,
        "cargos bancarios": CategoriaL1.CARGOS_BANCARIOS,
        "otros": CategoriaL1.OTROS,
    }
    if norm in alias_map:
        return alias_map[norm]
    raise CategorizerError(f"categoria_l1 desconocida: {raw!r}")


def _parse_response(
    text: str, raw_transactions: list[RawTransaction]
) -> list[Transaction]:
    """Parsea la respuesta del LLM y la combina con las transacciones raw.

    Mantiene el orden de las raw transactions, indexa por `index` del response,
    y valida que todos los indices estén presentes.
    """
    data = _extract_json(text)

    # Tolerar payloads sin clave 'items' si vienen como lista directa
    if isinstance(data, list):
        data = {"items": data}

    try:
        # Normalizar categoria_l1 antes de validar pydantic
        for item in data.get("items", []):
            if isinstance(item, dict) and "categoria_l1" in item:
                try:
                    item["categoria_l1"] = _normalize_to_enum(
                        str(item["categoria_l1"])
                    ).value
                except CategorizerError:
                    # Fallback: si el enum no se reconoce, asignar Otros
                    item["categoria_l1"] = CategoriaL1.OTROS.value
        parsed = _CategorizerResponse.model_validate(data)
    except ValidationError as exc:
        raise CategorizerError(f"shape inválida del response: {exc}") from exc

    by_index = {item.index: item for item in parsed.items}
    missing = [i for i in range(len(raw_transactions)) if i not in by_index]
    if missing:
        raise CategorizerError(
            f"response LLM faltan indices {missing} de "
            f"{len(raw_transactions)} transacciones"
        )

    enriched: list[Transaction] = []
    for i, raw in enumerate(raw_transactions):
        item = by_index[i]
        enriched.append(
            Transaction(
                fecha_proceso=raw.fecha_proceso,
                fecha_consumo=raw.fecha_consumo,
                descripcion=raw.descripcion,
                tipo_operacion=raw.tipo_operacion,
                monto=raw.monto,
                currency=raw.currency,
                merchant_normalized=item.merchant_normalized,
                city=item.city,
                categoria_l1=item.categoria_l1,
                categoria_l2=item.categoria_l2,
            )
        )
    return enriched


async def categorize_transactions(
    client: FoundryClientProtocol,
    transactions: list[RawTransaction],
    *,
    model_deployment: str,
) -> tuple[list[Transaction], dict[str, str]]:
    """Categoriza una lista de transacciones usando el LLM.

    Args:
        client: Cliente Foundry inyectado (`FoundryChatClient` mini).
        transactions: Lista de transacciones raw del Extractor.
        model_deployment: Identificador del deployment usado (para metadata).

    Returns:
        Tupla `(transactions_categorizadas, metadata)` donde `metadata`
        contiene `{"model_version": ..., "prompt_version": ...}` para los
        checkpoints livianos del orquestador.

    Raises:
        CategorizerError: si la respuesta del LLM no se puede parsear.
    """
    if not transactions:
        return [], {
            "model_version": model_deployment,
            "prompt_version": PROMPT_VERSION,
        }

    system_prompt = _load_system_prompt()
    user_payload = _build_user_payload(transactions)

    messages = [
        Message(role="system", contents=[system_prompt]),
        Message(role="user", contents=[user_payload]),
    ]

    try:
        response = await client.get_response(messages=messages)
    except Exception as exc:
        raise CategorizerError(f"foundry get_response falló: {exc}") from exc

    text = getattr(response, "text", None)
    if not text or not isinstance(text, str):
        raise CategorizerError(
            f"response sin texto utilizable: {type(response).__name__}"
        )

    enriched = _parse_response(text, transactions)
    metadata = {
        "model_version": model_deployment,
        "prompt_version": PROMPT_VERSION,
    }
    return enriched, metadata
