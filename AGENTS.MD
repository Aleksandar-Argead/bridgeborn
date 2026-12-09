# AGENTS.md — Bridgeborn

## Project Overview

Bridgeborn is a mobile-first RPG-style learning game for developers.  
Players enter skills they already know, each with a level, plus experience, a domain, and a goal. A goal can be a role, a project, or a new stack. The app generates zones and questlines that teach the target stack/domain through Warcraft-style text dialogs and miniboss mini-games.

**Stack**: Python + Flet (web, iOS, and Android, mobile-first)  
**LLM**: Grok (structured output, called from the client)  
**Persistence**: A roster in shared preferences. Each character owns a world and progress. Browser local storage on web, app preferences on iOS and Android.  
**Target**: Flet web app plus native iOS and Android, mobile-first layout

## Core Rules for Agents

- Keep everything client-side. No FastAPI, no backend, no database.
- Mobile-first. Design and implement for small screens first.
- Persist characters in shared preferences (local storage on web). One key lists the characters, their profiles, and their progress. Each world is its own key. Do not add a server, file database, or SQLite unless explicitly asked.
- Start with one mini-game type. Build the system so more types can be added later in the hackathon if the core loop is done and time remains.
- Pure text dialogs only. No NPC portraits or heavy assets.
- Prefer clear, readable code over clever abstractions.
- All LLM calls must use structured output (Pydantic models).

## World Model

- **Zone**: Major topic. Has a name, description, and level range (min_level, max_level).
- **Questline**: One focused concept inside a zone (e.g. "useState").
- **Teaching Quest**: Pure text dialog with an NPC. Multiple per questline.
- **Miniboss**: Final challenge of a questline. Contains one or more mini-games.
- Player can enter any zone at or above its minimum level, including one they have outgrown. A zone above their level stays shut. An uncleared zone still waits until the previous zone is cleared.

## MVP Scope (Do Not Exceed Without Asking)

- Generate 2 zones
- 3–4 questlines total
- Each questline: 2–3 teaching dialogs + 1 miniboss
- One working mini-game type first; add more only after the core loop works, if hackathon time remains
- Mobile-first Flet UI, also built for iOS and Android
- Progress persisted in local storage
- Familiarity anchors in teaching text when relevant

## Out of Scope

- Server-side, file, or SQLite persistence
- Extra mini-game types before the first one and the core loop work
- NPC images or complex map rendering
- Accounts, auth, or backend
- Desktop-first layouts

## Suggested Structure

```

bridgeborn/
├── main.py # Flet app entry
├── models.py # Pydantic models for world, zones, quests, mini-games
├── generator.py # LLM prompt + Grok call + parsing
├── state.py # Player state in local storage (level, XP, completed quests)
├── ui/
│   ├── host.py # What a screen may ask the shell (go, save, toast)
│   ├── theme.py # Shared dark palette
│   ├── widgets.py # Shared mobile-first layout helpers
│   ├── onboarding/ # stack, domain, goal, lack, character
│   ├── start.py # Edit an existing profile
│   ├── zones.py # Zones screen and one zone screen
│   ├── questline.py # Questline screen
│   ├── dialog.py # Teaching dialog screen
│   └── miniboss.py # Miniboss screen
└── assets/ # Minimal (icons only if needed)

```

## Coding Conventions

- Use type hints everywhere.
- Pydantic v2 models for all LLM output and game state.
- Flet controls should be built in small, reusable functions.
- Keep UI mobile-first: single column, large tap targets, readable text.
- Environment variable for Grok API key (never hardcode).
- Fail gracefully if the LLM returns malformed output (retry once, then show error).

## Key Models (implement these first)

- `Zone`
- `Questline`
- `TeachingDialog`
- `Miniboss`
- `MiniGame` (base + one concrete type)
- `PlayerState`
- `World` (contains zones)

## Generation Requirements

The generator must return a fully structured `World` that respects:

- Level ranges on zones
- 2–3 teaching dialogs per questline
- Familiarity anchors when the concept relates to the player’s current skills
- One miniboss per questline with at least one mini-game payload

## When Adding Features

1. Update models first.
2. Update the generator prompt and parsing.
3. Add the UI screen.
4. Keep the MVP constraints unless the human explicitly expands scope.

## Demo Success Criteria

A user can:

1. Enter leveled skills, experience, a domain, and a goal
2. See zones with level ranges
3. Enter an allowed zone
4. Play through a questline (teaching dialogs)
5. Beat the miniboss mini-game
6. Gain XP and level up
7. Access a higher-level zone
8. Refresh or reopen the app and continue the same session
