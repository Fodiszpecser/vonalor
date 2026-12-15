# Vonalőr by Fődiszpécser

**VONALŐR — Fődiszpécser** is a read-only openOMSI telemetry + AI Overlord dispatch & driver-grading WebUI.

It is designed for a tablet / phone / second monitor on LAN and styled like a plain, real-world BKK FUTÁR / EMKE bus on-board terminal (flat dark UI, no audio, no sci-fi effects).

## What it does

- Receives **read-only** UDP telemetry from an openOMSI Lua plugin (`plugin/futar_bridge.lua`) every 1 second.
- Shows live route/bus/delay/progress/stop telemetry in a WebUI.
- Uses the NVIDIA NIM API (`moonshotai/kimi-k3.1-pro` by default) as a strict dispatcher/inspector (**only on decision/grading gates**).
- Stores config, driver dossier, and grading history locally in `data/`.

## Core safety / behavior rules (implemented)

- **Read-only plugin:** no OMSI state mutation, no in-game UI drawing.
- **No audio at all:** no `<audio>`, no Web Audio API, no beeps/chimes.
- **AI is called only when required:**
  1. 50% runtime delay trigger (after driver picks delay reason)
  2. Driver-reported breakdown/incident
  3. Grading (automatic on cancelled/aborted route resolution, or manual "End shift / Grade")
- **No AI calls** for passive telemetry streaming, reminders, 30s delay flash re-prompts, or local custom stop selection.
- **Stop dwell time is never penalized/measured** by the grader (driver may hold at stops to burn early time).

## Project structure

```text
vonalor/
  .env.example
  .env
  .gitignore
  README.md
  plugin/
    futar_bridge.lua
  backend/
    __init__.py
    main.py
    config.py
    telemetry_engine.py
    ai_client.py
    profile_store.py
    models.py
    requirements.txt
    locales/
      hu.json
      en.json
  frontend/
    index.html
    styles.css
    app.js
  data/                # created automatically at runtime (ignored by git)
    config.json
    driver_profile.json
    sessions.db
```

## 1) Install & run (backend)

### Prerequisites
- Python 3.10+ (recommended)
- openOMSI with plugin support (for the Lua bridge)
- Network access to NVIDIA NIM API (only needed for AI decisions/grading; fallback works without it)

### Setup

From the `vonalor/` folder:

```bash
python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Windows (cmd)
# .venv\Scripts\activate.bat

pip install -r backend/requirements.txt
```

### Configure API key (regenerated key)

1. Open `.env` and replace:
   ```env
   NVIDIA_API_KEY=PASTE_REGENERATED_NVIDIA_KEY_HERE
   ```
   with your regenerated NVIDIA API key.
2. Keep `.env` private (already ignored by `.gitignore`).

You can also set/update the key later in the WebUI **Beállítások / Settings** tab.  
The backend stores runtime settings in `data/config.json` (local file, also ignored by git).

## 2) Copy the openOMSI plugin

Copy this file into your openOMSI plugins folder:

- Source: `plugin/futar_bridge.lua`
- Destination: your openOMSI `plugins/` folder (same as other Lua plugins)

The plugin:
- reads telemetry variables safely (with fallbacks)
- serializes JSON in pure Lua (no external libraries)
- sends UDP JSON to `127.0.0.1:9876` every `1.0s`
- is strictly read-only

## 3) Start the server

From the `vonalor/` folder (with venv activated):

```bash
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8080
```

The app serves:
- WebUI: `http://localhost:8080`
- WebSocket: `ws://<host>:8080/ws`
- UDP listener (OMSI plugin): `0.0.0.0:9876`

## 4) Open on tablet / second monitor (LAN)

1. Find your PC LAN IP (Windows example):
   ```powershell
   ipconfig
   ```
2. On your tablet/phone/second monitor (same LAN), open:
   ```
   http://<PC-LAN-IP>:8080
   ```
   Example: `http://192.168.1.50:8080`

Make sure Windows firewall allows inbound access to port `8080` (and UDP `9876` is local for OMSI on the same PC).

## WebUI tabs

- **Terminál**: live telemetry, delay-reason prompt, AI dispatch decision, incident buttons, event log
- **Sofőr akta**: persistent driver dossier + grade history
- **Beállítások**: NVIDIA API settings, model, reasoning effort, language, thresholds, profile reset
- **Telemetria**: raw latest UDP JSON packet (for variable mapping/debug)

## AI decision gates (only these)

1. **50% delay trigger**
   - When `delay_sec >= 0.5 * scheduled_runtime_sec` (once per trip), UI asks for delay reason (`Forgalom` / `Lassú haladás`)
   - AI is called only after the driver selects a reason
   - If unanswered for 30s, the UI flashes red/white and re-asks every 30s (no AI call)

2. **Driver-reported incident**
   - Preset buttons or custom incident text + optional note
   - One AI call for directive

3. **Grading**
   - Automatic when a cancelled/aborted route is resolved (`Új járat` / `Telephelyen` / action button)
   - Manual via **"Műszak vége / Értékelés"**

## Local fallback behavior

If the NVIDIA API key is missing/placeholder, the API times out, or the response is invalid JSON:
- the backend uses a deterministic local rule-based fallback
- the same response schema is returned with `fallback_used: true`
- the app continues running (no crash)

## Notes on privacy / GitHub safety

- `.env` is ignored by git (real key stays local)
- `.env.example` is safe to commit
- `data/` (config/profile/db) is ignored by git
- No API key is hardcoded in source files

## Troubleshooting

- **No telemetry in UI**
  - Confirm `futar_bridge.lua` is in the OMSI `plugins/` folder and OMSI is running
  - Check the `Telemetria` tab for the latest UDP packet
  - Verify UDP port matches (`9876` by default)
- **AI fallback used**
  - Set a valid regenerated NVIDIA key in `.env` or Settings
  - Check `NVIDIA_BASE_URL` and model name
  - `REASONING_EFFORT` can be blank for non-reasoning models
- **Tablet cannot connect**
  - Use PC LAN IP, not `localhost`
  - Allow port `8080` through Windows Firewall

## License / usage

Internal/local project scaffold. Add your preferred license if you plan to publish.
