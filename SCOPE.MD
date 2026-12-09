**Bridgeborn — Project Bible**  
_Mobile-first Flet web app_

### Vision

A mobile-first RPG where developers learn a new stack or domain by walking through zones, talking to NPCs, and clearing questlines. Every important concept is a questline that ends in a miniboss.

### Platform

- Flet web, **mobile-first**
- All logic client-side
- LLM: Grok
- Local storage for profile, world, and progress (survives refresh and close)

### Core Loop

1. Player enters current skills, current domain, and goal.
2. App generates a world of zones.
3. Player roams zones they have reached, and can return to ones they have outgrown.
4. Inside a zone they pick a questline.
5. They talk to NPCs (pure text dialog) to learn the topic step by step.
6. They finish the questline by beating a miniboss (mini-game).
7. They gain XP, level up, and unlock higher-level zones.

### World Structure

- **Zones** = major topics (e.g. Hooks, Components, State).
- Each zone has a **level range** (e.g. Lv 1–4).
- Player can freely enter any zone at or above its minimum level, including one they have outgrown. A higher zone stays shut.
- **Questline** = one focused topic inside a zone (e.g. useState).
- A questline contains:
  - 2–3 teaching dialogs
  - 1 miniboss

### Teaching Dialog

- Pure text, Warcraft-style.
- NPC name + multi-paragraph teaching content.
- Optional familiarity anchor (“This is like X from your current stack” or “Unlike Y, this works differently”).
- Continues across multiple quests on the same topic (what it is → how to use it → best practices).

### Miniboss

- Appears at the end of a questline.
- Mini-game system is expandable.
- First build implements **one** mini-game type.
- Architecture must allow adding more during the hackathon if the core loop is done and time remains (fill-in-the-blank, find-the-bug, code blocks, matching, drag-to-order, etc.).

### Progression

- XP from teaching quests and minibosses.
- Level gates zone access.
- Profile, generated world, and progress live in local storage so a refresh or reopen keeps the same session.
- No accounts. Clearing site data is what starts over.
- Simple titles optional.

### MVP Scope (4 days)

- Generate **2 zones**.
- **3–4 questlines** total.
- Each questline = 2–3 teaching dialogs + 1 miniboss.
- One working mini-game first. More types only if the core loop is done and hackathon time remains.
- Mobile-first layout.
- Free roaming in reached zones, including ones the player has outgrown.
- Pure text dialogs.
- Local storage so the session stays stable across refresh and close.

### Explicitly Out of Scope

- Server-side, file, or SQLite persistence
- NPC portraits or heavy art
- Extra mini-game types before the first one and the core loop work
- Complex animated map
- Accounts / auth
- Desktop-first or native mobile packaging

### Success Criteria for Demo

A new user can:

1. Enter skills + domain + goal.
2. See 2 zones with level ranges.
3. Enter a zone and start a questline.
4. Read 2–3 teaching dialogs.
5. Beat a miniboss mini-game.
6. Gain XP and see level progress.
7. Reach a higher-level zone.
8. Refresh or reopen the app and find the same profile, world, and progress.
