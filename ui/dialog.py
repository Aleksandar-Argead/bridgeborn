"""One teaching dialog."""

import flet as ft

from models import TeachingDialog
from ui.widgets import Action, bind, body, heading, primary_button, screen, text_button


def build_dialog(
    dialog: TeachingDialog,
    index: int,
    total: int,
    already_read: bool,
    on_continue: Action,
    on_back: Action,
) -> ft.Control:
    controls: list[ft.Control] = [
        body(f"Lesson {index + 1} of {total}", muted=True),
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
    controls.append(primary_button(label, bind(on_continue)))
    if not already_read:
        controls.append(text_button("Back without saving", bind(on_back)))
    return screen(*controls)
