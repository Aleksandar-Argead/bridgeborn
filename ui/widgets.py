"""Small layout helpers shared by the screens."""

from collections.abc import Awaitable, Callable
from inspect import isawaitable

import flet as ft

Click = Callable[[ft.ControlEvent], Awaitable[None] | None]
Action = Callable[[], Awaitable[None] | None]


def bind(action: Action) -> Callable[[ft.ControlEvent], Awaitable[None]]:
    """Flet only awaits the handler itself, not a coroutine a lambda returns."""

    async def handle(_: ft.ControlEvent) -> None:
        result = action()
        if isawaitable(result):
            await result

    return handle


def heading(text: str) -> ft.Text:
    return ft.Text(text, size=28, weight=ft.FontWeight.W_600)


def body(text: str, *, muted: bool = False) -> ft.Text:
    return ft.Text(
        text,
        size=16,
        selectable=True,
        color=ft.Colors.ON_SURFACE_VARIANT if muted else None,
    )


def notice(text: str) -> ft.Text:
    return ft.Text(text, size=16, color=ft.Colors.ERROR, selectable=True)


def primary_button(label: str, on_click: Click, *, disabled: bool = False) -> ft.Row:
    return ft.Row(
        controls=[
            ft.Button(
                content=label,
                height=48,
                expand=True,
                disabled=disabled,
                on_click=on_click,
            )
        ]
    )


def text_button(label: str, on_click: Click) -> ft.Row:
    return ft.Row(
        controls=[ft.TextButton(content=label, on_click=on_click)]
    )


def card(*controls: ft.Control, on_click: Click | None = None) -> ft.Container:
    return ft.Container(
        padding=16,
        border_radius=12,
        bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
        on_click=on_click,
        content=ft.Column(spacing=6, controls=list(controls)),
    )


def screen(*controls: ft.Control) -> ft.Column:
    return ft.Column(
        spacing=16,
        horizontal_alignment=ft.CrossAxisAlignment.STRETCH,
        controls=list(controls),
    )
