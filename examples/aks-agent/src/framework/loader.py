"""Dynamic callable loader — resolves ``"module.path:function"`` strings at startup.

Used by ``AgentProvider`` and ``dependencies`` to load user-provided factories
and auth resolvers without hardcoded imports.
"""

from __future__ import annotations

import importlib
import inspect
from typing import Any, Callable


class LoadError(Exception):
    """Raised when a dotted path cannot be resolved to a callable."""


def load_callable(dotted_path: str) -> Callable[..., Any]:
    """Import and return the callable at *dotted_path*.

    Parameters
    ----------
    dotted_path:
        ``"module.path:attribute"`` — the part before ``:`` is passed to
        ``importlib.import_module``; the part after is ``getattr``'d from the
        resulting module.

    Raises
    ------
    LoadError
        If the path is malformed, the module cannot be imported, the
        attribute doesn't exist, or it isn't callable.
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
    except AttributeError:
        raise LoadError(
            f"Module {module_path!r} has no attribute {attr_name!r}"
        )

    if not callable(obj):
        raise LoadError(
            f"{dotted_path!r} resolved to {type(obj).__name__}, not a callable"
        )

    return obj


def validate_factory_signature(fn: Callable[..., Any], *, min_params: int = 2) -> None:
    """Fail-fast check that *fn* accepts at least *min_params* parameters.

    This is a lightweight guard — full Protocol compliance is duck-typed at
    runtime, but catching obviously wrong signatures early avoids cryptic
    errors on the first request.

    Raises
    ------
    LoadError
        If the function has fewer positional-or-keyword parameters than expected.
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
        return  # *args — can't meaningfully count

    count = sum(1 for p in sig.parameters.values() if p.kind in positional_kinds)
    if count < min_params:
        raise LoadError(
            f"{fn.__qualname__} accepts {count} positional parameter(s), "
            f"but at least {min_params} are required (request, current_user, ...)"
        )
