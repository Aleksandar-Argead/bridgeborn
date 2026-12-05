"""One questline: teaching dialogs, then the miniboss."""

from collections.abc import Awaitable, Callable

import flet as ft

from models import Progress, Questline
from ui.widgets import Action, bind, body, card, heading, primary_button, screen, text_button

OpenDialog = Callable[[int], Awaitable[None]]


def build_questline(
    questline: Questline,
    progress: Progress,
    on_open_dialog: OpenDialog,
    on_open_miniboss: Action,
    on_back: Action,
) -> ft.Control:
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
                await on_open_dialog(dialog_index)

        controls.append(
            card(
                ft.Text(f"{index}. {dialog.npc_name}", size=18, weight=ft.FontWeight.W_600),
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
            bind(on_open_miniboss),
            disabled=not boss_ready,
        )
    )
    controls.append(text_button("Back to the zone", bind(on_back)))
    return screen(*controls)
