"""Bridgeborn entry point.

`python main.py` serves the web app. Profile, world, and progress stay in
browser local storage under the key `bridgeborn.session`.
"""

import flet as ft
from pydantic import ValidationError

from generator import GenerationError, generate_world
from models import DIALOG_XP, MINIBOSS_XP, PlayerProfile, Session, parse_skill_list
from state import SessionReadError, SessionStore, SessionWriteError
from ui.dialog import build_dialog
from ui.miniboss import build_miniboss
from ui.questline import build_questline
from ui.start import build_start
from ui.world import DISPLAY, MONO, SURFACE, build_world
from ui.zones import build_zone_detail

PHONE_WIDTH = 480
WEB_PORT = 8550


class Bridgeborn:
    def __init__(self, page: ft.Page, store: SessionStore | None = None) -> None:
        self.page = page
        self.store = store or SessionStore()
        self.session: Session | None = None
        self.zone_id: str | None = None
        self.questline_id: str | None = None
        self.dialog_index = 0
        self.status: str | None = None
        self.error: str | None = None
        self.load_error: str | None = None
        self._generating = False
        self.level_text = ft.Text("", size=14)
        self.body = ft.Column(
            spacing=16,
            horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        )
        self.frame = ft.Container(content=self.body)
        self.shell = ft.SafeArea(content=self.frame)

    async def start(self) -> None:
        self._configure_page()
        try:
            self.session = await self.store.load()
        except SessionReadError as exc:
            self.session = None
            self.load_error = str(exc)
        self.page.add(self.shell)
        if self.session is None:
            self.show_start()
        else:
            self.show_zones()

    def show_start(self) -> None:
        profile = self.session.profile if self.session else None
        self.show(
            build_start(
                profile,
                self.load_error,
                self.save_profile,
                self.show_zones if self.session else None,
                self._clear if self.load_error else None,
            )
        )

    def show_zones(self) -> None:
        if self.session is None:
            self.show_start()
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

    def show_zone(self) -> None:
        session = self.session
        if session is None or session.world is None or self.zone_id is None:
            self.show_zones()
            return
        try:
            zone = session.find_zone(self.zone_id)
        except KeyError:
            self.show_zones()
            return
        self.show(
            build_zone_detail(
                session,
                zone,
                self.open_questline,
                self.show_zones,
            )
        )

    def show_questline(self) -> None:
        found = self._questline()
        if found is None or self.session is None:
            self.show_zone()
            return
        _, questline = found
        self.show(
            build_questline(
                questline,
                self.session.progress,
                self.open_dialog,
                self.open_miniboss,
                self.show_zone,
            )
        )

    def show_dialog(self) -> None:
        found = self._questline()
        if found is None or self.session is None:
            self.show_questline()
            return
        _, questline = found
        if not 0 <= self.dialog_index < len(questline.dialogs):
            self.show_questline()
            return
        dialog = questline.dialogs[self.dialog_index]
        self.show(
            build_dialog(
                dialog,
                self.dialog_index,
                len(questline.dialogs),
                dialog.id in self.session.progress.completed_dialog_ids,
                self.finish_dialog,
                self.show_questline,
            )
        )

    def show_miniboss(self) -> None:
        found = self._questline()
        if found is None or self.session is None:
            self.show_questline()
            return
        _, questline = found
        self.show(
            build_miniboss(
                questline.miniboss,
                questline.miniboss.id in self.session.progress.completed_miniboss_ids,
                self.clear_miniboss,
                self.show_questline,
            )
        )

    async def save_profile(self, skills_raw: str, domain: str, goal: str) -> str | None:
        skills = parse_skill_list(skills_raw)
        domain = domain.strip()
        goal = goal.strip()
        if not skills or not domain or not goal:
            return "Enter at least one skill, the domain you know, and a goal."
        try:
            profile = PlayerProfile(skills=skills, domain=domain, goal=goal)
        except ValidationError:
            return "That profile is missing something. Check the three fields."
        if self.session is None:
            self.session = Session(profile=profile)
        else:
            self.session.profile = profile
        if not await self._save():
            return "The browser did not save the session."
        self.load_error = None
        self.show_zones()
        return None

    async def generate(self) -> None:
        if self.session is None or self.session.world is not None or self._generating:
            return
        self._generating = True
        self.status = "Asking Grok…"
        self.error = None
        self.show_zones()
        try:
            world = await generate_world(self.session.profile)
        except GenerationError as exc:
            self.error = str(exc)
        else:
            self.session.world = world
            if not await self._save():
                self.session.world = None
                self.error = "The world came back, but the browser did not save it."
        finally:
            self._generating = False
            self.status = None
        self.show_zones()

    async def open_zone(self, zone_id: str) -> None:
        if self.session is None or self.session.world is None:
            self.show_zones()
            return
        try:
            zone = self.session.find_zone(zone_id)
        except KeyError:
            self._toast("That zone is not in this world.")
            return
        if not zone.allows(self.session.progress.level):
            self._toast(f"{zone.name} is outside your level.")
            return
        self.zone_id = zone_id
        self.show_zone()

    async def open_questline(self, questline_id: str) -> None:
        if self.session is None or self.session.world is None:
            self.show_zones()
            return
        try:
            zone, _ = self.session.find_questline(questline_id)
        except KeyError:
            self._toast("That questline is not in this world.")
            return
        if not zone.allows(self.session.progress.level):
            self._toast(f"{zone.name} is outside your level.")
            return
        self.zone_id = zone.id
        self.questline_id = questline_id
        self.show_questline()

    async def open_dialog(self, index: int) -> None:
        found = self._questline()
        if found is None or self.session is None:
            self.show_questline()
            return
        _, questline = found
        if index < 0 or index >= len(questline.dialogs):
            return
        if index > 0:
            previous = questline.dialogs[index - 1]
            if previous.id not in self.session.progress.completed_dialog_ids:
                self._toast("Read the previous lesson first.")
                return
        self.dialog_index = index
        self.show_dialog()

    async def open_miniboss(self) -> None:
        found = self._questline()
        if found is None or self.session is None:
            self.show_questline()
            return
        _, questline = found
        unfinished = [
            dialog.id
            for dialog in questline.dialogs
            if dialog.id not in self.session.progress.completed_dialog_ids
        ]
        if unfinished:
            self._toast("Finish the teaching dialogs first.")
            return
        self.show_miniboss()

    async def finish_dialog(self) -> None:
        found = self._questline()
        if found is None or self.session is None:
            self.show_questline()
            return
        _, questline = found
        dialog = questline.dialogs[self.dialog_index]
        snapshot = self.session.model_copy(deep=True)
        try:
            gained = self.session.complete_dialog(dialog.id)
        except KeyError:
            self._toast("That lesson is not in this world.")
            return
        if not await self._save():
            self.session = snapshot
            self._sync_chrome()
            return
        if gained:
            self._toast(f"+{DIALOG_XP} XP")
        self.show_questline()

    async def clear_miniboss(self) -> bool:
        found = self._questline()
        if found is None or self.session is None:
            return False
        _, questline = found
        snapshot = self.session.model_copy(deep=True)
        try:
            gained = self.session.complete_miniboss(questline.miniboss.id)
        except KeyError:
            self._toast("That miniboss is not in this world.")
            return False
        if not await self._save():
            self.session = snapshot
            self._sync_chrome()
            return False
        if gained:
            self._toast(f"+{MINIBOSS_XP} XP")
        return True

    def confirm_clear(self) -> None:
        async def clear(_: ft.ControlEvent) -> None:
            self.page.pop_dialog()
            await self._clear()

        self.page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title="Start over?",
                content=ft.Text(
                    "This clears the profile, world, and progress saved in this browser.",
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

    async def _clear(self) -> None:
        await self.store.clear()
        self.session = None
        self.zone_id = None
        self.questline_id = None
        self.load_error = None
        self.status = None
        self.error = None
        self.show_start()

    async def _save(self) -> bool:
        if self.session is None:
            return False
        try:
            await self.store.save(self.session)
        except SessionWriteError as exc:
            self._toast(str(exc))
            return False
        self._sync_chrome()
        return True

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

    def _questline(self):
        if self.session is None or self.questline_id is None or self.session.world is None:
            return None
        try:
            return self.session.find_questline(self.questline_id)
        except KeyError:
            return None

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
        self.page.padding = 16
        self.page.scroll = ft.ScrollMode.AUTO
        self.page.horizontal_alignment = ft.CrossAxisAlignment.CENTER
        self.page.appbar = ft.AppBar(
            title=ft.Text("Bridgeborn"),
            center_title=False,
            actions=[
                ft.Container(
                    self.level_text,
                    padding=ft.Padding.only(right=16),
                )
            ],
        )
        self.page.on_resize = self._on_resize

    def _on_resize(self, _: ft.ControlEvent) -> None:
        self._fit_width()
        if self.frame.page is not None:
            self.frame.update()

    def _fit_width(self) -> None:
        viewport = self.page.width or 0
        self.frame.width = PHONE_WIDTH if viewport >= PHONE_WIDTH + 40 else None

    def _sync_chrome(self) -> None:
        self._fit_width()
        if self.session is None:
            self.level_text.value = ""
            return
        self.level_text.value = f"Lv {self.session.progress.level}"

    def _toast(self, message: str) -> None:
        self.page.show_dialog(ft.SnackBar(content=message))


async def main(page: ft.Page) -> None:
    await Bridgeborn(page).start()


if __name__ == "__main__":
    ft.run(
        main,
        view=ft.AppView.WEB_BROWSER,
        port=WEB_PORT,
        assets_dir="assets",
    )
