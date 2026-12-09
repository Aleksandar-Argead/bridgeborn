"""Write quests before the player opens them.

The forge writes level 1 before it returns. This still starts any level-1
quest that was saved unwritten, which is what a renamed zone or quest list
leaves behind. Level 2 starts once four quests are cleared, the same way, and
does not wait for that zone to be enterable. Later quests stay lazy. Opening
a quest joins the write already running instead of starting a second one.

A wave yields once before the first call, so a navigation that is torn down
immediately does not reach the model. Writes for one character run alongside
the screen. Each finished quest is saved on its own.
"""

import asyncio
import logging
from typing import Protocol

from generator import GenerationError, generate_quest
from models import Questline, Roster, Session, Zone

LEVEL_ONE = 1
LEVEL_TWO = 2
# The next band starts once the opening quests are actually being played, so a
# player who stops in the first zone does not pay for the rest.
LEVEL_TWO_AFTER_CLEARS = 4

log = logging.getLogger("bridgeborn.preload")


class PreloadHost(Protocol):
    roster: Roster

    async def commit_quest(
        self, character_id: str, written: Questline, previous: Questline
    ) -> None:
        """Store one written quest, or put the previous one back if saving fails."""

    def refresh_quest(self, character_id: str, quest_id: str) -> None:
        """Rebuild the open quest page when this write starts or finishes."""


def unwritten_at_level(session: Session, level: int) -> list[tuple[Zone, Questline]]:
    """Quests in zones that include `level` and still have no lessons.

    World order. A zone counts when its band contains the level, even if an
    earlier zone is not cleared yet. Writing those early is the point.
    """

    world = session.world
    if world is None:
        return []
    pending: list[tuple[Zone, Questline]] = []
    for zone in world.zones:
        if not zone.allows(level):
            continue
        for quest in zone.questlines:
            if not quest.written():
                pending.append((zone, quest))
    return pending


def level_two_due(session: Session) -> bool:
    """True once four quests are cleared, which is when level 2 starts writing."""

    return len(session.progress.completed_questline_ids) >= LEVEL_TWO_AFTER_CLEARS


class QuestPreload:
    """Background writer for one device. Each character keeps their own waves."""

    def __init__(self, host: PreloadHost) -> None:
        self.host = host
        self._started: dict[str, set[int]] = {}
        self._tasks: dict[tuple[str, str], asyncio.Task[Questline]] = {}
        self._waves: set[asyncio.Task[None]] = set()
        self._errors: dict[tuple[str, str], str] = {}

    def writing(self, character_id: str, quest_id: str) -> bool:
        task = self._tasks.get((character_id, quest_id))
        return task is not None and not task.done()

    def error(self, character_id: str, quest_id: str) -> str | None:
        """Why the last write of this quest failed, if it did."""

        return self._errors.get((character_id, quest_id))

    def consider(self, character_id: str, session: Session) -> None:
        """Start level 1, and level 2 once four quests are cleared.

        A second call does not start a wave that is already running or finished.
        Nothing is scheduled when this process has no running event loop.
        """

        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        if session.world is None:
            return
        self._begin(character_id, session, LEVEL_ONE)
        if level_two_due(session):
            self._begin(character_id, session, LEVEL_TWO)

    async def ensure(self, character_id: str, quest_id: str) -> Questline:
        """The written quest. Join a write that is already in flight."""

        session = self._session(character_id)
        if session is None:
            raise GenerationError("That character is not on this device.")
        try:
            _, current = session.find_questline(quest_id)
        except KeyError as exc:
            raise GenerationError("That quest is not in this world.") from exc
        if current.written():
            return current
        return await self._task(character_id, quest_id)

    async def abandon(self, character_id: str) -> None:
        """Cancel this character's lesson writes and forget that a wave started.

        A regeneration calls this before it replaces quests, then starts preload
        again. Waiting out the cancelled tasks keeps a late save from landing on
        the world that is about to change.
        """

        self._started.pop(character_id, None)
        for key in [key for key in self._errors if key[0] == character_id]:
            del self._errors[key]
        waves = [
            task
            for task in self._waves
            if task.get_name().endswith(f"-{character_id}")
        ]
        quests = [task for key, task in self._tasks.items() if key[0] == character_id]
        pending = [task for task in (*waves, *quests) if not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        for key in [key for key in self._tasks if key[0] == character_id]:
            del self._tasks[key]

    async def idle(self) -> None:
        """Wait until the waves and writes already started have finished."""

        while True:
            pending = [
                task
                for task in (*self._waves, *self._tasks.values())
                if not task.done()
            ]
            if not pending:
                return
            await asyncio.gather(*pending, return_exceptions=True)

    def _begin(self, character_id: str, session: Session, level: int) -> None:
        started = self._started.setdefault(character_id, set())
        if level in started:
            return
        started.add(level)
        if not unwritten_at_level(session, level):
            return
        task = asyncio.create_task(
            self._run_wave(character_id, level),
            name=f"preload-{level}-{character_id}",
        )
        self._waves.add(task)
        task.add_done_callback(self._waves.discard)

    async def _run_wave(self, character_id: str, level: int) -> None:
        try:
            await asyncio.sleep(0)
            session = self._session(character_id)
            if session is None:
                return
            pending = unwritten_at_level(session, level)
            if not pending:
                return
            log.info("preloading %s level-%s quests", len(pending), level)
            for _zone, quest in pending:
                session = self._session(character_id)
                if session is None:
                    return
                try:
                    _, current = session.find_questline(quest.id)
                except KeyError:
                    continue
                if current.written():
                    continue
                try:
                    await self.ensure(character_id, quest.id)
                except GenerationError as exc:
                    log.warning(
                        "level %s quest %r was not written: %s",
                        level,
                        quest.title,
                        exc,
                    )
        except asyncio.CancelledError:
            self._forget(character_id, level)
            raise

    def _forget(self, character_id: str, level: int) -> None:
        levels = self._started.get(character_id)
        if levels is not None:
            levels.discard(level)

    def _task(self, character_id: str, quest_id: str) -> asyncio.Task[Questline]:
        key = (character_id, quest_id)
        current = self._tasks.get(key)
        if current is not None and not _failed(current):
            return current
        task = asyncio.create_task(
            self._write(character_id, quest_id),
            name=f"quest-{quest_id}",
        )
        self._tasks[key] = task
        task.add_done_callback(
            lambda _done: self.host.refresh_quest(character_id, quest_id)
        )
        self.host.refresh_quest(character_id, quest_id)
        return task

    async def _write(self, character_id: str, quest_id: str) -> Questline:
        session = self._session(character_id)
        if session is None:
            raise GenerationError("That character is not on this device.")
        try:
            zone, quest = session.find_questline(quest_id)
        except KeyError as exc:
            raise GenerationError("That quest is not in this world.") from exc
        if quest.written():
            return quest
        key = (character_id, quest_id)
        try:
            written = await generate_quest(session.profile, zone, quest)
            await self.host.commit_quest(character_id, written, quest)
        except GenerationError as exc:
            self._errors[key] = str(exc)
            raise
        self._errors.pop(key, None)
        session = self._session(character_id)
        if session is None:
            return written
        _, current = session.find_questline(quest_id)
        return current

    def _session(self, character_id: str) -> Session | None:
        try:
            return self.host.roster.find(character_id).session
        except KeyError:
            return None


def _failed(task: asyncio.Task[Questline]) -> bool:
    if not task.done():
        return False
    if task.cancelled():
        return True
    return task.exception() is not None
