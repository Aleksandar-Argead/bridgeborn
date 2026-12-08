"""How one piece of a lesson is drawn.

Prose stays a sentence. A code block is set in Source Code Pro, with its
language on the line above, so a sample does not read as more narration.
A long line scrolls sideways instead of wrapping into the sentence.
"""

import flet as ft

from models import DialogBlock
from ui.theme import CONTAINER_HIGH, ON_SURFACE, OUTLINE_VARIANT, PRIMARY
from ui.world import MONO


def lesson_block(block: DialogBlock) -> ft.Control:
    if not block.language:
        return ft.Text(block.text, size=16, selectable=True, color=ON_SURFACE)
    return ft.Container(
        padding=12,
        border_radius=8,
        bgcolor=CONTAINER_HIGH,
        border=ft.Border.all(1, OUTLINE_VARIANT),
        content=ft.Column(
            spacing=8,
            controls=[
                ft.Text(
                    block.language,
                    size=11,
                    weight=ft.FontWeight.W_600,
                    color=PRIMARY,
                    font_family=MONO,
                ),
                ft.Row(
                    scroll=ft.ScrollMode.AUTO,
                    controls=[
                        ft.Text(
                            block.text,
                            size=13,
                            selectable=True,
                            no_wrap=True,
                            color=ON_SURFACE,
                            font_family=MONO,
                        )
                    ],
                ),
            ],
        ),
    )
