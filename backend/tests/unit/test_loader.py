"""Tests de framework.loader.load_callable + validate_factory_signature."""

import pytest

from framework.loader import LoadError, load_callable, validate_factory_signature


def test_load_callable_resolves_function():
    fn = load_callable("workflows.echo.workflow:create_echo")
    assert callable(fn)
    assert fn.__name__ == "create_echo"


def test_load_callable_invalid_path_raises():
    with pytest.raises(LoadError, match="expected 'module.path:function_name'"):
        load_callable("no_colon_here")


def test_load_callable_missing_module_raises():
    with pytest.raises(LoadError, match="Cannot import module"):
        load_callable("nonexistent.module.path:func")


def test_load_callable_missing_attribute_raises():
    with pytest.raises(LoadError, match="has no attribute"):
        load_callable("workflows.echo.workflow:nonexistent_attr")


def test_load_callable_not_callable_raises(tmp_path, monkeypatch):
    # Crea un módulo con un atributo no callable
    mod_file = tmp_path / "fake_mod.py"
    mod_file.write_text("VALUE = 42\n")
    monkeypatch.syspath_prepend(str(tmp_path))

    with pytest.raises(LoadError, match="not a callable"):
        load_callable("fake_mod:VALUE")


def test_validate_factory_signature_ok():
    def factory(request, current_user, *, ctx=None):
        return None

    validate_factory_signature(factory, min_params=2)  # no raise


def test_validate_factory_signature_too_few():
    def factory(request):  # only 1 positional
        return None

    with pytest.raises(LoadError, match="at least 2 are required"):
        validate_factory_signature(factory, min_params=2)


def test_validate_factory_signature_var_positional_ok():
    def factory(*args, **kwargs):
        return None

    # *args considered "good enough"
    validate_factory_signature(factory, min_params=5)
