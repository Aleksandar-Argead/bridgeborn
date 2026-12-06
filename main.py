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

import os

import flet as ft
from flet.utils.platform_utils import is_embedded

from models import Roster, Session
from state import SessionReadError, SessionStore, SessionWriteError
from ui.dialog import build_dialog
from ui.miniboss import build_miniboss
from ui.questline import build_questline
from ui.start import build_start
from ui.world import DISPLAY, MONO, SURFACE, build_world
from ui.zones import build_zone_detail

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
        self.body = ft.Column(
            spacing=16,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        self.frame = ft.Container(content=self.body)
        self.shell = ft.SafeArea(content=self.frame)

    async def start(self) -> None:
        self._configure_page()
        self.page.on_route_change = self.route_change
        self.page.on_view_pop = self.view_pop
        self.route_change()
        await self.store.ready(self.page)
        try:
            self.roster = await self.store.load()
        except SessionReadError as exc:
            self.roster = Roster()
            self.load_error = str(exc)
        self.page.add(self.shell)
        if self.session is None:
            self.show_start()
        else:
            self.show_zones()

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
        if self._path() == route:
            self.route_change()
            return
        self.show(
            build_world(
                self.session,
                self.status,
                self.error,
                self._generating,
                self.generate,
                self.open_zone,
                self.show_start,
                self.confirm_clear,
                self.show_quests,
            ),
            appbar=False,
        )

    def refresh(self) -> None:
        if self.screen is None:
            return
        self.frame.content = self.screen.build()
        self._sync_chrome()
        self.page.update()

    def toast(self, message: str) -> None:
        self.page.show_dialog(ft.SnackBar(content=message))

    async def save_session(self) -> bool:
        try:
            await self.store.save(self.roster)
        except SessionWriteError as exc:
            self.toast(str(exc))
            return False
        self._sync_chrome()
        return True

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

    def show_quests(self) -> None:
        self._toast("Open a zone to see its quests.")

    def show(self, control: ft.Control, *, appbar: bool = True) -> None:
        # The world map draws its own header and bottom nav inside the phone frame.
        self.page.padding = 16 if appbar else 0
        self.page.scroll = ft.ScrollMode.AUTO if appbar else None
        self.page.bgcolor = None if appbar else SURFACE
        self.shell.expand = not appbar
        self.frame.expand = not appbar
        self.body.expand = not appbar
        self.body.spacing = 16 if appbar else 0
        if self.page.appbar is not None:
            self.page.appbar.visible = appbar
        self.body.controls = [control]
        self._sync_chrome()
        self.page.update()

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

        character_id, zone_id, questline_id, dialog_index, leaf = self._parts(route)
        if character_id is None or leaf is None:
            return None
        try:
            character = self.roster.find(character_id)
        except KeyError:
            self.toast("That character is not on this device.")
            return None
        self.roster.active_id = character.id
        home = f"/characters/{character.id}"
        if leaf == "profile":
            stack.append((f"{home}/profile", StartScreen(self), True))
            return stack
        home_screen: Screen
        if self.session is None or self.session.world is None:
            home_screen = ForgeScreen(self)
        else:
            home_screen = ZonesScreen(self)
        stack.append((home, home_screen, True))
        if leaf == "character" or self.session is None or self.session.world is None:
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
    ) -> tuple[str | None, str | None, str | None, int | None, str | None]:
        if route.match("/characters/:character_id/profile"):
            return route.character_id, None, None, None, "profile"
        if route.match("/characters/:character_id"):
            return route.character_id, None, None, None, "character"
        if route.match(
            "/characters/:character_id/zone/:zone_id/:questline_id/dialog/:index"
        ):
            try:
                index = int(route.index)
            except TypeError, ValueError:
                return route.character_id, route.zone_id, route.questline_id, None, None
            return (
                route.character_id,
                route.zone_id,
                route.questline_id,
                index,
                "dialog",
            )
        if route.match("/characters/:character_id/zone/:zone_id/:questline_id/boss"):
            return route.character_id, route.zone_id, route.questline_id, None, "boss"
        if route.match("/characters/:character_id/zone/:zone_id/:questline_id"):
            return (
                route.character_id,
                route.zone_id,
                route.questline_id,
                None,
                "questline",
            )
        if route.match("/characters/:character_id/zone/:zone_id"):
            return route.character_id, route.zone_id, None, None, "zone"
        return None, None, None, None, None

    def _onboarding(
        self, stack: list[tuple[str, Screen, bool]], path: str
    ) -> list[tuple[str, Screen, bool]] | None:
        self.roster.active_id = None
        screens = {
            STACK: StackScreen,
            DOMAIN: DomainScreen,
            GOAL: GoalScreen,
            CHARACTER: CharacterScreen,
        }
        if path not in screens:
            return None
        for route, screen in screens.items():
            stack.append((route, screen(self, self.load_error), True))
            if route == path:
                return stack
        return None

    def _view(self, route: str, screen: Screen, *, imply_back: bool) -> ft.View:
        forging = isinstance(screen, ForgeScreen)
        own_chrome = (
            route in {"/", "/characters"} or route.startswith("/onboarding") or forging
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
            avoid_intrusions_bottom=not (
                route.startswith("/onboarding") or isinstance(screen, ForgeScreen)
            ),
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


def run() -> None:
    view = app_view()
    ft.run(
        main,
        view=view,
        port=WEB_PORT if view == ft.AppView.WEB_BROWSER else 0,
        assets_dir="assets",
    )


if __name__ == "__main__":
    run()
