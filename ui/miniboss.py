"""Miniboss screen for the multiple-choice game."""

from collections.abc import Awaitable, Callable

import flet as ft

from models import Miniboss, MultipleChoiceGame
from ui.widgets import Action, bind, body, heading, notice, screen, text_button

Cleared = Callable[[], Awaitable[bool]]


def build_miniboss(
    miniboss: Miniboss,
    already_cleared: bool,
    on_cleared: Cleared,
    on_back: Action,
) -> ft.Control:
    solved = {game.id for game in miniboss.games} if already_cleared else set()
    feedbacks = {game.id: body("") for game in miniboss.games}
    choice_rows: dict[str, list[ft.Button]] = {}
    back = text_button("Back to the questline", bind(on_back))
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
            saved = await on_cleared()
            if not saved:
                solved.remove(game.id)
                feedbacks[game.id].value = "That win was not saved. Try the answer again."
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

            button = ft.Button(content=choice.text, height=48, expand=True, on_click=pick)
            buttons.append(button)
            controls.append(ft.Row(controls=[button]))
        controls.append(feedbacks[game.id])
        if game.id in solved:
            show_solved(game)

    controls.append(back)
    return screen(*controls)
