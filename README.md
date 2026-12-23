# Cypher

A Jarvis-style voice assistant dashboard. Single-file frontend (`index.html`), no build step.

## Features
- Animated orb with idle, listening, thinking, speaking and error states
- Voice input and the "Hey Cypher" wake word (Chrome or Edge, needs https or localhost)
- Spoken replies with a voice and style picker
- Live panels: intelligence feed, system rings, LLM status, weather, location, network
- Side panels for Tasks, Memory, Conversations, Tools and Workflows
- Quick commands, search, notifications and an executive briefing

## Run it
Open `index.html` through a local server (the microphone does not work from a plain file):

    python3 -m http.server 8080

Then visit http://localhost:8080

## Connect your backend
Near the end of `index.html`, edit the `window.CYPHER` settings:

    api:   'http://localhost:8000'   // your server address
    token: ''                        // optional bearer token (never commit a real one)

Expected JSON endpoints (all optional, missing ones fall back to demo data):

| Method | Path | Returns |
|---|---|---|
| POST | /chat | `{reply}` for `{message, context, history}` |
| GET | /feed | `[{title, tag, sub}]` |
| GET | /models | `[{name, status}]` |
| GET | /system | `{cpu, ram, disk, battery?, cores?, ram_gb?}` |
| GET | /context | `{city, state, temp_c, condition}` |
| GET | /counts | `{tasks, conversations, tools}` |
| GET | /briefing | `{text}` |
| GET | /search?q= | `[{title, sub, badge?}]` |
| GET | /list/{tasks,memory,conversations,tools,workflows,calendar} | `[{id?, title, sub, badge?}]` |
| POST | /command | `{reply?}` for `{command, ...}` |

Your backend must allow CORS from the page address and use https when the page is served over https.

## Publish with GitHub Pages
Settings > Pages > Branch: `main` / root > Save.
