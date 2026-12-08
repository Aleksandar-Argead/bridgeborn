"""One teaching dialog."""

import flet as ft

from models import DIALOG_XP, Questline, TeachingDialog
from ui.host import Host
from ui.widgets import bind, body, heading, primary_button, screen, text_button


class DialogScreen:
    def __init__(self, host: Host, zone_id: str, questline_id: str, index: int) -> None:
        self.host = host
        self.zone_id = zone_id
        self.questline_id = questline_id
        self.index = index

    def build(self) -> ft.Control:
        found = self._dialog()
        if found is None:
            return screen(body("That lesson is not in this world."))
        questline, dialog = found
        already_read = dialog.id in self.host.session.progress.completed_dialog_ids  # type: ignore[union-attr]
        controls: list[ft.Control] = [
            body(f"Lesson {self.index + 1} of {len(questline.dialogs)}", muted=True),
            heading(dialog.npc_name),
        ]
        if dialog.familiarity_anchor:
            controls.append(
                ft.Text(
                    dialog.familiarity_anchor,
                    size=16,
                    italic=True,
                    selectable=True,
                    color=ft.Colors.ON_SURFACE_VARIANT,
                )
            )
        controls.extend(body(paragraph) for paragraph in dialog.paragraphs)
        label = "Back to the questline" if already_read else "Mark as read"
        controls.append(primary_button(label, bind(self.finish)))
        if not already_read:
            controls.append(text_button("Back without saving", bind(self._back)))
        return screen(*controls)

    async def finish(self) -> None:
        found = self._dialog()
        if found is None or self.host.session is None:
            await self._back()
            return
        _, dialog = found
        # Progress only. A quest written in the background lives on this same
        # session, and putting the whole session back would drop it.
        progress = self.host.session.progress.model_copy(deep=True)
        try:
            gained = self.host.session.complete_dialog(dialog.id)
        except KeyError:
            self.host.toast("That lesson is not in this world.")
            return
        if not await self.host.save_session():
            self.host.session.progress = progress
            self.host.refresh()
            return
        if gained:
            self.host.toast(f"+{DIALOG_XP} XP")
        await self._back()

    async def _back(self) -> None:
        await self.host.go(self.host.play(f"/zone/{self.zone_id}/{self.questline_id}"))

    def _dialog(self) -> tuple[Questline, TeachingDialog] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            _, questline = session.find_questline(self.questline_id)
        except KeyError:
            return None
        if not 0 <= self.index < len(questline.dialogs):
            return None
        return questline, questline.dialogs[self.index]
