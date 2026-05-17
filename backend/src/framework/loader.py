"""Dynamic callable loader — resuelve strings ``"module.path:function"`` al boot.

Usado por `WorkflowProvider` y `dependencies` para cargar workflow factories
y auth resolvers sin imports hardcodeados.
"""

from __future__ import annotations

import importlib
import inspect
from typing import Any, Callable


class LoadError(Exception):
    """Levantado cuando un dotted path no resuelve a un callable válido."""


def load_callable(dotted_path: str) -> Callable[..., Any]:
    """Importa y retorna el callable en *dotted_path*.

    Parameters
    ----------
    dotted_path:
        ``"module.path:attribute"`` — la parte antes de ``:`` se pasa a
        ``importlib.import_module``; la parte después es ``getattr``-ada del
        módulo resultante.

    Raises
    ------
    LoadError
        Si el path es malformado, el módulo no se puede importar, el
        atributo no existe, o no es callable.
    """
    if ":" not in dotted_path:
        raise LoadError(
            f"Invalid callable path {dotted_path!r} — expected 'module.path:function_name'"
        )

    module_path, attr_name = dotted_path.rsplit(":", 1)

    try:
        module = importlib.import_module(module_path)
    except ImportError as exc:
        raise LoadError(
            f"Cannot import module {module_path!r} from path {dotted_path!r}: {exc}"
        ) from exc

    try:
        obj = getattr(module, attr_name)
    except AttributeError as exc:
        raise LoadError(
            f"Module {module_path!r} has no attribute {attr_name!r}"
        ) from exc

    if not callable(obj):
        raise LoadError(
            f"{dotted_path!r} resolved to {type(obj).__name__}, not a callable"
        )

    return obj


def validate_factory_signature(fn: Callable[..., Any], *, min_params: int = 2) -> None:
    """Fail-fast check que *fn* acepta al menos *min_params* parámetros.

    Es un guard ligero — el cumplimiento completo del Protocol se valida
    duck-typed en runtime. Detectar firmas obviamente erradas en boot
    evita errores crípticos en la primera request.

    Raises
    ------
    LoadError
        Si la función tiene menos parámetros positional-or-keyword que esperado.
    """
    sig = inspect.signature(fn)
    positional_kinds = {
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    }
    has_var_positional = any(
        p.kind == inspect.Parameter.VAR_POSITIONAL for p in sig.parameters.values()
    )
    if has_var_positional:
        return  # *args — no se puede contar de forma significativa

    count = sum(1 for p in sig.parameters.values() if p.kind in positional_kinds)
    if count < min_params:
        raise LoadError(
            f"{fn.__qualname__} accepts {count} positional parameter(s), "
            f"but at least {min_params} are required (request, current_user, ...)"
        )
