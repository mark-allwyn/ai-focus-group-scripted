
# Focus Group – Moderator & Personas

A Streamlit app for running simulated focus groups with a moderator and multiple personas.  
Design a discussion guide, edit personas, run a session, and export the transcript.

---

## Highlights

- **Env-only configuration**: uses `.env` or shell env vars; no `st.secrets`.
- **Stable OpenAI calls**: HTTP-only client via `requests` (no SDK required).
- **Optional web tools**: Tavily search for quick lookups (if `TAVILY_API_KEY` is set).
- **Script Designer**: build and edit guides with token variables (e.g. `{BRAND}`).
- **Personas Editor**: inline editing, import/export as JSON.
- **Transcript export**: CSV/Markdown/JSON.

---

## Requirements

- Python **3.10+**
- pip / virtualenv (or uv/poetry if you prefer)
- OpenAI API key

---

## Quick Start

```bash
# 1) Create and activate a venv
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

# 2) Install dependencies
pip install -r requirements.txt

# 3) Add a .env file in the project root (see sample below)
# 4) Run the app
streamlit run app.py
````

### `.env` sample

```ini
# Required
OPENAI_API_KEY=sk-...

# Optional
# Base URL for compatible OpenAI endpoints (leave default for api.openai.com)
# OPENAI_BASE_URL=https://api.openai.com/v1
# Organization header if you use it
# OPENAI_ORG=org_...

# Optional timeouts/retries for requests client
OPENAI_TIMEOUT=12
OPENAI_RETRIES=1

# Enable web tools (optional)
TAVILY_API_KEY=tvly_...

# Branding / session defaults (optional; used by prompts)
MODERATOR_NAME=Moderator
AGENCY_NAME=Allwyn Research
TOPIC=New lottery product test
BRAND=Allwyn
PRODUCT=Instant Win
```

> The app reads configuration exclusively from env vars (via `.env` or your shell).
> **Do not** rely on `st.secrets` or `secrets.toml`.

---

## Running the App

1. **Upload Plan**
   Upload a `.json` focus-group plan or download the active plan for editing elsewhere.

2. **Script Designer**
   Create or edit sections and steps. You can reference tokens (e.g., `{BRAND}`) that are substituted at runtime from `variables` and `stimuli` blocks in your plan JSON.

3. **Run Session**
   Click **Start Session** to simulate.

   * OpenAI preflight uses a plain HTTP call to verify your key and connectivity.
   * If `TAVILY_API_KEY` is not set, web lookups are simply skipped.

4. **Personas**
   Edit personas inline, save them to `personas.json`, or import from a JSON file.

5. **Transcript**
   Review the session transcript and export it.

6. **Tutorial**
   Short usage tips and setup reminders.

---

## File Overview

```
app.py               # Streamlit UI and orchestration
agents.py            # HTTP-only OpenAI client and agent orchestration
designer.py          # Script Designer UI and example plan
plan_editor.py       # Plan data model and helpers (dict <-> plan object)
transcript.py        # Transcript store and exports
web_tools.py         # Optional Tavily-based web_search/web_fetch tools
example.json         # Example plan
personas.json        # Default personas (editable)
security_config.py   # Optional; security-related settings if used
script_parser.py     # Utilities for parsing (if used in your flow)
```

---

## Plan JSON Format

A plan is a JSON object:

```json
{
  "title": "Concept Test",
  "variables": { "BRAND": "Allwyn" },
  "stimuli":   { "CONCEPT": "Instant Win v2" },
  "sections": [
    {
      "name": "Warm-up",
      "minutes": 5,
      "notes": "Short intros",
      "steps": [
        { "type": "moderator_prompt", "text": "Welcome everyone to {BRAND} session." },
        { "type": "round_robin", "question": "Quick introductions: name and last time you played." }
      ]
    },
    {
      "name": "Concept Reactions",
      "minutes": 15,
      "steps": [
        { "type": "read_script", "text": "Here is the concept: {CONCEPT}" },
        { "type": "question", "question": "Initial reactions?" },
        { "type": "reaction_rounds", "turns": 2, "question": "Build on someone else without repeating." }
      ]
    }
  ]
}
```

Supported step `type` values:

* `moderator_prompt`
* `read_script`
* `question`
* `round_robin`
* `open_probe`
* `targeted_probe`
* `reaction_rounds`

**Token substitution**: any `{TOKEN}` found in strings is substituted from `variables` and `stimuli` (guarded against circular references).

**Limits** (enforced for stability):

* ≤ 50 sections per plan
* ≤ 100 steps per section
* Strings trimmed to reasonable lengths

---

## Personas Format

An array of persona objects:

```json
[
  {
    "name": "Alex",
    "bio": "27, tech-savvy early adopter; city-based.",
    "tone": "curious, upbeat"
  },
  {
    "name": "Priya",
    "bio": "38, parent of two; time-poor and value-seeking; suburban.",
    "tone": "practical, considerate"
  }
]
```

Rules:

* 1–20 personas
* `name`: unique, max 50 chars, allowed: letters, digits, space, `_` and `-`
* `bio`: ≤ 500 chars
* `tone`: ≤ 100 chars

---

## OpenAI & Web Tools

* **OpenAI**
  Calls are made via `requests` to `/v1/chat/completions`.
  The app no longer imports or constructs the OpenAI SDK client. This avoids issues like `Client.init(..., proxies=...)`.

  Environment variables used:

  * `OPENAI_API_KEY` (required)
  * `OPENAI_BASE_URL` (optional; defaults to `https://api.openai.com/v1`)
  * `OPENAI_ORG` or `OPENAI_ORGANIZATION` (optional header)
  * `OPENAI_TIMEOUT` (per-request, default `12`)
  * `OPENAI_RETRIES` (client retry loop, default `1`)

* **Web Tools (optional)**
  If `TAVILY_API_KEY` is set, the moderator can call:

  * `web_search(query, max_results=..., search_depth=...)`
  * `web_fetch(url, max_chars=...)`

  If not set, tool calls are skipped gracefully.

---

## Troubleshooting

### “OpenAI preflight failed: Client.init() got an unexpected keyword argument 'proxies'”

This app’s preflight and runtime **do not** use the OpenAI SDK. If you still see this exact message, another module is importing or constructing the SDK at import time.

1. Replace `agents.py` and `web_tools.py` with the versions in this repo (HTTP-only; lazy).

2. Find stray SDK usages:

   ```bash
   grep -R "from openai import OpenAI\|import openai\|Client.init" -n .
   ```

   Remove or lazy-load them (after the preflight), or migrate to the HTTP client.

3. Clear caches and restart:

   ```bash
   find . -name "__pycache__" -type d -exec rm -rf {} +
   pkill -f "streamlit run" || true
   streamlit run app.py
   ```

### Streamlit: `set_page_config() can only be called once...`

`st.set_page_config(...)` must be the **first** Streamlit call in `app.py`.

### Personas import causes repeated refresh

Avoid calling `st.rerun()` after processing the uploaded file. The app tracks a simple signature `(name, size)` to ensure the same upload is processed once.

### Pandas/Streamlit `FutureWarning` about `.fillna(...)`

Harmless; the app sets:

* `pd.set_option("future.no_silent_downcasting", True)`
* filters that specific `FutureWarning`.

### My session never starts

* Confirm `OPENAI_API_KEY` is set.
* Ensure outbound HTTPS to your `OPENAI_BASE_URL`.
* Preflight must show `HTTP 200`; otherwise check any corporate proxy and use standard `HTTPS_PROXY` / `HTTP_PROXY` env vars (respected by `requests`).

---

## Development Notes

* No emojis in UI.
* Sidebar diagnostics were removed; connectivity checks are automatic.
* Secrets files (`secrets.toml`) are not used; config is via env only.

---

## Changelog (2025-08)

* Removed sidebar diagnostics and all emojis.
* Switched to HTTP-only OpenAI client (`agents.py`) and HTTP-only preflight in `app.py`.
* Env-only configuration (no `st.secrets`).
* Fixed `set_page_config` ordering.
* Fixed persona validation regex (`-` escaped).
* Eliminated `st.rerun()` loops on imports; added upload signatures.
* Silenced Streamlit/pandas downcasting warning.

---

## License

Proprietary — Allwyn Group internal project.
Contact: [mark.stent@allwyn.com](mailto:mark.stent@allwyn.com)


