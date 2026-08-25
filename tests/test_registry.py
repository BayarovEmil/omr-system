from __future__ import annotations

import pytest

from omr.registry import Registry


def test_register_and_get() -> None:
    reg: Registry[int] = Registry("widget")

    @reg.register("thing")
    def _make_thing() -> int:
        return 1

    assert reg.get("thing") is _make_thing
    assert "thing" in reg
    assert reg.names() == ["thing"]


def test_duplicate_registration_raises() -> None:
    reg: Registry[int] = Registry("widget")
    reg.register("thing")(object())
    with pytest.raises(ValueError, match="already registered"):
        reg.register("thing")(object())


def test_unknown_name_raises_with_available_listed() -> None:
    reg: Registry[int] = Registry("widget")
    reg.register("alpha")(object())
    reg.register("beta")(object())
    with pytest.raises(KeyError, match="alpha, beta"):
        reg.get("gamma")


def test_contains_and_names_reflect_registrations() -> None:
    reg: Registry[int] = Registry("widget")
    assert reg.names() == []
    assert "alpha" not in reg
    reg.register("alpha")(object())
    reg.register("beta")(object())
    assert "alpha" in reg
    assert reg.names() == ["alpha", "beta"]
