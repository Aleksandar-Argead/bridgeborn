"""Profile screen: skills, domain, and goal."""

import flet as ft
from pydantic import ValidationError

from models import PlayerProfile, parse_skill_list
from ui.host import Host
from ui.widgets import bind, body, heading, notice, primary_button, screen, text_button


class StartScreen:
    def __init__(self, host: Host, load_error: str | None = None) -> None:
        self.host = host
        self.load_error = load_error

    def build(self) -> ft.Control:
        profile = self.host.session.profile if self.host.session else None
        name = ft.TextField(
            label="Name",
            hint_text="Ada",
            value=self._name(),
            text_size=16,
        )
        skills = ft.TextField(
            label="Skills you have",
            hint_text="TypeScript, React",
            value=", ".join(profile.skills) if profile else "",
            text_size=16,
        )
        domain = ft.TextField(
            label="Domain you know",
            hint_text="Frontend web",
            value=profile.domain if profile else "",
            text_size=16,
        )
        goal = ft.TextField(
            label="Goal",
            hint_text="Learn enough Rust to ship a small service",
            value=profile.goal if profile else "",
            multiline=True,
            min_lines=2,
            max_lines=4,
            text_size=16,
        )
        error_text = notice(self.load_error or "")
        error_text.visible = bool(self.load_error)

        async def save(_: ft.ControlEvent) -> None:
            message = await self.save_profile(
                name.value, skills.value, domain.value, goal.value
            )
            error_text.value = message or ""
            error_text.visible = bool(message)

        controls: list[ft.Control] = [
            heading("Who is crossing?" if profile is None else "Bridgeborn"),
            body(
                "Name the character. Skills, a domain, and a goal. Their world starts empty."
                if profile is None
                else "A zone, a conversation, a miniboss. Then the next level."
            ),
        ]
        if profile is not None:
            controls.append(
                body("Saving updates your profile. The world stays.", muted=True)
            )
        controls.extend([name, skills, domain, goal, error_text])
        controls.append(
            primary_button("Save profile" if profile else "Enter the world", save)
        )
        if self.host.session is not None:
            controls.append(text_button("Back to zones", bind(self._back)))
        if self.load_error:
            controls.append(
                text_button(
                    "Clear the unreadable session", bind(self.host.clear_session)
                )
            )
        return screen(*controls)

    async def save_profile(
        self, name_raw: str, skills_raw: str, domain: str, goal: str
    ) -> str | None:
        name = name_raw.strip()
        skills = parse_skill_list(skills_raw)
        domain = domain.strip()
        goal = goal.strip()
        if not name or not skills or not domain or not goal:
            return "Name the character, then enter a skill, a domain, and a goal."
        try:
            profile = PlayerProfile(skills=skills, domain=domain, goal=goal)
        except ValidationError:
            return "That profile is missing something. Check the fields."
        if self.host.session is None:
            self.host.roster.add(name, profile)
        else:
            character = self.host.roster.active()
            if character is None:
                return "That character is no longer on this device."
            character.name = name
            self.host.session.profile = profile
        if not await self.host.save_session():
            return "This device did not save the character."
        self.load_error = None
        await self.host.go(self.host.play(""))
        return None

    def _name(self) -> str:
        character = self.host.roster.active()
        return character.name if character and self.host.session else ""

    async def _back(self) -> None:
        await self.host.go(self.host.play(""))
