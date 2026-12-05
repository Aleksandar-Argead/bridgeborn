import asyncio

import pytest

from generator import GenerationError, generate_world
from models import PlayerProfile


def _profile() -> PlayerProfile:
    return PlayerProfile(skills=["Python"], domain="web APIs", goal="learn Go")


def test_generate_requires_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    with pytest.raises(GenerationError, match="XAI_API_KEY"):
        asyncio.run(generate_world(_profile()))


def test_generate_does_not_call_out_or_leak_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    with pytest.raises(GenerationError, match="not connected") as caught:
        asyncio.run(generate_world(_profile()))
    assert "secret-value" not in str(caught.value)
