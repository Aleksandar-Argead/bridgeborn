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

from state import SessionReadError, SessionStore, SessionWriteError
from ui.dialog import DialogScreen
from ui.host import Screen
from ui.miniboss import MinibossScreen
from ui.questline import QuestlineScreen
from ui.start import StartScreen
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
        self.session = None
        self.screen: Screen | None = None
        self.load_error: str | None = None
        self.level_text = ft.Text("", size=14)
        self.frame = ft.Container()
        self._frames: list[ft.Container] = []

    async def start(self) -> None:
        self._configure_page()
        try:
            self.session = await self.store.load()
        except SessionReadError as exc:
            self.session = None
            self.load_error = str(exc)
        self.page.on_route_change = self.route_change
        self.page.on_view_pop = self.view_pop
        self.route_change()

    async def go(self, route: str) -> None:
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
        if self.session is None:
            return False
        try:
            await self.store.save(self.session)
        except SessionWriteError as exc:
            self.toast(str(exc))
            return False
        self._sync_chrome()
        return True

    def confirm_clear(self) -> None:
        async def clear(_: ft.ControlEvent) -> None:
            self.page.pop_dialog()
            await self.clear_session()

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title="Start over?",
                content=ft.Text(
                    "This clears the profile, world, and progress saved on this device.",
                    size=16,
                ),
                actions=[
                    ft.TextButton(
                        content="Cancel",
                        on_click=lambda _: self.page.pop_dialog(),
                    ),
                    ft.Button(content="Clear", on_click=clear),
                ],
            )
        )

    async def clear_session(self) -> None:
        await self.store.clear()
        self.session = None
        self.load_error = None
        await self.go("/")

    def route_change(self, _: object | None = None) -> None:
        """Rebuild the view stack from the current route.

        `/` is always present. Deeper routes push a view per path level, so
        back — AppBar, system, or browser — lands on the parent screen.
        """

        path = self._path()
        if self.session is None and path != "/":
            self.page.navigate("/")
            return

        stack = self._stack(path)
        if stack is None:
            if path != "/":
                self.page.navigate("/")
            return

        self._frames = []
        self.page.views.clear()
        for route, screen, imply_back in stack:
            self.page.views.append(self._view(route, screen, imply_back=imply_back))
        self.screen = stack[-1][1]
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
        home: Screen
        if self.session is None:
            home = StartScreen(self, self.load_error)
        else:
            home = ZonesScreen(self)
        stack: list[tuple[str, Screen, bool]] = [("/", home, False)]
        if self.session is None or path == "/":
            return stack

        route = ft.TemplateRoute(path)
        if route.match("/profile"):
            stack.append(("/profile", StartScreen(self), True))
            return stack

        zone_id, questline_id, dialog_index, leaf = self._parts(route)
        if leaf is None or zone_id is None:
            return None
        try:
            zone = self.session.find_zone(zone_id)
        except KeyError:
            self.toast("That zone is not in this world.")
            return None
        if not zone.allows(self.session.progress.level):
            self.toast(f"{zone.name} is outside your level.")
            return None
        stack.append((f"/zone/{zone_id}", ZoneScreen(self, zone_id), True))
        if leaf == "zone":
            return stack

        try:
            found_zone, questline = self.session.find_questline(questline_id or "")
        except KeyError:
            self.toast("That questline is not in this world.")
            return None
        if found_zone.id != zone_id:
            return None
        quest_route = f"/zone/{zone_id}/{questline_id}"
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
    ) -> tuple[str | None, str | None, int | None, str | None]:
        if route.match("/zone/:zone_id/:questline_id/dialog/:index"):
            try:
                index = int(route.index)
            except TypeError, ValueError:
                return route.zone_id, route.questline_id, None, None
            return route.zone_id, route.questline_id, index, "dialog"
        if route.match("/zone/:zone_id/:questline_id/boss"):
            return route.zone_id, route.questline_id, None, "boss"
        if route.match("/zone/:zone_id/:questline_id"):
            return route.zone_id, route.questline_id, None, "questline"
        if route.match("/zone/:zone_id"):
            return route.zone_id, None, None, "zone"
        return None, None, None, None

    def _view(self, route: str, screen: Screen, *, imply_back: bool) -> ft.View:
        frame = ft.Container(content=screen.build())
        self._frames.append(frame)
        self.frame = frame
        level = ft.Text(self.level_text.value, size=14)
        if route == self._path():
            self.level_text = level
        return ft.View(
            route=route,
            padding=16,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
            appbar=ft.AppBar(
                title=ft.Text("Bridgeborn"),
                center_title=False,
                automatically_imply_leading=imply_back,
                actions=[ft.Container(level, padding=ft.Padding.only(right=16))],
            ),
            controls=[ft.SafeArea(content=frame)],
        )

    def _path(self) -> str:
        route = getattr(self.page, "route", None) or "/"
        path = route.split("?", 1)[0].split("#", 1)[0]
        return path or "/"

    def _configure_page(self) -> None:
        self.page.title = "Bridgeborn"
        self.page.theme_mode = ft.ThemeMode.DARK
        theme = ft.Theme(
            color_scheme_seed=ft.Colors.AMBER,
            material_tap_target_size=ft.MaterialTapTargetSize.PADDED,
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
        if self.session is None:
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
