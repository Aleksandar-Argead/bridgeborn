"""Bridgeborn entry point.

`python main.py` serves the web app. A packaged iOS or Android build, and
`flet run --ios` / `flet run --android`, use the native view instead: the
embed sets `FLET_PLATFORM`, and this process talks to that Flutter shell.

Navigation follows Flet's view stack: `page.route` is the source of truth,
`page.on_route_change` rebuilds `page.views`, and `page.on_view_pop` handles
the system back button, the AppBar back button, and browser history.

Profile, world, and progress stay in shared preferences under the key
`bridgeborn.session`. On web that store is browser local storage. On iOS and
Android it is the app's own preferences.
"""

import asyncio
import logging
import os
from urllib.parse import quote, unquote

import flet as ft
from flet.utils.platform_utils import is_embedded

from generator import GenerationError
from models import Questline, Roster, Session, npc_visit
from preload import QuestPreload
from state import SessionReadError, SessionStore, SessionWriteError
from ui.characters import CharactersScreen
from ui.dialog import DialogScreen
from ui.forge import ForgeScreen
from ui.host import OnboardingDraft, Screen
from ui.lobby import LobbyScreen
from ui.miniboss import MinibossScreen
from ui.npc import NpcScreen
from ui.onboarding import (
    CHARACTER,
    DOMAIN,
    GOAL,
    LACK,
    STACK,
    CharacterScreen,
    DomainScreen,
    GoalScreen,
    LackScreen,
    StackScreen,
)
from ui.questline import QuestlineScreen
from ui.quests import QuestsScreen
from ui.road import RoadScreen
from ui.start import StartScreen
from ui.theme import SURFACE
from ui.world import DISPLAY, MONO
from ui.zones import ZoneScreen, ZonesScreen

PHONE_WIDTH = 480
WEB_PORT = 8550


def app_view() -> ft.AppView:
    """Web in a browser, native when a phone or `flet run` is hosting the app."""

    requested = os.environ.get("BRIDGEBORN_VIEW", "").strip().lower()
    if requested in {"web", "browser", "web_browser"}:
        return ft.AppView.WEB_BROWSER
    if requested in {"app", "native", "flet_app"}:
        return ft.AppView.FLET_APP
    if is_embedded():
        return ft.AppView.FLET_APP
    return ft.AppView.WEB_BROWSER


class Bridgeborn:
    def __init__(self, page: ft.Page, store: SessionStore | None = None) -> None:
        self.page = page
        self.store = store or SessionStore()
        self.roster = Roster()
        self.draft = OnboardingDraft()
        self.screen: Screen | None = None
        self.load_error: str | None = None
        self.level_text = ft.Text("", size=14)
        self.frame = ft.Container()
        self._frames: list[ft.Container] = []
        self._roster_ready = False
        self._save_lock = asyncio.Lock()
        self.preload = QuestPreload(self)

    @property
    def session(self) -> Session | None:
        character = self.roster.active()
        return character.session if character else None

    @session.setter
    def session(self, value: Session | None) -> None:
        """Tests set the open character's world directly. A new session opens one."""

        if value is None:
            if self.roster.active_id is not None:
                self.roster.remove(self.roster.active_id)
            return
        character = self.roster.active()
        if character is None:
            added = self.roster.add(value.profile.skill_names()[0], value.profile)
            added.session = value
            return
        character.session = value

    async def start(self) -> None:
        self._configure_page()
        self.page.on_route_change = self.route_change
        self.page.on_view_pop = self.view_pop
        self.route_change()

    async def load_roster(self) -> None:
        await self.store.ready(self.page)
        try:
            self.roster = await self.store.load()
            self.load_error = None
        except SessionReadError as exc:
            self.roster = Roster()
            self.load_error = str(exc)
        self._roster_ready = True

    def roster_ready(self) -> bool:
        return self._roster_ready

    def path(self) -> str:
        return self._path()

    def play(self, suffix: str) -> str:
        character = self.roster.active()
        if character is None:
            return "/onboarding"
        return f"/characters/{character.id}{suffix}"

    def entry(self) -> str:
        if self.roster.characters:
            return "/characters"
        return "/onboarding"

    async def go(self, route: str) -> None:
        if not self._roster_ready:
            await self.load_roster()
        if self._path() == route:
            self.route_change()
            return
        await self.page.push_route(route)

    def refresh(self) -> None:
        if self.screen is None:
            return
        self.frame.content = self.screen.build()
        self._sync_chrome()
        self.page.update()

    def toast(self, message: str) -> None:
        self.page.show_dialog(ft.SnackBar(content=message))

    async def save_session(self) -> bool:
        async with self._save_lock:
            return await self._persist()

    async def _persist(self) -> bool:
        if self.load_error:
            self.toast("The last save could not be read, so nothing was overwritten.")
            return False
        try:
            await self.store.save(self.roster)
        except SessionWriteError as exc:
            self.toast(str(exc))
            return False
        self._sync_chrome()
        return True

    def consider_preload(self) -> None:
        character = self.roster.active()
        if character is None or character.session.world is None:
            return
        self.preload.consider(character.id, character.session)

    async def abandon_quest_writes(self) -> None:
        character = self.roster.active()
        if character is None:
            return
        await self.preload.abandon(character.id)

    def quest_is_writing(self, questline_id: str) -> bool:
        character = self.roster.active()
        if character is None:
            return False
        return self.preload.writing(character.id, questline_id)

    def quest_write_error(self, questline_id: str) -> str | None:
        character = self.roster.active()
        if character is None:
            return None
        return self.preload.error(character.id, questline_id)

    async def ensure_quest(self, questline_id: str) -> Questline:
        character = self.roster.active()
        if character is None:
            raise GenerationError("That character is not on this device.")
        return await self.preload.ensure(character.id, questline_id)

    async def commit_quest(
        self, character_id: str, written: Questline, previous: Questline
    ) -> None:
        """Save one written quest. A refused save puts the named quest back."""

        async with self._save_lock:
            try:
                session = self.roster.find(character_id).session
            except KeyError as exc:
                raise GenerationError(
                    "That character is not on this device."
                ) from exc
            try:
                _, current = session.find_questline(written.id)
            except KeyError as exc:
                raise GenerationError("That quest is not in this world.") from exc
            if current.written():
                return
            session.replace_questline(written)
            if not await self._persist():
                session.replace_questline(previous)
                raise GenerationError(
                    "The quest came back, but this device did not save it."
                )

    def refresh_quest(self, character_id: str, quest_id: str) -> None:
        if self.roster.active_id != character_id:
            return
        screen = self.screen
        if not isinstance(screen, QuestlineScreen) or screen.questline_id != quest_id:
            return
        self.refresh()

    def confirm_delete(self, character_id: str) -> None:
        try:
            character = self.roster.find(character_id)
        except KeyError:
            self.toast("That character is not on this device.")
            return

        async def delete(_: ft.ControlEvent) -> None:
            self.page.pop_dialog()
            self.roster.remove(character_id)
            if not await self.save_session():
                return
            await self.go(self.entry())

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=f"Delete {character.name}?",
                content=ft.Text(
                    "This character's world, quests, and progress go with them. The others stay.",
                    size=16,
                ),
                actions=[
                    ft.TextButton(
                        content="Cancel",
                        on_click=lambda _: self.page.pop_dialog(),
                    ),
                    ft.Button(content="Delete", on_click=delete),
                ],
            )
        )

    async def clear_session(self) -> None:
        await self.store.clear()
        self.roster = Roster()
        self.load_error = None
        await self.go("/")

    def route_change(self, _: object | None = None) -> None:
        """Rebuild the view stack from the current route.

        `/` is always present. Deeper routes push a view per path level, so
        back — AppBar, system, or browser — lands on the parent screen.
        """

        path = self._path()
        if not self._roster_ready:
            self._show([("/", LobbyScreen(self), False)])
            return
        stack = self._stack(path)
        if stack is None:
            if path != "/":
                self.page.navigate(self.entry())
            return

        self._show(stack)

    def _show(self, stack: list[tuple[str, Screen, bool]]) -> None:
        self._stop_screen()
        self._frames = []
        self.page.views.clear()
        for route, screen, imply_back in stack:
            self.page.views.append(self._view(route, screen, imply_back=imply_back))
        self.screen = stack[-1][1]
        self._sync_chrome()
        self.page.update()
        self.consider_preload()
        self._start_screen()

    def _stop_screen(self) -> None:
        """Stop work the screen that was showing still has running, such as forge tips."""

        stop = getattr(self.screen, "stop", None)
        if stop is not None:
            stop()

    def _start_screen(self) -> None:
        """A screen that loads on entry, such as the Lack, starts once it is showing."""

        start = getattr(self.screen, "start", None)
        run_task = getattr(self.page, "run_task", None)
        if start is None or run_task is None:
            return
        run_task(start)

    async def view_pop(self, event: ft.ViewPopEvent) -> None:
        view = getattr(event, "view", None)
        if view is not None and view in self.page.views:
            self.page.views.remove(view)
        if not self.page.views:
            return
        await self.page.push_route(self.page.views[-1].route or "/")

    def _stack(self, path: str) -> list[tuple[str, Screen, bool]] | None:
        stack: list[tuple[str, Screen, bool]] = [("/", LobbyScreen(self), False)]
        if path == "/":
            return stack
        route = ft.TemplateRoute(path)
        if path == "/characters/new" or path.startswith("/onboarding"):
            return self._onboarding(stack, STACK if path == "/characters/new" else path)
        characters = CharactersScreen(self, self.load_error)
        if route.match("/characters") or path.startswith("/characters/"):
            stack.append(("/characters", characters, True))
        if route.match("/characters"):
            return stack

        character_id, zone_id, questline_id, dialog_index, npc_name, leaf = self._parts(
            route
        )
        if character_id is None or leaf is None:
            return None
        try:
            character = self.roster.find(character_id)
        except KeyError:
            self.toast("That character is not on this device.")
            return None
        self.roster.active_id = character.id
        home = f"/characters/{character.id}"
        home_screen: Screen
        if self.session is None or self.session.world is None:
            home_screen = ForgeScreen(self)
        else:
            home_screen = ZonesScreen(self)
        if leaf == "profile":
            stack.append((home, home_screen, True))
            stack.append((f"{home}/profile", StartScreen(self), True))
            return stack
        stack.append((home, home_screen, True))
        if leaf == "character" or self.session is None or self.session.world is None:
            return stack
        if leaf == "quests":
            stack.append((f"{home}/quests", QuestsScreen(self), True))
            return stack
        if leaf == "road":
            stack.append((f"{home}/quests", QuestsScreen(self), True))
            stack.append((f"{home}/quests/road", RoadScreen(self), True))
            return stack

        if zone_id is None:
            return None
        try:
            zone = self.session.find_zone(zone_id)
        except KeyError:
            self.toast("That zone is not in this world.")
            return None
        closed = self.session.closed_reason(zone_id)
        if closed:
            self.toast(closed)
            return None
        zone_route = f"{home}/zone/{zone_id}"
        stack.append((zone_route, ZoneScreen(self, zone_id), True))
        if leaf == "zone":
            return stack

        if leaf == "npc":
            shown = unquote(npc_name or "")
            if npc_visit(zone, shown, self.session.progress) is None:
                self.toast("That person is not in this zone.")
                return None
            stack.append(
                (
                    f"{zone_route}/npc/{quote(shown, safe='')}",
                    NpcScreen(self, zone_id, shown),
                    True,
                )
            )
            return stack

        try:
            found_zone, questline = self.session.find_questline(questline_id or "")
        except KeyError:
            self.toast("That questline is not in this world.")
            return None
        if found_zone.id != zone_id:
            return None
        quest_route = f"{zone_route}/{questline_id}"
        stack.append(
            (quest_route, QuestlineScreen(self, zone_id, questline_id or ""), True)
        )
        if leaf == "questline":
            return stack
        completed = set(self.session.progress.completed_dialog_ids)
        if leaf == "boss":
            if any(dialog.id not in completed for dialog in questline.dialogs):
                self.toast("Finish the teaching dialogs first.")
                return None
            stack.append(
                (
                    f"{quest_route}/boss",
                    MinibossScreen(self, zone_id, questline_id or ""),
                    True,
                )
            )
            return stack
        if dialog_index is None or not 0 <= dialog_index < len(questline.dialogs):
            return None
        if dialog_index > 0 and questline.dialogs[dialog_index - 1].id not in completed:
            self.toast("Read the previous lesson first.")
            return None
        stack.append(
            (
                f"{quest_route}/dialog/{dialog_index}",
                DialogScreen(self, zone_id, questline_id or "", dialog_index),
                True,
            )
        )
        return stack

    def _parts(
        self, route: ft.TemplateRoute
    ) -> tuple[str | None, str | None, str | None, int | None, str | None, str | None]:
        if route.match("/characters/:character_id/profile"):
            return route.character_id, None, None, None, None, "profile"
        if route.match("/characters/:character_id"):
            return route.character_id, None, None, None, None, "character"
        if route.match("/characters/:character_id/quests/road"):
            return route.character_id, None, None, None, None, "road"
        if route.match("/characters/:character_id/quests"):
            return route.character_id, None, None, None, None, "quests"
        if route.match(
            "/characters/:character_id/zone/:zone_id/:questline_id/dialog/:index"
        ):
            try:
                index = int(route.index)
            except (TypeError, ValueError):
                return (
                    route.character_id,
                    route.zone_id,
                    route.questline_id,
                    None,
                    None,
                    None,
                )
            return (
                route.character_id,
                route.zone_id,
                route.questline_id,
                index,
                None,
                "dialog",
            )
        if route.match("/characters/:character_id/zone/:zone_id/:questline_id/boss"):
            return (
                route.character_id,
                route.zone_id,
                route.questline_id,
                None,
                None,
                "boss",
            )
        if route.match("/characters/:character_id/zone/:zone_id/npc/:npc_name"):
            return (
                route.character_id,
                route.zone_id,
                None,
                None,
                route.npc_name,
                "npc",
            )
        if route.match("/characters/:character_id/zone/:zone_id/:questline_id"):
            return (
                route.character_id,
                route.zone_id,
                route.questline_id,
                None,
                None,
                "questline",
            )
        if route.match("/characters/:character_id/zone/:zone_id"):
            return route.character_id, route.zone_id, None, None, None, "zone"
        return None, None, None, None, None, None

    def _onboarding(
        self, stack: list[tuple[str, Screen, bool]], path: str
    ) -> list[tuple[str, Screen, bool]] | None:
        self.roster.active_id = None
        screens = {
            STACK: StackScreen,
            DOMAIN: DomainScreen,
            GOAL: GoalScreen,
            LACK: LackScreen,
            CHARACTER: CharacterScreen,
        }
        if path not in screens:
            return None
        # A roster already exists, so this step was opened from the character
        # list. Back — the footer, the system button, or the browser — returns
        # there. A first character still sits on the lobby.
        if self.roster.characters:
            stack.append(("/characters", CharactersScreen(self, self.load_error), True))
        for route, screen in screens.items():
            stack.append((route, screen(self, self.load_error), True))
            if route == path:
                return stack
        return None

    def _view(self, route: str, screen: Screen, *, imply_back: bool) -> ft.View:
        forging = isinstance(screen, ForgeScreen)
        zoning = isinstance(screen, ZoneScreen)
        mapped = (
            forging
            or isinstance(
                screen,
                (ZonesScreen, QuestsScreen, StartScreen, QuestlineScreen, RoadScreen),
            )
            or zoning
        )
        own_chrome = (
            route in {"/", "/characters"}
            or route.startswith("/onboarding")
            or mapped
            or isinstance(screen, (NpcScreen, DialogScreen, MinibossScreen))
        )
        frame = ft.Container(content=screen.build(), expand=own_chrome)
        self._frames.append(frame)
        self.frame = frame
        level = ft.Text(self.level_text.value, size=14)
        if route == self._path():
            self.level_text = level
        # Onboarding owns its footer, so the bottom inset would leave a gap under it.
        body = ft.SafeArea(
            expand=own_chrome,
            avoid_intrusions_bottom=not (route.startswith("/onboarding") or mapped),
            content=frame,
        )
        if route == "/":
            body = ft.GestureDetector(
                expand=True, on_tap=self._enter_lobby, content=body
            )
        return ft.View(
            route=route,
            padding=0 if own_chrome else 16,
            scroll=None if own_chrome else ft.ScrollMode.AUTO,
            bgcolor=SURFACE if own_chrome and route != "/" else None,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            appbar=None
            if own_chrome
            else ft.AppBar(
                title=ft.Text("Bridgeborn"),
                center_title=False,
                automatically_imply_leading=imply_back,
                actions=[ft.Container(level, padding=ft.Padding.only(right=16))],
            ),
            controls=[body],
        )

    async def _enter_lobby(self, _: ft.TapEvent) -> None:
        if isinstance(self.screen, LobbyScreen):
            await self.screen.enter()

    def _path(self) -> str:
        route = getattr(self.page, "route", None) or "/"
        path = route.split("?", 1)[0].split("#", 1)[0]
        return path or "/"

    def _configure_page(self) -> None:
        self.page.title = "Bridgeborn"
        self.page.theme_mode = ft.ThemeMode.DARK
        self.page.fonts = {
            DISPLAY: "https://cdn.jsdelivr.net/fontsource/fonts/instrument-sans@5.2.8/latin-400-normal.ttf",
            MONO: "https://cdn.jsdelivr.net/fontsource/fonts/source-code-pro@5.2.7/latin-500-normal.ttf",
        }
        theme = ft.Theme(
            color_scheme_seed=ft.Colors.AMBER,
            material_tap_target_size=ft.MaterialTapTargetSize.PADDED,
            font_family=DISPLAY,
        )
        self.page.theme = theme
        self.page.dark_theme = theme
        self.page.padding = 0
        self.page.on_resize = self._on_resize
        window = getattr(self.page, "window", None)
        if window is not None and not _native_mobile(self.page):
            window.min_width = 360
            window.min_height = 640

    def _on_resize(self, _: ft.ControlEvent) -> None:
        self._fit_width()
        for frame in self._frames:
            if frame.page is not None:
                frame.update()

    def _fit_width(self) -> None:
        viewport = self.page.width or 0
        # A phone already is the column. A wider browser or tablet keeps the
        # same thumb-sized column instead of stretching the controls.
        width = PHONE_WIDTH if viewport >= PHONE_WIDTH + 40 else None
        for frame in self._frames:
            frame.width = width

    def _sync_chrome(self) -> None:
        self._fit_width()
        quiet = {"/", "/characters", STACK, DOMAIN, GOAL, CHARACTER}
        if self.session is None or self._path() in quiet:
            self.level_text.value = ""
            return
        self.level_text.value = f"Lv {self.session.progress.level}"


def _native_mobile(page: ft.Page) -> bool:
    platform = getattr(page, "platform", None)
    return platform is not None and platform.is_mobile()


async def main(page: ft.Page) -> None:
    await Bridgeborn(page).start()


def configure_logging() -> None:
    """Show world-generation logs on the console.

    `BRIDGEBORN_LOG` overrides the level (`DEBUG` includes the prompt text).
    The generator never logs the API key.
    """

    name = os.environ.get("BRIDGEBORN_LOG", "INFO").strip().upper()
    level = logging.getLevelNamesMapping().get(name, logging.INFO)
    logger = logging.getLogger("bridgeborn")
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s %(name)s: %(message)s",
                datefmt="%H:%M:%S",
            )
        )
        logger.addHandler(handler)


def run() -> None:
    configure_logging()
    view = app_view()
    ft.run(
        main,
        view=view,
        port=WEB_PORT if view == ft.AppView.WEB_BROWSER else 0,
        assets_dir="assets",
    )


if __name__ == "__main__":
    run()
