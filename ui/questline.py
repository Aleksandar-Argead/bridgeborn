"""One questline: teaching dialogs, then the miniboss."""

import flet as ft

from models import Questline, Session
from ui.host import Host
from ui.widgets import bind, body, card, heading, primary_button, screen, text_button


class QuestlineScreen:
    def __init__(self, host: Host, zone_id: str, questline_id: str) -> None:
        self.host = host
        self.zone_id = zone_id
        self.questline_id = questline_id

    def build(self) -> ft.Control:
        found = self._found()
        if found is None:
            return screen(body("That questline is not in this world."))
        _, questline = found
        progress = self.host.session.progress  # type: ignore[union-attr]
        completed = set(progress.completed_dialog_ids)
        controls: list[ft.Control] = [
            heading(questline.title),
            body(questline.summary),
        ]
        previous_done = True
        for index, dialog in enumerate(questline.dialogs, start=1):
            done = dialog.id in completed
            if done:
                status = "Read"
            elif previous_done:
                status = "Ready"
            else:
                status = "Locked"

            async def open_dialog(
                _: ft.ControlEvent,
                dialog_index: int = index - 1,
                allowed: bool = previous_done,
            ) -> None:
                if allowed:
                    await self.open_dialog(dialog_index)

            controls.append(
                card(
                    ft.Text(
                        f"{index}. {dialog.npc_name}",
                        size=18,
                        weight=ft.FontWeight.W_600,
                    ),
                    body(dialog.paragraphs[0]),
                    body(status, muted=True),
                    on_click=open_dialog if previous_done else None,
                )
            )
            previous_done = done

        boss_ready = all(dialog.id in completed for dialog in questline.dialogs)
        boss_done = questline.miniboss.id in progress.completed_miniboss_ids
        if boss_done:
            boss_label = "Miniboss cleared"
        elif boss_ready:
            boss_label = f"Face {questline.miniboss.name}"
        else:
            boss_label = "Miniboss locked"
        controls.append(
            primary_button(
                boss_label,
                bind(self.open_miniboss),
                disabled=not boss_ready,
            )
        )
        controls.append(text_button("Back to the zone", bind(self._back)))
        return screen(*controls)

    async def open_dialog(self, index: int) -> None:
        found = self._found()
        if found is None:
            self.host.refresh()
            return
        _, questline = found
        if index < 0 or index >= len(questline.dialogs):
            return
        if index > 0:
            previous = questline.dialogs[index - 1]
            completed = self.host.session.progress.completed_dialog_ids  # type: ignore[union-attr]
            if previous.id not in completed:
                self.host.toast("Read the previous lesson first.")
                return
        await self.host.go(
            self.host.play(f"/zone/{self.zone_id}/{self.questline_id}/dialog/{index}")
        )

    async def open_miniboss(self) -> None:
        found = self._found()
        if found is None:
            self.host.refresh()
            return
        _, questline = found
        completed = self.host.session.progress.completed_dialog_ids  # type: ignore[union-attr]
        unfinished = [
            dialog.id for dialog in questline.dialogs if dialog.id not in completed
        ]
        if unfinished:
            self.host.toast("Finish the teaching dialogs first.")
            return
        await self.host.go(
            self.host.play(f"/zone/{self.zone_id}/{self.questline_id}/boss")
        )

    async def _back(self) -> None:
        await self.host.go(self.host.play(f"/zone/{self.zone_id}"))

    def _found(self) -> tuple[Session, Questline] | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            return session.find_questline(self.questline_id)
        except KeyError:
            return None
