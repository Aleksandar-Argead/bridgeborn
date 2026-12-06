"""Zone list and the questlines inside one zone."""

from urllib.parse import quote

import flet as ft

from generator import GenerationError, generate_world
from models import Session, Zone, npc_visit, people_in
from ui.host import Host
from ui.widgets import (
    bind,
    body,
    card,
    heading,
    notice,
    primary_button,
    screen,
    text_button,
)


class ZonesScreen:
    def __init__(self, host: Host) -> None:
        self.host = host
        self.status: str | None = None
        self.error: str | None = None
        self.generating = False

    def build(self) -> ft.Control:
        session = self.host.session
        if session is None:
            return screen(body("No profile yet."))
        profile = session.profile
        progress = session.progress
        controls: list[ft.Control] = [
            heading(session.world.title if session.world else "The road ahead"),
            body(
                f"Level {progress.level} · {progress.xp} XP · "
                f"{session.xp_to_next_level()} XP to the next level"
            ),
            body(
                f"From {profile.domain} toward {profile.goal}. "
                f"Skills: {', '.join(profile.skills)}.",
                muted=True,
            ),
        ]
        if self.status:
            controls.append(body(self.status))
        if self.error:
            controls.append(notice(self.error))

        if session.world is None:
            controls.append(
                body(
                    "No zones yet. Generation asks Grok for a world and stops if that call fails."
                )
            )
            controls.append(
                primary_button(
                    "Generate world",
                    bind(self.generate),
                    disabled=self.generating,
                )
            )
        else:
            for zone in session.world.zones:
                controls.append(self._zone_card(zone, progress.level))

        controls.append(text_button("Edit profile", bind(self._edit_profile)))
        controls.append(text_button("Characters", bind(self._characters)))
        controls.append(text_button("Delete this character", bind(self._delete)))
        return screen(*controls)

    async def generate(self) -> None:
        session = self.host.session
        if session is None or session.world is not None or self.generating:
            return
        self.generating = True
        self.status = "Asking Grok…"
        self.error = None
        self.host.refresh()
        try:
            world = await generate_world(session.profile)
        except GenerationError as exc:
            self.error = str(exc)
        else:
            session.world = world
            if not await self.host.save_session():
                session.world = None
                self.error = "The world came back, but this device did not save it."
        finally:
            self.generating = False
            self.status = None
        self.host.refresh()

    async def open_zone(self, zone_id: str) -> None:
        session = self.host.session
        if session is None or session.world is None:
            self.host.refresh()
            return
        try:
            zone = session.find_zone(zone_id)
        except KeyError:
            self.host.toast("That zone is not in this world.")
            return
        closed = session.closed_reason(zone_id)
        if closed:
            self.host.toast(closed)
            return
        await self.host.go(self.host.play(f"/zone/{zone_id}"))

    async def _edit_profile(self) -> None:
        await self.host.go(self.host.play("/profile"))

    async def _characters(self) -> None:
        await self.host.go("/characters")

    def _delete(self) -> None:
        character = self.host.roster.active()
        if character is not None:
            self.host.confirm_delete(character.id)

    def _zone_card(self, zone: Zone, level: int) -> ft.Control:
        session = self.host.session
        closed = session.closed_reason(zone.id) if session and session.world else None
        open_ok = closed is None and zone.allows(level)
        status = (
            f"{len(zone.questlines)} questlines"
            if open_ok
            else "Locked · finish the previous zone"
        )

        async def open_zone(_: ft.ControlEvent) -> None:
            await self.open_zone(zone.id)

        tile = card(
            ft.Text(zone.name, size=20, weight=ft.FontWeight.W_600),
            body(zone.description),
            body(f"Level {zone.min_level}–{zone.max_level} · {status}", muted=True),
            on_click=open_zone if open_ok else None,
        )
        if not open_ok:
            tile.opacity = 0.55
        return tile


class ZoneScreen:
    def __init__(self, host: Host, zone_id: str) -> None:
        self.host = host
        self.zone_id = zone_id

    def build(self) -> ft.Control:
        found = self._zone()
        if found is None:
            return screen(body("That zone is not in this world."))
        session, zone = found
        controls: list[ft.Control] = [
            heading(zone.name),
            body(zone.description),
            body(f"Level {zone.min_level}–{zone.max_level}", muted=True),
        ]
        closed = session.closed_reason(zone.id)
        if closed:
            controls.append(notice(closed))
        people = people_in(zone)
        if people:
            controls.append(body("People", muted=True))
        for name in people:

            async def open_person(_: ft.ControlEvent, npc_name: str = name) -> None:
                await self.open_npc(npc_name)

            controls.append(
                card(
                    ft.Text(name, size=20, weight=ft.FontWeight.W_600),
                    body("Talk", muted=True),
                    on_click=open_person if closed is None else None,
                )
            )
        for questline in zone.questlines:
            if questline.id in session.progress.completed_questline_ids:
                status = "Cleared"
            elif not questline.written():
                status = "Named"
            else:
                status = "Open"

            async def open_questline(
                _: ft.ControlEvent, questline_id: str = questline.id
            ) -> None:
                await self.open_questline(questline_id)

            controls.append(
                card(
                    ft.Text(questline.title, size=20, weight=ft.FontWeight.W_600),
                    body(questline.summary),
                    body(status, muted=True),
                    on_click=open_questline if closed is None else None,
                )
            )
        controls.append(text_button("Back to zones", bind(self._back)))
        return screen(*controls)

    async def open_npc(self, name: str) -> None:
        session = self.host.session
        if session is None or session.world is None:
            await self.host.go(self.host.play(""))
            return
        try:
            zone = session.find_zone(self.zone_id)
        except KeyError:
            self.host.toast("That zone is not in this world.")
            return
        closed = session.closed_reason(zone.id)
        if closed:
            self.host.toast(closed)
            return
        if npc_visit(zone, name, session.progress) is None:
            self.host.toast("That person is not in this zone.")
            return
        await self.host.go(
            self.host.play(f"/zone/{self.zone_id}/npc/{quote(name, safe='')}")
        )

    async def open_questline(self, questline_id: str) -> None:
        session = self.host.session
        if session is None or session.world is None:
            await self.host.go(self.host.play(""))
            return
        try:
            zone, _ = session.find_questline(questline_id)
        except KeyError:
            self.host.toast("That questline is not in this world.")
            return
        closed = session.closed_reason(zone.id)
        if closed:
            self.host.toast(closed)
            return
        await self.host.go(self.host.play(f"/zone/{zone.id}/{questline_id}"))

    async def _back(self) -> None:
        await self.host.go(self.host.play(""))

    def _zone(self) -> tuple[Session, Zone] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            return session, session.find_zone(self.zone_id)
        except KeyError:
            return None
