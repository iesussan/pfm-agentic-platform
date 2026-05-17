"""Categorizer LLM — analisis-pdf-bcp-visa@0.1.4 (PR A).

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

PR A (analisis-pdf-bcp-visa@0.1.4) — observability hardening:
- Excepciones siguen taxonomía AppError (`BusinessRuleError`, `ConfigError`,
  `FoundryRateLimitError|FoundryUnavailableError|FoundryAuthError`, fallback
  `ProgrammerError`). `CategorizerError` fue eliminado.
- Logging estructurado con `event_code`. Foundry boundary loguea critical con
  `exc_info=True`; bug message NO incluye `str(exc)` (ADR-004 §6).
- Sanitización: paths de filesystem, snippets de LLM response y tipo de
  response NO se incluyen en `message` del envelope.
- `_normalize_to_enum` retorna `None` para categorías desconocidas. El caller
  emite warning + fallback Otros; con `CATEGORIZER_STRICT_ENUM=true` el
  fallback se reemplaza por `BusinessRuleError` (modo CI/eval).
- `_build_user_payload` acepta `prompt_version` para serializar al contrato
  esperado por cada prompt (H-inv-1). v2 listo pero NO activado por defecto.

PR B (analisis-pdf-bcp-visa@0.1.4) — prompt v2 adoption:
- `PROMPT_VERSION = "v2"`, `PROMPT_PATH = prompts/categorizer_v2.md`.
- `_CategorizerItem` parser es backward-compatible: acepta v1 (`city` plano)
  y v2 (`location: {city, district}`, `confidence`). `model_validator
  (mode="before")` aplana `location.city → city`. `district` se descarta
  silenciosamente (D-inv-1: aplanar, no persistir hasta v0.2.0).
- `confidence` opcional `[0.0, 1.0]`. NO se persiste en `Transaction`;
  `_parse_response` emite log INFO `categorizer.confidence_observed` con
  buckets {low<0.7, medium∈[0.7,0.9), high≥0.9} para observabilidad.
- `_build_user_payload(prompt_version="v2")` activado por el default
  PROMPT_VERSION="v2": payload con `fecha`, `monto: float`, sin `currency`,
  alineado con `prompts/categorizer_v2.md §Entrada` (cierra H-inv-1).
- v1 sigue disponible en disco (D-inv-5: rollback + auditoría).
"""

from __future__ import annotations

import json
import os
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, Protocol

from agent_framework import Message
from pydantic import BaseModel, Field, ValidationError, model_validator

from framework.errors import (
    BusinessRuleError,
    ConfigError,
    ProgrammerError,
)
from framework.foundry.errors import classify_foundry_exception
from framework.utils.logging import get_logger
from workflows.monthly_analysis.models import (
    CategoriaL1,
    RawTransaction,
    Transaction,
)

PROMPT_VERSION = "v2"
PROMPT_PATH = Path(__file__).parent / "prompts" / "categorizer_v2.md"

logger = get_logger()


class FoundryClientProtocol(Protocol):
    """Subset estructural de `FoundryChatClient` que usamos."""

    async def get_response(self, messages: Any, **kwargs: Any) -> Any: ...


class _CategorizerItem(BaseModel):
    """Item individual del JSON que esperamos del LLM.

    Backward-compatible entre v1 y v2:

    - v1 envía ``{city: "Lima"}`` plano.
    - v2 envía ``{location: {city: "Lima", district: "Miraflores"}, confidence: 0.95}``.

    El ``model_validator(mode="before")`` aplana ``location.city → city`` cuando
    `city` plano no viene. ``district`` se descarta silenciosamente (D-inv-1:
    `Transaction` no expone `district` hasta v0.2.0). ``confidence`` opcional
    se conserva como atributo del item (NO se propaga a `Transaction`) para
    que `_parse_response` pueda emitir el log `categorizer.confidence_observed`.
    """

    index: int
    merchant_normalized: str = Field(min_length=1, max_length=60)
    city: str | None = None
    categoria_l1: CategoriaL1
    categoria_l2: str = Field(min_length=1, max_length=40)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="before")
    @classmethod
    def _flatten_location(cls, data: Any) -> Any:
        """Acepta v2 shape `{location: {city, district}}` y aplana a `city`.

        Si `city` plano viene a nivel raíz (v1 o ambos), tiene precedencia y
        `location.city` se ignora. `location.district` se descarta sin error
        (D-inv-1: persistencia diferida a v0.2.0).
        """
        if not isinstance(data, dict):
            return data
        location = data.get("location")
        if isinstance(location, dict) and data.get("city") in (None, ""):
            loc_city = location.get("city")
            if isinstance(loc_city, str) and loc_city:
                data["city"] = loc_city
        return data


class _CategorizerResponse(BaseModel):
    items: list[_CategorizerItem]


def _load_system_prompt() -> str:
    if not PROMPT_PATH.exists():
        logger.critical(
            "categorizer prompt file missing on disk",
            event_code="categorizer.prompt_missing",
        )
        raise ConfigError(
            "categorizer prompt missing", error_code="categorizer.prompt_missing"
        )
    return PROMPT_PATH.read_text(encoding="utf-8")


def _build_user_payload(
    transactions: list[RawTransaction],
    prompt_version: str = PROMPT_VERSION,
) -> str:
    """Serializa las transacciones de input como JSON compacto con `index`.

    El contrato de entrada al LLM varía por `prompt_version` (H-inv-1):

    - ``v1`` (default actual): ``{index, descripcion, tipo_operacion,
      monto: str, currency}``. Mantiene compatibilidad con prompt v1.
    - ``v2`` (preparado, NO activado por defecto): ``{index, descripcion,
      monto: number, fecha: ISO-8601, tipo_operacion}`` — alineado con
      `prompts/categorizer_v2.md §Entrada`.
    """
    if prompt_version == "v2":
        items = [
            {
                "index": i,
                "descripcion": tx.descripcion,
                "monto": float(tx.monto)
                if isinstance(tx.monto, Decimal)
                else tx.monto,
                "fecha": tx.fecha_consumo.isoformat(),
                "tipo_operacion": tx.tipo_operacion,
            }
            for i, tx in enumerate(transactions)
        ]
    else:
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

    Raises:
        BusinessRuleError: si el response no contiene JSON parseable. El
            ``message`` NO incluye el snippet del response (puede contener PII).
    """
    body_length = len(text)
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = _JSON_BLOCK_RE.search(text)
        if not m:
            logger.warning(
                "categorizer LLM response is not valid JSON",
                event_code="categorizer.json_extract_failed",
                body_length=body_length,
            )
            raise BusinessRuleError(
                "LLM response is not valid JSON",
                error_code="categorizer.invalid_response_shape",
            ) from None
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            logger.warning(
                "categorizer LLM response JSON block invalid",
                event_code="categorizer.json_extract_failed",
                body_length=body_length,
            )
            raise BusinessRuleError(
                "LLM response is not valid JSON",
                error_code="categorizer.invalid_response_shape",
            ) from None


def _normalize_to_enum(raw: str) -> CategoriaL1 | None:
    """Mapea variantes razonables al enum L1 cerrado.

    Tolera mayúsculas/minúsculas, sin tildes, y aliases comunes que el LLM
    podría retornar (e.g. 'Alimentacion' sin tilde).

    Retorna ``None`` si la categoría no se reconoce. El caller decide entre
    warning + fallback Otros (default) o `BusinessRuleError` (strict mode via
    ``CATEGORIZER_STRICT_ENUM=true``).
    """
    for cat in CategoriaL1:
        if cat.value == raw:
            return cat

    norm = raw.strip().lower()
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
    return alias_map.get(norm)


def _resolve_categoria_l1(raw: str) -> CategoriaL1:
    """Resuelve `categoria_l1` aplicando strict-mode env var.

    - Default runtime: unknown → warning event_code + fallback Otros.
    - ``CATEGORIZER_STRICT_ENUM=true`` (CI/eval): unknown → BusinessRuleError.
    """
    normalized = _normalize_to_enum(str(raw))
    if normalized is not None:
        return normalized

    strict = os.getenv("CATEGORIZER_STRICT_ENUM", "").lower() == "true"
    if strict:
        raise BusinessRuleError(
            "LLM returned an unknown categoria_l1 value",
            error_code="categorizer.unknown_categoria_l1",
        )

    # Tronco truncado a 32 chars para evitar log bloat / leak de payloads largos.
    logger.warning(
        "categorizer LLM returned unknown categoria_l1, falling back to Otros",
        event_code="categorizer.unknown_l1_fallback",
        raw_l1=str(raw)[:32],
    )
    return CategoriaL1.OTROS


def _parse_response(
    text: str, raw_transactions: list[RawTransaction]
) -> list[Transaction]:
    """Parsea la respuesta del LLM y la combina con las transacciones raw.

    Mantiene el orden de las raw transactions, indexa por `index` del response,
    y valida que todos los indices estén presentes.
    """
    data = _extract_json(text)

    if isinstance(data, list):
        data = {"items": data}

    try:
        for item in data.get("items", []):
            if isinstance(item, dict) and "categoria_l1" in item:
                item["categoria_l1"] = _resolve_categoria_l1(
                    str(item["categoria_l1"])
                ).value
        parsed = _CategorizerResponse.model_validate(data)
    except ValidationError as exc:
        logger.warning(
            "categorizer LLM response shape invalid",
            event_code="categorizer.invalid_response_shape",
            validation_errors_count=len(exc.errors()),
        )
        raise BusinessRuleError(
            "LLM response shape invalid",
            error_code="categorizer.invalid_response_shape",
        ) from None

    by_index = {item.index: item for item in parsed.items}
    missing = [i for i in range(len(raw_transactions)) if i not in by_index]
    if missing:
        logger.warning(
            "categorizer LLM response missing transaction indices",
            event_code="categorizer.response_missing_indices",
            missing_count=len(missing),
            total_count=len(raw_transactions),
        )
        raise BusinessRuleError(
            "LLM response missing transaction indices",
            error_code="categorizer.response_missing_indices",
        )

    # PR B: confidence observability. v2 prompt opcionalmente devuelve
    # confidence ∈ [0,1] por item. NO se persiste en Transaction (D-inv-1);
    # se loggea como distribución para detectar drifts de calidad.
    confidences = [
        item.confidence for item in parsed.items if item.confidence is not None
    ]
    if confidences:
        low = sum(1 for c in confidences if c < 0.7)
        medium = sum(1 for c in confidences if 0.7 <= c < 0.9)
        high = sum(1 for c in confidences if c >= 0.9)
        logger.info(
            "categorizer LLM confidence distribution observed",
            event_code="categorizer.confidence_observed",
            total=len(confidences),
            low=low,
            medium=medium,
            high=high,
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
        ConfigError: prompt file ausente en disco.
        BusinessRuleError: response del LLM con shape inválida, sin JSON,
            sin texto utilizable, o con indices faltantes.
        FoundryRateLimitError: Foundry respondió HTTP 429.
        FoundryUnavailableError: Foundry HTTP 5xx o network error.
        FoundryAuthError: credenciales del backend rechazadas por Foundry.
        ProgrammerError: cualquier excepción no clasificable (bug).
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
    except Exception as exc:  # noqa: BLE001 - foundry SDK boundary; classify_foundry_exception clasifica a taxonomía AppError y bug genuino se envuelve como ProgrammerError; nunca filtramos str(exc) al envelope.
        logger.critical(
            "categorizer foundry client raised",
            event_code="categorizer.foundry_call_failed",
            model_deployment=model_deployment,
            error_type=type(exc).__name__,
            exc_info=True,
        )
        classified = classify_foundry_exception(exc)
        if classified is not None:
            raise classified from exc
        raise ProgrammerError(
            "categorizer foundry call failed with unexpected exception",
            error_code="categorizer.foundry_call_unexpected",
        ) from exc

    text = getattr(response, "text", None)
    if not text or not isinstance(text, str):
        logger.warning(
            "categorizer LLM response has no usable text",
            event_code="categorizer.response_no_text",
            response_type=type(response).__name__,
        )
        raise BusinessRuleError(
            "LLM response has no usable text",
            error_code="categorizer.response_no_text",
        )

    enriched = _parse_response(text, transactions)
    metadata = {
        "model_version": model_deployment,
        "prompt_version": PROMPT_VERSION,
    }
    return enriched, metadata
