"""Miniboss screen for the multiple-choice game."""

import flet as ft

from models import MINIBOSS_XP, Miniboss, MultipleChoiceGame
from ui.host import Host
from ui.widgets import bind, body, heading, notice, screen, text_button


class MinibossScreen:
    def __init__(self, host: Host, zone_id: str, questline_id: str) -> None:
        self.host = host
        self.zone_id = zone_id
        self.questline_id = questline_id

    def build(self) -> ft.Control:
        miniboss = self._miniboss()
        if miniboss is None or self.host.session is None:
            return screen(body("That miniboss is not in this world."))
        already_cleared = (
            miniboss.id in self.host.session.progress.completed_miniboss_ids
        )
        solved = {game.id for game in miniboss.games} if already_cleared else set()
        feedbacks = {game.id: body("") for game in miniboss.games}
        choice_rows: dict[str, list[ft.Button]] = {}
        back = text_button("Back to the questline", bind(self._back))
        back.visible = already_cleared

        def show_solved(game: MultipleChoiceGame) -> None:
            feedbacks[game.id].value = game.explanation
            feedbacks[game.id].color = None
            for button in choice_rows.get(game.id, []):
                button.disabled = True

        async def choose(game: MultipleChoiceGame, choice_id: str) -> None:
            if game.id in solved:
                return
            feedback = feedbacks[game.id]
            if choice_id != game.correct_choice_id:
                feedback.value = "Not quite. Try another answer."
                feedback.color = ft.Colors.ERROR
                return
            solved.add(game.id)
            show_solved(game)
            if len(solved) == len(miniboss.games):
                saved = await self.clear()
                if not saved:
                    solved.remove(game.id)
                    feedbacks[
                        game.id
                    ].value = "That win was not saved. Try the answer again."
                    feedbacks[game.id].color = ft.Colors.ERROR
                    for button in choice_rows[game.id]:
                        button.disabled = False
                    return
                back.visible = True

        controls: list[ft.Control] = [
            heading(miniboss.name),
            body(miniboss.intro),
        ]
        for game in miniboss.games:
            if not isinstance(game, MultipleChoiceGame):
                controls.append(notice("This challenge type is not playable yet."))
                continue
            buttons: list[ft.Button] = []
            choice_rows[game.id] = buttons
            controls.append(body(game.prompt))
            for choice in game.choices:

                async def pick(
                    _: ft.ControlEvent,
                    current: MultipleChoiceGame = game,
                    choice_id: str = choice.id,
                ) -> None:
                    await choose(current, choice_id)

                button = ft.Button(
                    content=choice.text, height=48, expand=True, on_click=pick
                )
                buttons.append(button)
                controls.append(ft.Row(controls=[button]))
            controls.append(feedbacks[game.id])
            if game.id in solved:
                show_solved(game)

        controls.append(back)
        return screen(*controls)

    async def clear(self) -> bool:
        miniboss = self._miniboss()
        if miniboss is None or self.host.session is None:
            return False
        # Progress only. A quest written in the background lives on this same
        # session, and putting the whole session back would drop it.
        progress = self.host.session.progress.model_copy(deep=True)
        try:
            gained = self.host.session.complete_miniboss(miniboss.id)
        except KeyError:
            self.host.toast("That miniboss is not in this world.")
            return False
        if not await self.host.save_session():
            self.host.session.progress = progress
            self.host.refresh()
            return False
        self.host.consider_preload()
        if gained:
            self.host.toast(f"+{MINIBOSS_XP} XP")
        return True

    async def _back(self) -> None:
        await self.host.go(self.host.play(f"/zone/{self.zone_id}/{self.questline_id}"))

    def _miniboss(self) -> Miniboss | None:
        session = self.host.session
        if session is None or session.world is None:
            return None
        try:
            _, questline = session.find_questline(self.questline_id)
        except KeyError:
            return None
        return questline.miniboss
