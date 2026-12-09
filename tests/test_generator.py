import asyncio
import json
import logging

import pytest

from generator import (
    ZONE_CASTS,
    ForgeWork,
    GenerationError,
    QuestStub,
    WorldOutline,
    WrittenQuest,
    ZoneStub,
    _strict_schema,
    forge_step_label,
    forge_world,
    generate_concepts,
    generate_outline,
    generate_quest,
    generate_world,
    generate_zone_quests,
    map_outline,
    propose_gaps,
    rename_zone,
)
from models import KnownSkill, PlayerProfile, Questline, SkillGap, Zone


def _profile() -> PlayerProfile:
    return PlayerProfile(skills=["Python"], domain="web APIs", goal="learn Go")


def _gaps(*names: str) -> list[SkillGap]:
    return [SkillGap(name=name) for name in names]


ROAD = ("Hooks", "State", "Effects", "Routing")


def test_generate_requires_a_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    with pytest.raises(GenerationError, match="XAI_API_KEY"):
        asyncio.run(generate_world(_profile()))


def test_concepts_are_the_chosen_gaps_and_do_not_call_the_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        raise AssertionError(body)

    monkeypatch.setattr("generator._post", post)
    profile = _profile()
    profile.gaps = _gaps(*ROAD)
    concepts = asyncio.run(generate_concepts(profile))

    assert concepts == [list(ROAD)]
    assert (
        forge_step_label(profile, 0)
        == "Carry 4 skills across 1 zone: " + ", ".join(ROAD)
    )
    assert "concept" not in forge_step_label(profile, 0).casefold()
    assert forge_step_label(_profile(), 0) == "Carry the chosen skills"


def test_concepts_group_by_category_and_reject_an_empty_road(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        raise AssertionError(body)

    monkeypatch.setattr("generator._post", post)
    profile = _profile()
    profile.gaps = _gaps("FastAPI", "React.js", "Django", "Flet")
    concepts = asyncio.run(generate_concepts(profile))
    assert concepts == [["FastAPI", "Django"], ["React.js"], ["Flet"]]

    profile.gaps = []
    with pytest.raises(GenerationError, match="at least one skill"):
        asyncio.run(generate_concepts(profile))


def test_a_bad_first_answer_is_retried_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"count": 0}

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        calls["count"] += 1
        if calls["count"] == 1:
            return {"output": [{"content": [{"text": "not json"}]}]}
        return _answer(_outline_payload())

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    outline = asyncio.run(generate_outline(_profile(), list(ROAD)))

    assert calls["count"] == 2
    assert len(outline.zones) == 4


@pytest.mark.parametrize(
    ("payload", "match"),
    [
        ({"output": []}, "did not generate"),
        ({"output": [{"content": [{"text": "   "}]}]}, "did not generate"),
        (
            {"status": "incomplete", "output": [{"content": [{"text": ""}]}]},
            "stopped before",
        ),
        ({"status": "failed", "output": []}, "failed and did not"),
        (
            {
                "output": [
                    {
                        "content": [
                            {
                                "type": "refusal",
                                "refusal": "cannot help with that request",
                            }
                        ]
                    }
                ]
            },
            "refused to generate",
        ),
    ],
)
def test_an_empty_generation_is_an_error(
    monkeypatch: pytest.MonkeyPatch, payload: dict[str, object], match: str
) -> None:
    calls = {"count": 0}

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        calls["count"] += 1
        return payload

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    with pytest.raises(GenerationError, match=match) as caught:
        asyncio.run(generate_outline(_profile(), ["Hooks"]))

    assert calls["count"] == 2
    assert "secret-value" not in str(caught.value)
    assert "cannot help with that request" not in str(caught.value)


def test_a_usable_answer_is_kept_when_the_status_is_incomplete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        payload = _answer(_outline_payload(1))
        payload["status"] = "incomplete"
        payload["output"].insert(0, {"type": "reasoning", "content": []})  # type: ignore[union-attr]
        return payload

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    outline = asyncio.run(generate_outline(_profile(), ["Hooks"]))

    assert outline.title == "The crossing"
    assert len(outline.zones) == 1


def test_output_text_is_the_answer_when_the_message_is_blank(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        return {
            "output": [{"type": "message", "content": [{"text": ""}]}],
            "output_text": json.dumps(_outline_payload(1)),
        }

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    outline = asyncio.run(generate_outline(_profile(), ["Hooks"]))

    assert len(outline.zones) == 1


def test_an_empty_gap_list_is_retried_once(monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {"count": 0}

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        calls["count"] += 1
        return _answer({"skill_ids": []})

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    profile = PlayerProfile(
        skills=[KnownSkill(name="Python", level="strong")],
        domain="web APIs",
        experience="three years",
        goal="ship APIs",
    )
    with pytest.raises(GenerationError, match="did not propose") as caught:
        asyncio.run(propose_gaps(profile))

    assert calls["count"] == 2
    assert "secret-value" not in str(caught.value)


def test_two_bad_answers_stop_without_a_stand_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        return {"output": [{"content": [{"text": '{"concepts": []} '}]}]}

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    profile = _profile()
    profile.gaps = _gaps(*ROAD)
    with pytest.raises(GenerationError, match="cannot use") as caught:
        asyncio.run(generate_world(profile))
    assert "secret-value" not in str(caught.value)


def test_outline_and_quest_keep_the_forged_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    captured: dict[str, object] = {}

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        text = body["text"]
        assert isinstance(text, dict)
        name = text["format"]["name"]
        if name == "world_outline":
            return _answer(_outline_payload())
        captured["quest"] = body
        return _answer(_quest_payload())

    monkeypatch.setattr("generator._post", post)
    outline = asyncio.run(
        generate_outline(_profile(), ["hooks", "state", "effects", "routing"])
    )
    assert len(outline.zones) == 4
    zone = Zone(
        id="zone-1",
        name="The archive",
        description="A room of ledgers.",
        min_level=1,
        max_level=2,
        people=list(ZONE_CASTS[0]),
        questlines=[
            Questline(
                id="q-1", title="Old title", summary="Named already.", speakers=["Mira"]
            )
        ],
    )
    written = asyncio.run(generate_quest(_profile(), zone, zone.questlines[0]))

    assert written.id == "q-1"
    assert written.title == "Old title"
    assert written.speakers == ["Mira"]
    assert written.written() is True
    assert written.dialogs[0].npc_name == "Mira"
    assert written.dialogs[0].id.startswith("q-1-")
    assert written.miniboss is not None
    assert written.miniboss.games[0].kind == "multiple_choice"
    assert written.dialogs[0].paragraphs[0].language == ""
    assert written.dialogs[0].lead() == "Hooks remember a value between renders."
    code = written.dialogs[1].paragraphs[1]
    assert code.language == "tsx"
    assert code.text == "const [n, setN] = useState(0);"
    quest_body = captured["quest"]
    assert isinstance(quest_body, dict)
    assert "code block" in quest_body["instructions"]


def test_generation_logs_steps_and_keeps_the_key_out(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    captured: dict[str, object] = {}

    def post(key: str, body: dict[str, object]) -> dict[str, object]:
        text = body["text"]
        assert isinstance(text, dict)
        name = text["format"]["name"]
        if name == "concepts":
            raise AssertionError("the forge must not ask for concept names")
        if name == "world_outline":
            captured["input"] = body["input"]
            return _answer(_outline_payload(1))
        if name == "quest":
            captured["quest"] = body
            return _answer(_quest_payload())
        raise GenerationError(f"refused {key}")

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    caplog.set_level(logging.DEBUG, logger="bridgeborn.generator")
    profile = _profile()
    profile.gaps = _gaps(*ROAD)

    world = asyncio.run(generate_world(profile))

    assert world.title == "The crossing"
    assert [zone.skills for zone in world.zones] == [list(ROAD)]
    assert [zone.skill for zone in world.zones] == ["Hooks"]
    assert [zone.name for zone in world.zones] == ["Zone 0"]
    assert world.zones[0].questlines[0].written() is True
    prompt = captured["input"]
    assert isinstance(prompt, str)
    assert "Zones, in order:\n1. Hooks, State, Effects, Routing" in prompt
    text = caplog.text
    assert "secret-value" not in text
    assert "forge step 1" in text
    assert "carrying skills: Hooks, State, Effects, Routing" in text
    assert "named concepts" not in text
    assert "grok concepts" not in text
    assert "named world 'The crossing'" in text
    assert "forge step 4" in text
    assert "writing 1 opening quests" in text
    assert "forge mapped 'The crossing': 1 zones, 1 quests" in text
    assert "grok world_outline attempt 1 ok" in text


def test_forge_writes_only_the_opening_quests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = {"quest": 0}

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        text = body["text"]
        assert isinstance(text, dict)
        name = text["format"]["name"]
        if name == "world_outline":
            return _answer(_outline_payload(2))
        if name == "quest":
            calls["quest"] += 1
            return _answer(_quest_payload())
        raise AssertionError(name)

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    profile = _profile()
    profile.gaps = _gaps("FastAPI", "React.js")

    world = asyncio.run(generate_world(profile))

    assert calls["quest"] == 1
    assert world.zones[0].questlines[0].written() is True
    assert world.zones[1].questlines[0].written() is False


def test_a_failed_opening_quest_stops_the_forge(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        text = body["text"]
        assert isinstance(text, dict)
        name = text["format"]["name"]
        if name == "world_outline":
            return _answer(_outline_payload(1))
        raise GenerationError("Grok did not answer.")

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    profile = _profile()
    profile.gaps = _gaps(*ROAD)

    with pytest.raises(GenerationError, match="did not answer"):
        asyncio.run(generate_world(profile))


def test_a_retry_writes_only_the_opening_quest_that_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counts = {"outline": 0, "first": 0, "second": 0}

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        text = body["text"]
        assert isinstance(text, dict)
        name = text["format"]["name"]
        prompt = body["input"]
        assert isinstance(prompt, str)
        if name == "world_outline":
            counts["outline"] += 1
            return _answer(_two_opening_quests())
        if name == "quest":
            if "Second lesson" in prompt:
                counts["second"] += 1
                if counts["second"] < 3:
                    raise GenerationError("Grok did not answer.")
                return _answer(_quest_payload())
            counts["first"] += 1
            return _answer(_quest_payload())
        raise AssertionError(name)

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    profile = _profile()
    profile.gaps = _gaps("Hooks")
    work = ForgeWork()
    steps: list[int] = []

    async def on_step(index: int) -> None:
        steps.append(index)

    with pytest.raises(GenerationError, match="did not answer"):
        asyncio.run(forge_world(profile, on_step, work))

    assert steps == [0, 1, 2, 3]
    assert counts == {"outline": 1, "first": 1, "second": 2}
    assert work.world is not None
    assert work.world.title == "The crossing"
    assert work.world.zones[0].questlines[0].written() is True
    assert work.world.zones[0].questlines[1].written() is False

    steps.clear()
    world = asyncio.run(forge_world(profile, on_step, work))

    assert steps == [3]
    assert counts == {"outline": 1, "first": 1, "second": 3}
    assert [quest.written() for quest in world.zones[0].questlines] == [True, True]


def test_a_world_that_cannot_be_seated_is_named_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    counts = {"outline": 0, "quest": 0}

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        text = body["text"]
        assert isinstance(text, dict)
        name = text["format"]["name"]
        if name == "world_outline":
            counts["outline"] += 1
            payload = _outline_payload(1)
            if counts["outline"] == 1:
                zones = payload["zones"]
                assert isinstance(zones, list)
                zone = zones[0]
                assert isinstance(zone, dict)
                quests = zone["questlines"]
                assert isinstance(quests, list)
                quest = quests[0]
                assert isinstance(quest, dict)
                quest["speakers"] = ["Nobody"]
            return _answer(payload)
        if name == "quest":
            counts["quest"] += 1
            return _answer(_quest_payload())
        raise AssertionError(name)

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    profile = _profile()
    profile.gaps = _gaps("Hooks")
    work = ForgeWork()
    steps: list[int] = []

    async def on_step(index: int) -> None:
        steps.append(index)

    with pytest.raises(GenerationError, match="nobody"):
        asyncio.run(forge_world(profile, on_step, work))

    assert steps == [0, 1, 2]
    assert counts == {"outline": 1, "quest": 0}
    assert work.concepts == [["Hooks"]]
    assert work.outline is None
    assert work.world is None
    assert work.resume_at() == 1

    steps.clear()
    world = asyncio.run(forge_world(profile, on_step, work))

    assert steps == [1, 2, 3]
    assert counts == {"outline": 2, "quest": 1}
    assert world.zones[0].people[0] == "Mira"
    assert world.zones[0].questlines[0].written() is True


def _two_opening_quests() -> dict[str, object]:
    return {
        "title": "The crossing",
        "zones": [
            {
                "id": "zone-0",
                "name": "Zone 0",
                "description": "A named zone.",
                "min_level": 1,
                "max_level": 2,
                "questlines": [
                    {
                        "id": "quest-0",
                        "title": "First lesson",
                        "summary": "A named quest.",
                        "speakers": ["Mira"],
                    },
                    {
                        "id": "quest-1",
                        "title": "Second lesson",
                        "summary": "A named quest.",
                        "speakers": ["Mira"],
                    },
                ],
            }
        ],
    }


def test_a_logged_failure_does_not_repeat_the_key(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def post(key: str, body: dict[str, object]) -> dict[str, object]:
        raise GenerationError(f"refused {key}")

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    caplog.set_level(logging.INFO, logger="bridgeborn.generator")

    with pytest.raises(GenerationError, match="usable answer"):
        asyncio.run(generate_outline(_profile(), list(ROAD)))

    assert "secret-value" not in caplog.text
    assert "grok world_outline stopped" in caplog.text


def test_gaps_are_parsed_without_leaking_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def post(key: str, body: dict[str, object]) -> dict[str, object]:
        captured["key"] = key
        captured["body"] = body
        encoded = json.dumps(body)
        assert "secret-value" not in encoded
        assert "Bearer" not in encoded
        return _answer({"skill_ids": [430, 72, 430]})

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    profile = PlayerProfile(
        skills=[
            KnownSkill(name="Python", level="strong"),
            KnownSkill(name="Flet", level="learning"),
        ],
        domain="web APIs",
        experience="three years",
        goal="ship APIs",
    )
    gaps = asyncio.run(propose_gaps(profile))

    assert [(gap.name, gap.skill_id) for gap in gaps] == [
        ("FastAPI", 430),
        ("Jenkins", 72),
    ]
    assert captured["key"] == "secret-value"
    body = captured["body"]
    assert isinstance(body, dict)
    text = body["text"]
    assert isinstance(text, dict)
    assert text["format"]["name"] == "gaps"
    assert text["format"]["strict"] is True
    prompt = body["input"]
    assert isinstance(prompt, str)
    assert "secret-value" not in prompt
    assert "Goal: ship APIs." in prompt
    assert "Python, level strong, id 75" in prompt
    assert "Flet, level learning, not in the graph" in prompt
    assert "430 FastAPI" in prompt
    instructions = body["instructions"]
    assert isinstance(instructions, str)
    assert "level strong" in instructions
    assert body["reasoning"] == {"effort": "low"}


@pytest.mark.parametrize(
    ("skill_ids", "match"),
    [([999999], "not in the graph"), ([75], "already have at strong")],
)
def test_a_bad_gap_is_retried_once(
    monkeypatch: pytest.MonkeyPatch, skill_ids: list[int], match: str
) -> None:
    calls = {"count": 0}

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        calls["count"] += 1
        return _answer({"skill_ids": skill_ids})

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    profile = PlayerProfile(
        skills=[KnownSkill(name="Python", level="strong")],
        domain="web APIs",
        experience="three years",
        goal="ship APIs",
    )
    with pytest.raises(GenerationError, match=match) as caught:
        asyncio.run(propose_gaps(profile))

    assert calls["count"] == 2
    assert "secret-value" not in str(caught.value)


def test_a_key_in_the_error_is_not_repeated(monkeypatch: pytest.MonkeyPatch) -> None:
    def post(key: str, body: dict[str, object]) -> dict[str, object]:
        raise GenerationError(f"refused {key}")

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    with pytest.raises(GenerationError, match="usable answer") as caught:
        asyncio.run(generate_outline(_profile(), list(ROAD)))
    assert "secret-value" not in str(caught.value)


def _answer(payload: dict[str, object]) -> dict[str, object]:
    return {
        "output": [{"content": [{"type": "output_text", "text": json.dumps(payload)}]}]
    }


def _outline_payload(count: int = 4) -> dict[str, object]:
    return {
        "title": "The crossing",
        "zones": [
            {
                "id": f"zone-{index}",
                "name": f"Zone {index}",
                "description": "A named zone.",
                "min_level": index + 1,
                "max_level": index + 2,
                "questlines": [
                    {
                        "id": f"quest-{index}",
                        "title": f"Quest {index}",
                        "summary": "A named quest.",
                        "speakers": [ZONE_CASTS[index][0]],
                    }
                ],
            }
            for index in range(count)
        ],
    }


def _quest_payload() -> dict[str, object]:
    return {
        "dialogs": [
            {
                "id": "listen",
                "npc_name": "Mira",
                "paragraphs": ["Hooks remember a value between renders."],
                "familiarity_anchor": "Like a variable that survives the next event.",
            },
            {
                "id": "try",
                "npc_name": "Mira",
                "paragraphs": [
                    {
                        "text": "A setter replaces the value and asks for a new render.",
                        "language": "",
                    },
                    {
                        "text": "const [n, setN] = useState(0);",
                        "language": "TSX",
                    },
                ],
                "familiarity_anchor": "",
            },
        ],
        "miniboss": {
            "id": "trial",
            "name": "The ledger",
            "intro": "Which call changes what the screen shows?",
            "game": {
                "id": "game",
                "prompt": "What updates the remembered value?",
                "choices": [
                    {"id": "set", "text": "The setter"},
                    {"id": "read", "text": "Reading the value"},
                ],
                "correct_choice_id": "set",
                "explanation": "Reading does not ask for a new render.",
            },
        },
    }


def test_outline_schema_keeps_fields_named_title_and_description() -> None:
    schema = _strict_schema(WorldOutline)

    def check(node: object) -> None:
        if isinstance(node, list):
            for item in node:
                check(item)
            return
        if not isinstance(node, dict):
            return
        properties = node.get("properties")
        required = node.get("required")
        if isinstance(properties, dict) and isinstance(required, list):
            assert required == list(properties)
        for value in node.values():
            check(value)

    check(schema)
    assert "title" in schema["properties"]
    zone = schema["properties"]["zones"]["items"]["properties"]
    assert "description" in zone
    quest = zone["questlines"]["items"]["properties"]
    assert "title" in quest
    dialog = _strict_schema(WrittenQuest)["properties"]["dialogs"]["items"]
    assert "default" not in dialog["properties"]["familiarity_anchor"]
    paragraphs = dialog["properties"]["paragraphs"]
    assert paragraphs["maxItems"] == 6
    block = paragraphs["items"]
    assert set(block["properties"]) == {"text", "language"}
    assert "oneOf" not in block
    assert "anyOf" not in block
    assert "default" not in block["properties"]["language"]


def test_zone_quests_keep_the_cast_and_refuse_strangers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)

    def post(_: str, body: dict[str, object]) -> dict[str, object]:
        text = body["text"]
        assert isinstance(text, dict)
        assert text["format"]["name"] == "zone_quests"
        return _answer(
            {
                "questlines": [
                    {
                        "id": "new",
                        "title": "Ledgers",
                        "summary": "Write one down.",
                        "speakers": ["Mira", "Nobody"],
                    }
                ]
            }
        )

    monkeypatch.setattr("generator._post", post)
    zone = Zone(
        id="zone-1",
        name="The archive",
        description="A room of ledgers.",
        min_level=1,
        max_level=2,
        people=["Mira", "Calder"],
        questlines=[
            Questline(id="q-1", title="Old", summary="Named.", speakers=["Mira"])
        ],
    )
    quests = asyncio.run(generate_zone_quests(_profile(), zone))

    assert len(quests) == 1
    assert quests[0].id == "zone-1-new"
    assert quests[0].title == "Ledgers"
    assert quests[0].speakers == ["Mira"]
    assert quests[0].written() is False


def test_zone_quests_need_someone_on_the_cast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)

    def post(_: str, _body: dict[str, object]) -> dict[str, object]:
        return _answer(
            {
                "questlines": [
                    {
                        "id": "new",
                        "title": "Ledgers",
                        "summary": "Write one down.",
                        "speakers": ["Nobody"],
                    }
                ]
            }
        )

    monkeypatch.setattr("generator._post", post)
    zone = Zone(
        id="zone-1",
        name="The archive",
        description="A room of ledgers.",
        min_level=1,
        max_level=2,
        people=["Mira"],
        questlines=[
            Questline(id="q-1", title="Old", summary="Named.", speakers=["Mira"])
        ],
    )
    with pytest.raises(GenerationError, match="nobody"):
        asyncio.run(generate_zone_quests(_profile(), zone))

    empty = zone.model_copy(update={"people": []})
    with pytest.raises(GenerationError, match="nobody to give"):
        asyncio.run(generate_zone_quests(_profile(), empty))


def test_an_unnamed_quest_is_valid_without_lessons() -> None:
    quest = Questline(id="quest-later", title="Later", summary="Not written yet.")
    assert quest.written() is False


def test_outline_maps_to_four_zones_with_a_fixed_cast() -> None:
    def stub(index: int) -> ZoneStub:
        return ZoneStub(
            id=f"zone-{index}",
            name=f"Zone {index}",
            description="A named zone.",
            min_level=1,
            max_level=2,
            questlines=[
                QuestStub(
                    id=f"quest-{index}",
                    title=f"Quest {index}",
                    summary="A named quest.",
                    speakers=[ZONE_CASTS[index][0], "Nobody"],
                )
            ],
        )

    outline = WorldOutline(
        title="The crossing", zones=[stub(index) for index in range(4)]
    )
    blank = map_outline(outline)
    world = map_outline(outline, list(ROAD))

    assert [zone.skill for zone in blank.zones] == ["", "", "", ""]
    assert len(world.zones) == 4
    assert [zone.skill for zone in world.zones] == list(ROAD)
    assert [zone.name for zone in world.zones] == [f"Zone {index}" for index in range(4)]
    assert world.zones[0].people[0] == "Mira"
    assert len(world.zones[0].people) == 10
    quest = world.zones[0].questlines[0]
    assert quest.speakers == ["Mira"]
    assert quest.written() is False


def test_rename_zone_renames_the_place_and_leaves_the_quests_unwritten(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, object] = {}

    def post(key: str, body: dict[str, object]) -> dict[str, object]:
        captured["body"] = body
        assert "secret-value" not in json.dumps(body)
        return _answer(
            {
                "name": "Context Fen",
                "description": "A quieter marsh.",
                "questlines": [
                    {
                        "id": "hold",
                        "title": "Hold the context",
                        "summary": "One idea.",
                        "speakers": ["Mira", "Nobody"],
                    }
                ],
            }
        )

    monkeypatch.setenv("XAI_API_KEY", "secret-value")
    monkeypatch.setattr("generator._load_env_file", lambda: None)
    monkeypatch.setattr("generator._post", post)
    zone = Zone(
        id="zone-effects",
        name="Old Fen",
        skill="Effects",
        description="The old place.",
        min_level=2,
        max_level=3,
        people=["Mira", "Calder"],
        questlines=[
            Questline(
                id="quest-effects",
                title="Old",
                summary="Named.",
                speakers=["Mira"],
            )
        ],
    )

    fresh = asyncio.run(rename_zone(_profile(), zone, "Context"))

    assert zone.name == "Old Fen"
    assert zone.skill == "Effects"
    assert fresh.id == "zone-effects"
    assert fresh.people == ["Mira", "Calder"]
    assert fresh.min_level == 2
    assert fresh.max_level == 3
    assert fresh.skill == "Context"
    assert fresh.name == "Context Fen"
    assert fresh.description == "A quieter marsh."
    assert len(fresh.questlines) == 1
    quest = fresh.questlines[0]
    assert quest.written() is False
    assert quest.dialogs == []
    assert quest.miniboss is None
    assert quest.speakers == ["Mira"]
    assert quest.id == "zone-effects-hold"
    assert quest.id != "quest-effects"
    body = captured["body"]
    assert isinstance(body, dict)
    assert "Do not write dialogs" in body["instructions"]
    assert "Context" in body["input"]
    text = body["text"]
    assert isinstance(text, dict)
    assert text["format"]["name"] == "renamed_zone"
    schema = json.dumps(text["format"]["schema"])
    assert "dialogs" not in schema
    assert "miniboss" not in schema
