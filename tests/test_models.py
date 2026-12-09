import pytest
from pydantic import ValidationError

from models import (
    DIALOG_XP,
    MINIBOSS_XP,
    XP_PER_LEVEL,
    Character,
    Choice,
    DialogBlock,
    Miniboss,
    KnownSkill,
    MultipleChoiceGame,
    PlayerProfile,
    SkillGap,
    ProgressionError,
    Questline,
    Session,
    TeachingDialog,
    World,
    Zone,
    npc_visit,
    parse_skill_list,
    people_in,
    portrait_url,
    fallback_gaps,
    gap_groups,
    next_road_step,
    quest_log,
    quest_step,
)


def _game() -> MultipleChoiceGame:
    return MultipleChoiceGame(
        id="game-state",
        prompt="Which hook stores state?",
        choices=[
            Choice(id="choice-state", text="useState"),
            Choice(id="choice-memo", text="useMemo"),
        ],
        correct_choice_id="choice-state",
        explanation="useState keeps a value across renders.",
    )


def _questline() -> Questline:
    return Questline(
        id="quest-state",
        title="useState",
        summary="Hold a value across renders.",
        dialogs=[
            TeachingDialog(
                id="dialog-what",
                npc_name="Ada",
                paragraphs=["State is the memory between renders."],
            ),
            TeachingDialog(
                id="dialog-how",
                npc_name="Ada",
                paragraphs=["Call the hook at the top of the component."],
                familiarity_anchor="Like a variable that must be declared up front.",
            ),
        ],
        miniboss=Miniboss(
            id="boss-state",
            name="State Warden",
            intro="Show what you kept.",
            games=[_game()],
        ),
    )


def _world() -> World:
    return World(
        title="React",
        zones=[
            Zone(
                id="zone-state",
                name="State",
                description="Values that change.",
                min_level=1,
                max_level=4,
                questlines=[_questline()],
            )
        ],
    )


def _session() -> Session:
    return Session(
        profile=PlayerProfile(
            skills=["TypeScript"],
            domain="frontend web",
            goal="learn React",
        ),
        world=_world(),
    )


def test_zone_level_range_rejects_inverted_bounds() -> None:
    with pytest.raises(ValidationError):
        Zone(
            id="zone-bad",
            name="Bad",
            description="Broken range.",
            min_level=5,
            max_level=2,
            questlines=[_questline()],
        )


def test_questline_needs_two_dialogs() -> None:
    quest = _questline()
    with pytest.raises(ValidationError):
        Questline(
            id="quest-short",
            title=quest.title,
            summary=quest.summary,
            dialogs=quest.dialogs[:1],
            miniboss=quest.miniboss,
        )


def test_choice_must_exist() -> None:
    with pytest.raises(ValidationError):
        MultipleChoiceGame(
            id="game-bad",
            prompt="Pick one",
            choices=[
                Choice(id="only", text="Only"),
                Choice(id="other", text="Other"),
            ],
            correct_choice_id="missing",
            explanation="No.",
        )


def test_world_round_trip_keeps_game_kind() -> None:
    restored = World.model_validate_json(_world().model_dump_json())
    miniboss = restored.zones[0].questlines[0].miniboss
    assert miniboss is not None
    game = miniboss.games[0]
    assert isinstance(game, MultipleChoiceGame)
    assert game.kind == "multiple_choice"


def test_duplicate_ids_are_rejected() -> None:
    quest = _questline()
    with pytest.raises(ValidationError):
        World(
            title="Clash",
            zones=[
                Zone(
                    id="quest-state",
                    name="Same id as the quest",
                    description="Ids collided.",
                    min_level=1,
                    max_level=2,
                    questlines=[quest],
                )
            ],
        )


def test_blank_familiarity_anchor_is_dropped() -> None:
    dialog = TeachingDialog(
        id="dialog-anchor",
        npc_name="Ada",
        paragraphs=["A paragraph."],
        familiarity_anchor="   ",
    )
    assert dialog.familiarity_anchor is None


def test_a_fenced_paragraph_is_a_code_block() -> None:
    dialog = TeachingDialog.model_validate(
        {
            "id": "dialog-code",
            "npc_name": "Ada",
            "paragraphs": [
                "State is the memory between renders.",
                "```tsx\nconst [n, setN] = useState(0);\n```",
                {"text": "\n    count := 1\n", "language": " Go "},
            ],
        }
    )

    assert dialog.paragraphs[0].language == ""
    assert dialog.paragraphs[1].language == "tsx"
    assert dialog.paragraphs[1].text == "const [n, setN] = useState(0);"
    assert dialog.paragraphs[2].language == "go"
    assert dialog.paragraphs[2].text == "count := 1"
    assert TeachingDialog.model_validate_json(dialog.model_dump_json()) == dialog


def test_a_preview_uses_the_sentence_not_the_code() -> None:
    dialog = TeachingDialog(
        id="dialog-lead",
        npc_name="Ada",
        paragraphs=[
            DialogBlock(language="py", text="\tdef ping():\n\t\treturn 1\n"),
            "Then read it back.",
        ],
    )

    assert dialog.paragraphs[0].text == "def ping():\n    return 1"
    assert dialog.lead() == "Then read it back."


def test_a_language_tag_must_be_short() -> None:
    with pytest.raises(ValidationError, match="short tag"):
        DialogBlock(language="not a language!", text="x = 1")


def test_a_blank_code_block_is_rejected() -> None:
    with pytest.raises(ValidationError, match="blank"):
        DialogBlock(language="py", text="\n\n")


def test_reading_waits_until_the_quest_is_accepted() -> None:
    session = _session()
    with pytest.raises(ProgressionError, match="Accept this quest"):
        session.complete_dialog("dialog-what")
    assert session.accept_quest("quest-state") is True
    assert session.accept_quest("quest-state") is False
    assert quest_log(session)[0].status == "in_progress"
    assert session.complete_dialog("dialog-what") is True


def test_dialog_xp_is_granted_once_and_levels() -> None:
    session = _session()
    session.progress.xp = XP_PER_LEVEL - DIALOG_XP
    session.accept_quest("quest-state")
    assert session.complete_dialog("dialog-what") is True
    assert session.progress.xp == XP_PER_LEVEL
    assert session.progress.level == 2
    assert session.complete_dialog("dialog-what") is False
    assert session.progress.xp == XP_PER_LEVEL


def test_miniboss_waits_for_dialogs() -> None:
    session = _session()
    with pytest.raises(ProgressionError):
        session.complete_miniboss("boss-state")
    session.accept_quest("quest-state")
    session.complete_dialog("dialog-what")
    session.complete_dialog("dialog-how")
    assert session.complete_miniboss("boss-state") is True


def test_npc_visit_offers_quests_and_keeps_unread_lessons() -> None:
    session = _session()
    zone = session.world.zones[0]  # type: ignore[union-attr]
    zone.people = ["Ada", "Bea"]
    zone.questlines.append(
        Questline(
            id="quest-hooks",
            title="Custom Hooks",
            summary="Reuse logic.",
            speakers=["Ada"],
        )
    )

    assert people_in(zone) == ["Ada", "Bea"]
    assert npc_visit(zone, "Nobody", session.progress) is None

    idle = npc_visit(zone, "Bea", session.progress)
    assert idle is not None
    assert idle.quests == ()
    assert idle.topics == ()
    assert "nothing to teach" in idle.greeting

    visit = npc_visit(zone, "Ada", session.progress)
    assert visit is not None
    assert [offer.status for offer in visit.quests] == ["available", "named"]
    assert visit.quests[0].xp == DIALOG_XP * 2 + MINIBOSS_XP
    assert visit.quests[0].beat == 0
    assert visit.quests[0].beats == 3
    assert visit.quests[1].xp == 0
    assert visit.topics == ()
    assert visit.role == "useState"
    assert visit.greeting == "Hold a value across renders."
    assert quest_step(zone.questlines[0], session.progress).kind == "dialog"
    assert quest_step(zone.questlines[0], session.progress).index == 0
    assert quest_step(zone.questlines[1], session.progress).kind == "questline"

    session.accept_quest("quest-state")
    session.complete_dialog("dialog-what")
    started = npc_visit(zone, "Ada", session.progress)
    assert started is not None
    assert [offer.title for offer in started.quests] == ["Custom Hooks"]
    assert started.topics == ()
    assert [lesson.state for lesson in started.lessons] == ["read", "ready"]
    assert started.lessons[0].preview == "State is the memory between renders."
    assert "Like a variable" not in started.lessons[0].preview
    assert quest_step(zone.questlines[0], session.progress).index == 1

    session.complete_dialog("dialog-how")
    session.complete_miniboss("boss-state")
    done = npc_visit(zone, "Ada", session.progress)
    assert done is not None
    assert [offer.title for offer in done.quests] == ["Custom Hooks"]
    assert [lesson.state for lesson in done.lessons] == ["read", "read"]
    assert done.topics == ()
    assert quest_step(zone.questlines[0], session.progress).kind == "questline"
    assert session.progress.xp == DIALOG_XP * 2 + MINIBOSS_XP
    assert "quest-state" in session.progress.completed_questline_ids
    assert session.complete_miniboss("boss-state") is False


def test_zone_entry_uses_the_level_range() -> None:
    zone = _world().zones[0]
    assert zone.allows(1)
    assert zone.allows(4)
    assert not zone.allows(5)


def test_encounters_offer_one_open_quest_per_person() -> None:
    session = _session()
    zone = session.world.zones[0]  # type: ignore[union-attr]
    zone.people = ["Ada", "Bea", "Cal"]
    zone.questlines[0].speakers = ["Ada"]
    zone.questlines.append(
        Questline(
            id="quest-effect",
            title="useEffect",
            summary="Run something after render.",
            speakers=["Ada", "Bea"],
        )
    )

    offers = session.encounters(zone.id)
    assert [item.person for item in offers] == ["Ada", "Bea", "Cal"]
    assert [(point.questline_id, point.status) for point in offers[0].talks] == [
        ("quest-state", "quest"),
        ("quest-effect", "quest"),
    ]
    assert offers[0].talks[0].label == "useState"
    assert offers[0].talks[0].blurb == "Hold a value across renders."
    assert offers[1].talks == ()
    assert offers[2].talks == ()

    session.accept_quest("quest-state")
    session.complete_dialog("dialog-what")
    underway = session.encounters(zone.id)
    assert underway[0].person == "Ada"
    assert [
        (point.kind, point.questline_id, point.status) for point in underway[0].talks
    ] == [
        ("talk", "quest-state", "in_progress"),
        ("quest", "quest-effect", "quest"),
    ]
    assert underway[0].talks[0].blurb == "Call the hook at the top of the component."

    session.complete_dialog("dialog-how")
    ada = next(item for item in session.encounters(zone.id) if item.person == "Ada")
    assert [(point.kind, point.questline_id) for point in ada.talks] == [
        ("quest", "quest-effect"),
        ("talk", "quest-state"),
    ]

    session.complete_miniboss("boss-state")
    after = session.encounters(zone.id)
    ada = next(item for item in after if item.person == "Ada")
    assert [(point.kind, point.questline_id, point.status) for point in ada.talks] == [
        ("quest", "quest-effect", "quest"),
        ("talk", "quest-state", "replay"),
    ]
    assert [item.person for item in after] == ["Ada", "Bea", "Cal"]


def test_a_quest_stays_with_its_giver_and_lessons_with_the_speaker() -> None:
    session = _session()
    zone = session.world.zones[0]  # type: ignore[union-attr]
    zone.people = ["Ada", "Bea"]
    quest = zone.questlines[0]
    quest.speakers = ["Ada", "Bea"]
    quest.dialogs[1].npc_name = "Bea"

    ada = next(item for item in session.encounters(zone.id) if item.person == "Ada")
    bea = next(item for item in session.encounters(zone.id) if item.person == "Bea")
    assert [(point.kind, point.label) for point in ada.talks] == [("quest", "useState")]
    assert bea.talks == ()

    before = npc_visit(zone, "Bea", session.progress)
    assert before is not None
    assert before.quests == ()
    assert before.lessons == ()
    assert "nothing to teach" in before.greeting

    session.accept_quest("quest-state")
    accepted = npc_visit(zone, "Bea", session.progress)
    assert accepted is not None
    assert accepted.lessons[0].state == "locked"
    assert accepted.lessons[0].index == 1
    session.complete_dialog("dialog-what")
    bea = next(item for item in session.encounters(zone.id) if item.person == "Bea")
    assert bea.talks[0].status == "in_progress"
    assert bea.talks[0].blurb == "Call the hook at the top of the component."
    ready = npc_visit(zone, "Bea", session.progress)
    assert ready is not None
    assert ready.quests == ()
    assert ready.lessons[0].state == "ready"
    assert ready.topics == ()
    giver = npc_visit(zone, "Ada", session.progress)
    assert giver is not None
    assert giver.quests == ()
    assert [lesson.state for lesson in giver.lessons] == ["read"]

    session.complete_dialog("dialog-how")
    done = npc_visit(zone, "Bea", session.progress)
    assert done is not None
    assert done.lessons[0].state == "read"
    assert done.topics == ()

    quest.dialogs[0].npc_name = "Bea"
    quest.dialogs[1].npc_name = "Ada"
    session.progress.completed_dialog_ids = ["dialog-what"]
    bea = next(item for item in session.encounters(zone.id) if item.person == "Bea")
    assert bea.talks[0].status == "replay"
    still = npc_visit(zone, "Ada", session.progress)
    assert still is not None
    assert still.quests == ()
    assert still.lessons[0].state == "ready"
    ada = next(item for item in session.encounters(zone.id) if item.person == "Ada")
    assert [point.kind for point in ada.talks] == ["talk"]


def test_portrait_comes_from_the_name_url() -> None:
    session = _session()
    character = Character.model_validate(
        {
            "id": "ada",
            "name": "Ada",
            "session": session.model_dump(),
            "avatar": "data:image/png;base64,aaaa",
        }
    )
    assert character.portrait() == portrait_url("Ada")
    assert "avatar" not in character.model_dump()


def test_stored_level_follows_xp() -> None:
    session = Session.model_validate(
        {
            "profile": {
                "skills": ["Go"],
                "domain": "services",
                "goal": "learn Rust",
            },
            "progress": {"level": 1, "xp": XP_PER_LEVEL},
        }
    )
    assert session.progress.level == 2


def test_parse_skill_list_trims_and_drops_blanks() -> None:
    assert parse_skill_list(" TypeScript, , React ") == ["TypeScript", "React"]


def test_quest_log_tracks_beats_xp_and_a_shut_zone() -> None:
    session = _session()
    assert session.world is not None
    session.world.zones.append(
        Zone(
            id="zone-effects",
            name="Effects",
            description="Work after render.",
            min_level=1,
            max_level=4,
            questlines=[
                Questline(
                    id="quest-effect",
                    title="useEffect",
                    summary="Run after render.",
                    speakers=["Bea"],
                )
            ],
        )
    )
    session.accept_quest("quest-state")
    session.complete_dialog("dialog-what")

    log = quest_log(session)

    assert [(record.questline_id, record.status) for record in log] == [
        ("quest-state", "in_progress"),
        ("quest-effect", "named"),
    ]
    started = log[0]
    assert started.beat == 1
    assert started.beats == 3
    assert started.earned_xp == DIALOG_XP
    assert started.remaining_xp == DIALOG_XP + MINIBOSS_XP
    assert started.closed is None
    assert started.speakers == ("Ada",)
    assert log[1].earned_xp == 0
    assert log[1].beats == 0
    assert log[1].closed == "Finish State to open Effects."

    session.complete_dialog("dialog-how")
    session.complete_miniboss("boss-state")
    cleared = quest_log(session)[0]
    assert cleared.status == "cleared"
    assert cleared.earned_xp == DIALOG_XP * 2 + MINIBOSS_XP
    assert cleared.remaining_xp == 0
    assert quest_log(session)[1].closed is None


def test_an_old_zone_loads_with_no_skill() -> None:
    raw = _world().model_dump()
    del raw["zones"][0]["skill"]
    assert World.model_validate(raw).zones[0].skill == ""
    raw["zones"][0]["skill"] = None
    assert World.model_validate(raw).zones[0].skill == ""
    raw["zones"][0]["skill"] = "  Hooks  "
    assert World.model_validate(raw).zones[0].skill == "Hooks"


def test_next_road_step_uses_the_skill_then_the_place() -> None:
    session = _session()
    world = session.world
    assert world is not None
    world.zones[0].skill = "Hooks"
    world.zones.append(
        Zone(
            id="zone-effects",
            name="Effects",
            description="Work after render.",
            min_level=1,
            max_level=4,
            questlines=[
                Questline(
                    id="quest-effect",
                    title="useEffect",
                    summary="Run after render.",
                    speakers=["Bea"],
                )
            ],
        )
    )
    assert next_road_step(world, session.progress) == "Next: Hooks"
    session.progress.completed_questline_ids.append(world.zones[0].questlines[0].id)
    assert next_road_step(world, session.progress) == "Next: Effects"
    session.progress.completed_questline_ids.append("quest-effect")
    assert next_road_step(world, session.progress) == "The road is finished."


def test_a_cleared_zone_stays_open_when_an_earlier_zone_was_replaced() -> None:
    def zone(
        zone_id: str,
        name: str,
        quest_id: str,
        *,
        min_level: int = 1,
        max_level: int = 9,
    ) -> Zone:
        return Zone(
            id=zone_id,
            name=name,
            skill=name,
            description="A place.",
            min_level=min_level,
            max_level=max_level,
            questlines=[
                Questline(
                    id=quest_id, title=name, summary="One idea.", speakers=["Mira"]
                )
            ],
        )

    session = Session(
        profile=PlayerProfile(skills=["Python"], domain="web", goal="learn React"),
        world=World(
            title="Road",
            zones=[
                zone("zone-a", "Hooks", "quest-a"),
                zone("zone-b", "Effects", "quest-b"),
                zone("zone-c", "State", "quest-c"),
                zone("zone-high", "Routing", "quest-high", min_level=5, max_level=7),
            ],
        ),
    )
    session.progress.completed_questline_ids = ["quest-b"]
    assert session.closed_reason("zone-a") is None
    assert session.closed_reason("zone-b") is None
    assert session.closed_reason("zone-c") is None
    assert session.closed_reason("zone-high") == "Finish State to open Routing."
    session.progress.completed_questline_ids.append("quest-high")
    assert session.closed_reason("zone-high") == "Routing is outside your level."


def test_an_overleveled_zone_stays_open() -> None:
    session = _session()
    world = session.world
    assert world is not None
    early = world.zones[0]
    early.max_level = 2
    world.zones.append(
        Zone(
            id="zone-next",
            name="Effects",
            description="Work after render.",
            min_level=3,
            max_level=4,
            questlines=[
                Questline(
                    id="quest-effect",
                    title="useEffect",
                    summary="Run after render.",
                    speakers=["Bea"],
                )
            ],
        )
    )
    world.zones.append(
        Zone(
            id="zone-later",
            name="Routing",
            description="How a page is chosen.",
            min_level=6,
            max_level=7,
            questlines=[
                Questline(
                    id="quest-route",
                    title="Routes",
                    summary="Match a path.",
                    speakers=["Cal"],
                )
            ],
        )
    )
    session.progress.xp = 400
    session.progress.level = 5
    session.progress.completed_questline_ids = [early.questlines[0].id, "quest-effect"]

    assert session.closed_reason(early.id) is None
    assert session.closed_reason("zone-next") is None
    assert session.closed_reason("zone-later") == "Routing is outside your level."

    session.progress.completed_questline_ids = []
    assert session.closed_reason(early.id) is None
    assert session.closed_reason("zone-next") == "Finish State to open Effects."


def test_legacy_skills_match_the_graph_and_fill_experience() -> None:
    profile = PlayerProfile.model_validate(
        {
            "skills": [" python ", "Flet"],
            "domain": "web APIs",
            "goal": "learn Go",
        }
    )
    assert profile.experience == "Not recorded"
    assert profile.skill_names() == ["python", "Flet"]
    assert profile.skills[0].skill_id == 75
    assert profile.skills[0].level == "working"
    assert profile.skills[1].skill_id is None
    assert profile.skills[1].level == "working"


def test_a_level_is_one_of_three_and_cycles() -> None:
    skill = KnownSkill(name="TypeScript", level="learning")
    assert skill.skill_id == 26
    assert skill.cycled().level == "working"
    assert skill.cycled().cycled().level == "strong"
    assert skill.cycled().cycled().cycled().level == "learning"
    assert skill.cycled().skill_id == 26
    bad = "expert"
    with pytest.raises(ValidationError):
        KnownSkill(name="TypeScript", level=bad)  # type: ignore[arg-type]


def test_experience_is_kept_and_blank_is_rejected() -> None:
    kept = PlayerProfile(
        skills=[KnownSkill(name="Python", level="strong")],
        domain="web APIs",
        experience=" three years ",
        goal="a project: billing",
    )
    assert kept.experience == "three years"
    assert kept.skills[0].level == "strong"
    assert kept.skills[0].skill_id == 75
    again = PlayerProfile.model_validate(kept.model_dump())
    assert again.skill_names() == ["Python"]
    assert again.skills[0].level == "strong"
    assert again.skills[0].skill_id == 75
    assert again.experience == "three years"
    with pytest.raises(ValidationError):
        PlayerProfile(
            skills=["Python"],
            domain="web APIs",
            experience="   ",
            goal="learn Go",
        )


def test_a_gap_keeps_a_graph_id_and_an_old_profile_has_none() -> None:
    matched = SkillGap(name=" fastapi ")
    assert matched.name == "fastapi"
    assert matched.skill_id == 430
    custom = SkillGap(name="Bridgeborn")
    assert custom.skill_id is None
    legacy = PlayerProfile.model_validate(
        {"skills": ["Python"], "domain": "web APIs", "goal": "learn Go"}
    )
    assert legacy.gaps == []
    assert PlayerProfile.model_validate(legacy.model_dump()).gaps == []


def test_gap_groups_share_a_category_and_keep_the_players_order() -> None:
    groups = gap_groups(
        [
            SkillGap(name=name)
            for name in ("FastAPI", "React.js", "Django", "Flet", "Git")
        ]
    )
    assert [(name, [gap.name for gap in grouped]) for name, grouped in groups] == [
        ("Python", ["FastAPI", "Django"]),
        ("JavaScript", ["React.js"]),
        ("Other skills", ["Flet", "Git"]),
    ]


def test_fallback_gaps_follow_the_goal_then_known_skills() -> None:
    by_goal = PlayerProfile(
        skills=["Git"], domain="tools", experience="a year", goal=" python "
    )
    assert [gap.name for gap in fallback_gaps(by_goal)] == [
        "FastAPI",
        "Django",
        "Pandas",
        "NumPy",
        "Flask",
        "LangChain",
    ]
    leaf = PlayerProfile(
        skills=["Git"], domain="tools", experience="a year", goal="FastAPI"
    )
    assert fallback_gaps(leaf) == []
    known = PlayerProfile(
        skills=[
            KnownSkill(name="Python", level="working"),
            KnownSkill(name="FastAPI", level="learning"),
        ],
        domain="web APIs",
        experience="a year",
        goal="a billing project",
    )
    assert [gap.name for gap in fallback_gaps(known)] == [
        "Django",
        "Pandas",
        "NumPy",
        "Flask",
        "LangChain",
    ]
    custom_only = PlayerProfile(
        skills=["Flet"], domain="apps", experience="a year", goal="ship a game"
    )
    assert fallback_gaps(custom_only) == []
