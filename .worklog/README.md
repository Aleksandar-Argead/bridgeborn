# Work log

Decisions are one file each: `.worklog/D1.md`, `.worklog/D2.md`, and so on. Log a decision in the same commit that first carries it out, and end that commit with a `Decision: D1` trailer. Next id is D35.

## About your build

|                                 |                                                        |
| ------------------------------- | ------------------------------------------------------ |
| Stack you built in              | Python + Flet                                          |
| Interface (API, CLI, UI, other) | UI, Flet web plus native iOS and Android, mobile-first |
| Coding agent(s) and model(s)    | Delta, Grok 4.7                                        |
| LLM used in the agent feature   | Grok, structured output, called from the client        |
| Extensions built, if any        | None yet                                               |

## Decisions

- [D1](D1.md). Teach the five capabilities as an RPG, not a dashboard
- [D2](D2.md). Build a client-side Flet web app
- [D3](D3.md). Keep the session in local storage
- [D4](D4.md). Call Grok with structured output
- [D5](D5.md). Ship one mini-game, keep the set expandable
- [D6](D6.md). First miniboss is multiple choice
- [D7](D7.md). Fixed XP, and a zone opens only inside its level band
- [D8](D8.md). One Flet app for web, iOS, and Android
- [D9](D9.md). Navigate with Flet's view stack
- [D10](D10.md). One roster, a world per character
- [D11](D11.md). Open on a lobby, then onboarding or the character list
- [D12](D12.md). Name the world first, write a quest when it is opened
- [D13](D13.md). Four zones, a prewritten cast, unlock in order
- [D14](D14.md). Talk to a person, then open their quest
- [D15](D15.md). Connect the Grok calls
- [D16](D16.md). Character list in one key, each world in its own
- [D17](D17.md). Character settings cannot change skills, domain, or goal
- [D18](D18.md). Preload level 1 quests, then level 2 after four clears
- [D19](D19.md). A quest sits with the person who gives it
- [D20](D20.md). An accepted quest leaves the giver
- [D21](D21.md). Reading waits until the quest is on the log
- [D22](D22.md). A lesson can carry a code block
- [D23](D23.md). A debug button regenerates one layer
- [D24](D24.md). The lesson card fills the screen and scrolls
- [D25](D25.md). A skill keeps a level, and the profile keeps experience
- [D26](D26.md). The Lack chooses the four skills on the road
- [D27](D27.md). The four gaps are the four zones
- [D28](D28.md). The road changes from the quest log, after a confirm sheet
- [D29](D29.md). Skills share a zone, and more skills can open more zones
- [D30](D30.md). The Lack asks Grok with low reasoning
- [D31](D31.md). The forge writes the opening quests
- [D32](D32.md). A failed forge retries only the step that stopped
- [D33](D33.md). Forge tips are a fixed list, rotated every five seconds
- [D34](D34.md). A player can return to a zone they have outgrown
