"""Current domain. Second onboarding screen."""

from collections.abc import Awaitable, Callable

import flet as ft

from ui.host import Host
from ui.onboarding.parts import (
    GOAL,
    STACK,
    answer_field,
    chip,
    chip_row,
    remember,
    step_copy,
    step_error,
    step_footer,
    step_header,
)

DOMAIN_CHIPS = (
    ("B2B SaaS", "B2B SaaS marketing and interactive pages"),
    ("Fintech", "Fintech payment processing"),
    ("E-commerce", "E-commerce storefronts"),
    ("Healthcare", "Healthcare operations analytics"),
)


class DomainScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        if load_error and not host.draft.error:
            host.draft.error = load_error

    def build(self) -> ft.Control:
        chips = [chip(label, self._choose(value)) for label, value in DOMAIN_CHIPS]
        middle: list[ft.Control] = [
            step_copy(
                "Step 2 · Realm",
                "Where have you built?",
                "Quest scenarios adapt to the kind of systems you know best.",
            ),
            chip_row(chips, caption="Common domains"),
            answer_field(
                "Current domain or industry",
                "B2B SaaS storefronts",
                self.host.draft.domain,
                remember(self._set_domain),
            ),
            answer_field(
                "Experience",
                "Three years shipping APIs",
                self.host.draft.experience,
                remember(self._set_experience),
            ),
        ]
        bottom: list[ft.Control] = [
            step_error(self.host.draft.error),
            step_footer(1, on_back=self._back, on_next=self._next),
        ]
        return ft.Column(
            expand=True,
            spacing=0,
            controls=[
                step_header(2),
                ft.Container(
                    expand=True,
                    padding=ft.Padding.symmetric(horizontal=16),
                    content=ft.Column(
                        expand=True,
                        scroll=ft.ScrollMode.AUTO,
                        spacing=16,
                        controls=middle,
                    ),
                ),
                ft.Column(spacing=8, controls=bottom),
            ],
        )

    def _set_domain(self, value: str) -> None:
        self.host.draft.domain = value

    def _set_experience(self, value: str) -> None:
        self.host.draft.experience = value

    def _choose(self, value: str) -> Callable[[], Awaitable[None]]:
        async def choose() -> None:
            self.host.draft.domain = value
            self.host.refresh()

        return choose

    async def _back(self) -> None:
        self.host.draft.error = None
        await self.host.go(STACK)

    async def _next(self) -> None:
        if not self.host.draft.domain.strip():
            self.host.draft.error = "Name the domain you know."
            self.host.refresh()
            return
        if not self.host.draft.experience.strip():
            self.host.draft.error = "Add your experience."
            self.host.refresh()
            return
        self.host.draft.error = None
        await self.host.go(GOAL)
