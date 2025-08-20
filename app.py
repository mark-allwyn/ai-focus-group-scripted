# app.py
import os
import re
import json
import uuid
import logging
import warnings
from pathlib import Path
from typing import Dict, Any, List
from datetime import datetime

import streamlit as st
from dotenv import load_dotenv

# First Streamlit call
st.set_page_config(page_title="Focus Group – Moderator & Personas", layout="wide")

# Environment (no st.secrets)
load_dotenv()

# Silence the specific pandas warning Streamlit triggers internally
try:
    import pandas as pd  # noqa: F401
    pd.set_option("future.no_silent_downcasting", True)
except Exception:
    pass

warnings.filterwarnings(
    "ignore",
    message=r".*Downcasting object dtype arrays on \.fillna.*",
    category=FutureWarning,
)

# Reduce noise from agents logger (if present)
logging.getLogger("agents").setLevel(logging.WARNING)

# ---------------- OpenAI preflight via requests ONLY ----------------
def quick_openai_check(timeout_seconds: int = 6) -> tuple[bool, str | None]:
    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        return False, "OPENAI_API_KEY not set"

    base = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    url = f"{base}/chat/completions"
    payload = {
        "model": os.getenv("OPENAI_PREFLIGHT_MODEL", "gpt-4o-mini"),
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 1,
        "temperature": 0.0,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    try:
        import requests  # local import to avoid import-time side effects
        r = requests.post(url, headers=headers, json=payload, timeout=timeout_seconds)
        if r.status_code == 200:
            return True, None
        return False, f"HTTP {r.status_code}: {r.text[:300]}"
    except Exception as e:
        # If you still see "Client.init(..., proxies=...)" here, some OTHER module
        # is constructing an OpenAI Client at import-time. With this file we
        # haven't imported any such module yet.
        return False, str(e)

# ---------------- Token helpers and plan utilities ------------------
INTERACTIVE_TYPES = {"question", "round_robin", "open_probe", "targeted_probe", "reaction_rounds"}
MAX_RECURSION_DEPTH = 10
MAX_TOKEN_LENGTH = 1000
MAX_TOTAL_EXPANSIONS = 100

def deep_copy(d: Dict[str, Any]) -> Dict[str, Any]:
    try:
        json_str = json.dumps(d, ensure_ascii=False)
        if len(json_str) > 10_000_000:
            raise ValueError("Object too large to copy")
        return json.loads(json_str)
    except (TypeError, ValueError):
        import copy
        return copy.deepcopy(d)

TOKEN_RE = re.compile(r"\{(\s*([A-Za-z0-9_]+)\s*)\}")

def _sanitize_token_value(value: Any) -> str:
    if value is None:
        return ""
    s = str(value)
    s = re.sub(r'<script[^>]*>.*?</script>', '', s, flags=re.IGNORECASE | re.DOTALL)
    s = re.sub(r'<style[^>]*>.*?</style>', '', s, flags=re.IGNORECASE | re.DOTALL)
    s = re.sub(r'javascript:', '', s, flags=re.IGNORECASE)
    s = re.sub(r'data:', '', s, flags=re.IGNORECASE)
    s = re.sub(r'\n{3,}', '\n\n', s)
    if len(s) > MAX_TOKEN_LENGTH:
        s = s[:MAX_TOKEN_LENGTH] + "...[truncated]"
    return s

def resolve_tokens_any(obj: Any, tokens: Dict[str, Any], _depth: int = 0, _count: list[int] | None = None) -> Any:
    if _count is None:
        _count = [0]
    if _depth > MAX_RECURSION_DEPTH or _count[0] > MAX_TOTAL_EXPANSIONS:
        return obj
    if isinstance(obj, dict):
        return {k: resolve_tokens_any(v, tokens, _depth + 1, _count) for k, v in obj.items()}
    if isinstance(obj, list):
        return [resolve_tokens_any(x, tokens, _depth + 1, _count) for x in obj]
    if isinstance(obj, str):
        def repl(m):
            _count[0] += 1
            if _count[0] > MAX_TOTAL_EXPANSIONS:
                return m.group(0)
            key = m.group(2)
            return _sanitize_token_value(tokens[key]) if key in tokens else m.group(0)
        return TOKEN_RE.sub(repl, obj)
    return obj

def _detect_circular_references(tokens: Dict[str, Any]) -> bool:
    def has_cycle(key: str, visited: set, rec: set) -> bool:
        if key in rec: return True
        if key in visited: return False
        visited.add(key); rec.add(key)
        value = str(tokens.get(key, ""))
        for (_, ref) in TOKEN_RE.findall(value):
            if ref in tokens and has_cycle(ref, visited, rec):
                return True
        rec.remove(key)
        return False
    visited = set()
    for k in tokens:
        if k not in visited and has_cycle(k, visited, set()):
            return True
    return False

def resolve_tokens(plan: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(plan, dict): return plan
    try:
        src = deep_copy(plan)
    except Exception:
        return plan
    tokens: Dict[str, Any] = {}
    if isinstance(src.get("variables"), dict):
        tokens.update(src.get("variables"))
    if isinstance(src.get("stimuli"), dict):
        tokens.update(src.get("stimuli"))
    if _detect_circular_references(tokens):
        return src
    try:
        return resolve_tokens_any(src, tokens)
    except Exception:
        return src

def compute_step_sequence(plan_dict: Dict[str, Any]) -> List[Dict[str, Any]]:
    seq: List[Dict[str, Any]] = []
    step_counter = 0
    q_counter = 0
    for si, sec in enumerate((plan_dict or {}).get("sections", []) or []):
        sec_name = sec.get("name", f"Section {si+1}")
        sec_minutes = sec.get("minutes")
        sec_notes = sec.get("notes", "")
        sec_step_counter = 0
        sec_q_counter = 0
        for ti, stp in enumerate((sec.get("steps", []) or [])):
            step_counter += 1
            sec_step_counter += 1
            stype = (stp.get("type") or "question").strip()
            question_text = stp.get("content") or stp.get("question") or stp.get("text") or ""
            q_num = None; sec_q_num = None
            if stype in INTERACTIVE_TYPES:
                q_counter += 1; sec_q_counter += 1
                q_num = q_counter; sec_q_num = sec_q_counter
            seq.append({
                "sec_index": si, "sec_number": si + 1, "section_name": sec_name,
                "section_minutes": sec_minutes, "section_notes": sec_notes,
                "section_start": (ti == 0), "step_index": ti, "type": stype,
                "label": f"{sec_name} -> {stype}", "question_text": question_text,
                "step_num": step_counter, "sec_step_num": sec_step_counter,
                "q_num": q_num, "sec_q_num": sec_q_counter if stype in INTERACTIVE_TYPES else None,
            })
    return seq

def plan_stats(d: Dict[str, Any]) -> Dict[str, Any]:
    secs = (d or {}).get("sections", []) or []
    n_secs = len(secs)
    n_steps = sum(len((s or {}).get("steps", []) or []) for s in secs)
    return {"n_secs": n_secs, "n_steps": n_steps}

def strip_speaker_prefix(text: str, speaker: str) -> str:
    if not text or not speaker: return text
    text = re.sub(rf"^\s*\**{re.escape(speaker)}\**\s*$\n?", "", text, flags=re.IGNORECASE)
    text = re.sub(rf"^\s*\**{re.escape(speaker)}\**\s*[:\-–—]\s*", "", text, flags=re.IGNORECASE)
    return text

# ---------------- Session state ----------------
if "ui_salt" not in st.session_state:
    st.session_state.ui_salt = uuid.uuid4().hex[:8]
if "transcript" not in st.session_state:
    from transcript import Transcript  # safe to import
    st.session_state.transcript = Transcript()
if "plan_dict" not in st.session_state:
    st.session_state.plan_dict = None
if "plan_draft" not in st.session_state:
    st.session_state.plan_draft = None
if "last_upload_sig" not in st.session_state:
    st.session_state.last_upload_sig = None
if "personas" not in st.session_state:
    try:
        if Path("personas.json").exists():
            st.session_state.personas = json.loads(Path("personas.json").read_text(encoding="utf-8"))
        else:
            st.session_state.personas = [
                {"name": "Alex", "bio": "27, tech-savvy early adopter; tries new apps; city-based.", "tone": "curious, upbeat"},
                {"name": "Priya", "bio": "38, parent of two; time-poor and value-seeking; suburban.", "tone": "practical, considerate"},
                {"name": "Marco", "bio": "31, gamer; likes instant wins; London.", "tone": "casual, enthusiastic"},
            ]
    except Exception:
        st.session_state.personas = [
            {"name": "Alex", "bio": "27, tech-savvy early adopter; tries new apps; city-based.", "tone": "curious, upbeat"},
            {"name": "Priya", "bio": "38, parent of two; time-poor and value-seeking; suburban.", "tone": "practical, considerate"},
        ]
# Track persona imports so the same file is not reprocessed repeatedly
if "personas_import_sig" not in st.session_state:
    st.session_state.personas_import_sig = None

# ---------------- Sidebar ----------------
with st.sidebar:
    st.caption("Environment")
    ready_openai = bool(os.getenv("OPENAI_API_KEY", ""))
    if not ready_openai:
        st.warning("Set OPENAI_API_KEY in your environment.")
    model = st.selectbox("OpenAI model", ["gpt-4o-mini", "gpt-4o"], index=0, key="model_select")
    st.session_state["model"] = model
    st.session_state["temperature"] = st.slider("Temperature", 0.0, 1.5, 0.7, 0.1, key="temp_slider")
    st.session_state["stream_delay_ms"] = st.slider("UI stream delay (ms per chunk)", 0, 50, 0, 1, key="stream_delay_slider")

# ---------------- Header & Tabs ----------------
st.title("Focus Group – Moderator & Personas")
st.caption("Design scripts, edit plans, run live sessions, and export transcripts.")

tab_upload, tab_designer, tab_run, tab_personas, tab_transcript, tab_tutorial = st.tabs(
    ["Upload Plan", "Script Designer", "Run Session", "Personas", "Transcript", "Tutorial"]
)

# ---------------- Upload Plan ----------------
MAX_FILE_SIZE = 5 * 1024 * 1024
MAX_JSON_DEPTH = 20
MAX_JSON_KEYS = 1000

def _validate_json_structure(obj: Any, depth: int = 0) -> tuple[bool, str]:
    if depth > MAX_JSON_DEPTH: return False, "JSON structure too deep"
    if isinstance(obj, dict):
        if len(obj) > MAX_JSON_KEYS: return False, "Too many keys in JSON object"
        for k, v in obj.items():
            if not isinstance(k, str) or len(k) > 100: return False, "Invalid key format"
            ok, err = _validate_json_structure(v, depth + 1)
            if not ok: return False, err
    elif isinstance(obj, list):
        if len(obj) > 1000: return False, "Array too large"
        for it in obj:
            ok, err = _validate_json_structure(it, depth + 1)
            if not ok: return False, err
    elif isinstance(obj, str):
        if len(obj) > 10000: return False, "String too long"
    return True, ""

def _validate_plan_schema(plan: Dict[str, Any]) -> tuple[bool, str]:
    if not isinstance(plan, dict): return False, "Plan must be a JSON object"
    title = plan.get("title", "")
    if not isinstance(title, str) or len(title) > 200: return False, "Invalid title"
    sections = plan.get("sections", [])
    if not isinstance(sections, list): return False, "Sections must be an array"
    if len(sections) > 50: return False, "Too many sections (max 50)"
    for i, section in enumerate(sections):
        if not isinstance(section, dict): return False, f"Section {i} must be an object"
        sec_name = section.get("name", "")
        if not isinstance(sec_name, str) or len(sec_name) > 200: return False, f"Section {i} name invalid"
        steps = section.get("steps", [])
        if not isinstance(steps, list): return False, f"Section {i} steps must be an array"
        if len(steps) > 100: return False, f"Section {i} has too many steps (max 100)"
        for j, step in enumerate(steps):
            if not isinstance(step, dict): return False, f"Section {i} step {j} must be an object"
            step_type = step.get("type", "")
            allowed = {"question", "round_robin", "open_probe", "targeted_probe", "reaction_rounds", "read_script", "moderator_prompt"}
            if step_type not in allowed:
                return False, f"Section {i} step {j} has invalid type: {step_type}"
    return True, ""

with tab_upload:
    st.subheader("Upload plan (.json)")
    st.caption(f"Maximum file size: {MAX_FILE_SIZE // (1024*1024)}MB")
    up = st.file_uploader("Choose JSON file", type=["json"], key=f"uploader_{st.session_state.ui_salt}")

    if up is not None:
        if up.size > MAX_FILE_SIZE:
            st.error(f"File too large: {up.size:,} bytes (max {MAX_FILE_SIZE:,} bytes)")
        else:
            file_bytes = up.getvalue()
            sig = (up.name, len(file_bytes))
            if sig != st.session_state.last_upload_sig:
                try:
                    text_content = file_bytes.decode("utf-8")
                    uploaded_plan = json.loads(text_content)
                    ok_struct, struct_err = _validate_json_structure(uploaded_plan)
                    if not ok_struct:
                        st.error(f"Invalid file structure: {struct_err}")
                    else:
                        ok_plan, plan_err = _validate_plan_schema(uploaded_plan)
                        if not ok_plan:
                            st.error(f"Invalid plan format: {plan_err}")
                        else:
                            st.session_state.plan_dict = uploaded_plan
                            st.session_state.plan_draft = deep_copy(uploaded_plan)
                            st.session_state.designer_sel_sec = 0
                            st.session_state["sec_ui_nonce"] = st.session_state.get("sec_ui_nonce", 0) + 1
                            st.session_state.last_upload_sig = sig
                            st.success(f"Loaded {up.name} into Script Designer and set as Active Plan.")
                            stats = plan_stats(uploaded_plan)
                            st.info(f"Plan loaded: {stats['n_secs']} sections, {stats['n_steps']} total steps")
                except UnicodeDecodeError:
                    st.error("File encoding error. Please ensure the file is UTF-8.")
                except json.JSONDecodeError as e:
                    st.error(f"Invalid JSON format: {str(e)}")
                except Exception as e:
                    st.error(f"Upload failed: {str(e)}")
            else:
                st.info(f"Using uploaded file: {up.name} (already loaded)")

    if st.session_state.get("plan_dict"):
        st.download_button(
            "Download Active Plan",
            json.dumps(st.session_state["plan_dict"], ensure_ascii=False, indent=2),
            file_name="active_plan.json",
            use_container_width=True,
            key=f"dl_active_{st.session_state.ui_salt}"
        )

# ---------------- Script Designer ----------------
from designer import render_script_designer, example_designer_plan
with tab_designer:
    st.subheader("Script Designer")

    colA, _ = st.columns([1, 4])
    with colA:
        if st.button("Reload from Active Plan", use_container_width=True, key="reload_from_active"):
            if st.session_state.get("plan_dict"):
                st.session_state.plan_draft = deep_copy(st.session_state.plan_dict)
                st.session_state.designer_sel_sec = 0
                st.session_state["sec_ui_nonce"] = st.session_state.get("sec_ui_nonce", 0) + 1
                st.success("Designer reloaded from Active Plan.")

    plan_for_designer = (
        st.session_state.get("plan_draft")
        or st.session_state.get("plan_dict")
        or example_designer_plan()
    )

    edited = render_script_designer(plan_for_designer)

    c1, c2, c3 = st.columns([1, 1, 2])
    with c1:
        if st.button("Save Draft", use_container_width=True):
            st.session_state.plan_draft = deep_copy(edited)
            st.success("Draft saved.")
    with c2:
        if st.button("Set as Active Plan", use_container_width=True):
            st.session_state.plan_dict = deep_copy(edited)
            st.success("Active plan set.")
    with c3:
        st.download_button(
            "Export JSON",
            json.dumps(edited, ensure_ascii=False, indent=2),
            file_name="plan.json",
            use_container_width=True,
            key=f"dl_{st.session_state.ui_salt}"
        )

# ---------------- Run Session ----------------
from plan_editor import dict_to_plan

with tab_run:
    st.subheader("Run")

    # Import web tools lazily to avoid any import-time side effects
    from web_tools import ensure_web_ready
    ready_openai = bool(os.getenv("OPENAI_API_KEY", ""))
    ready_web = ensure_web_ready()

    if not st.session_state.get("plan_dict"):
        st.warning("No plan loaded. Use the Script Designer or Upload Plan, then return here to run.")

    base_plan = deep_copy(st.session_state.get("plan_dict") or {})
    draft = st.session_state.get("plan_draft") or {}
    for k in ("variables", "stimuli"):
        if isinstance(draft.get(k), dict):
            base_plan[k] = draft.get(k)

    resolved = resolve_tokens(base_plan)
    stats = plan_stats(resolved or {})
    seq = compute_step_sequence(resolved or {})

    col_run, col_reset = st.columns([3, 1])
    with col_run:
        start = st.button(
            "Start Session",
            use_container_width=True,
            disabled=not (stats["n_steps"] > 0 and ready_openai),
            help="Runs the Active Plan with the current personas."
        )
    with col_reset:
        if st.button("Reset Session", type="secondary", use_container_width=True):
            from transcript import Transcript
            st.session_state.transcript = Transcript()
            # No st.rerun() — not necessary
            st.success("Session state cleared")

    if not ready_openai:
        st.error("OpenAI key missing — set OPENAI_API_KEY to run a session.")
    elif not ready_web:
        st.info("Web tools disabled (no TAVILY_API_KEY). The session will still run; any web tool calls will be skipped.")

    st.caption(f"Plan summary: {stats['n_steps']} steps across {stats['n_secs']} sections")

    labels_placeholder = st.empty()
    grouped_stream = st.container()

    if start and resolved and seq:
        ok, err = quick_openai_check(timeout_seconds=6)
        if not ok:
            st.error(f"OpenAI preflight failed: {err}")
        else:
            try:
                plan_obj = dict_to_plan(resolved)
            except Exception as e:
                st.error(f"Could not load plan: {e}")
                plan_obj = None

            if plan_obj:
                # Import agents lazily AFTER preflight succeeded
                from agents import ModeratorAgent, PersonaAgent, Orchestrator

                model = st.session_state.get("model", "gpt-4o-mini")
                temperature = st.session_state.get("temperature", 0.7)
                moderator = ModeratorAgent(model=model, temperature=temperature)
                personas = [
                    PersonaAgent(p["name"], p["bio"], p.get("tone", ""), model=model, temperature=temperature)
                    for p in (st.session_state.personas or [])
                ]

                orchestrator = Orchestrator(plan_obj, moderator, personas, transcript=st.session_state.transcript)

                curr_idx = -1
                run_state = {"current_section_idx": -1, "section_container": None}
                blk = {
                    "header_placeholder": None, "answers_area": None, "header_text_buffer": "",
                    "mod_msg_container": None, "mod_msg_buffer": "",
                    "last_answer_container": None, "last_answer_text": "", "last_answer_name": "",
                }

                def open_section_header(step: Dict[str, Any]):
                    sec_wrapper = grouped_stream.container()
                    sec_wrapper.markdown("---")
                    sec_wrapper.markdown(f"## {step['sec_number']}. {step['section_name']}")
                    hints = []
                    if step.get("section_minutes"):
                        hints.append(f"{step['section_minutes']} min")
                    if step.get("section_notes"):
                        hints.append(step["section_notes"])
                    if hints:
                        sec_wrapper.caption(" • ".join(hints))
                    run_state["section_container"] = sec_wrapper.container()

                def open_step_block(i: int):
                    step = seq[i]
                    if step["sec_index"] != run_state["current_section_idx"]:
                        run_state["current_section_idx"] = step["sec_index"]
                        open_section_header(step)

                    parent = run_state["section_container"] or grouped_stream

                    blk["header_placeholder"] = None
                    blk["answers_area"] = None
                    blk["header_text_buffer"] = ""
                    blk["mod_msg_container"] = None
                    blk["mod_msg_buffer"] = ""
                    blk["last_answer_container"] = None
                    blk["last_answer_text"] = ""
                    blk["last_answer_name"] = ""

                    if step["type"] in INTERACTIVE_TYPES:
                        block = parent.container()
                        blk["header_placeholder"] = block.empty()
                        title_text = (step["question_text"] or "").strip().split("\n", 1)[0]
                        if title_text:
                            sec_suffix = f"S{step['sec_number']}.Q{step['sec_q_num']}" if step["sec_q_num"] else ""
                            blk["header_placeholder"].markdown(
                                f"### Q{step['q_num']} ({sec_suffix}): {title_text}" if sec_suffix else f"### Q{step['q_num']}: {title_text}"
                            )
                        blk["answers_area"] = block.container()
                    else:
                        block = parent.container()
                        block.caption(f"{step['section_name']} -> {step['type']}")
                        blk["mod_msg_container"] = block.empty()
                        blk["answers_area"] = block.container()
                        blk["mod_msg_buffer"] = ""

                for event in orchestrator.run():
                    role = event.get("role", "assistant")
                    speaker = event.get("speaker", "")
                    delta = event.get("delta", "")
                    new_turn = event.get("new_turn", False)

                    if new_turn and role == "moderator":
                        curr_idx += 1
                        if 0 <= curr_idx < len(seq):
                            open_step_block(curr_idx)
                            now_lbl = seq[curr_idx]["label"]
                            next_lbl = seq[curr_idx + 1]["label"] if (curr_idx + 1) < len(seq) else "end"
                            labels_placeholder.markdown(f"**Now:** {now_lbl}  \n*Next:* {next_lbl}")

                    if 0 <= curr_idx < len(seq) and role == "moderator" and delta:
                        step = seq[curr_idx]
                        if step["type"] in INTERACTIVE_TYPES:
                            if not step["question_text"]:
                                blk["header_text_buffer"] += delta
                                first_line = blk["header_text_buffer"].strip().split("\n", 1)[0].strip()
                                if first_line and blk["header_placeholder"] is not None:
                                    sec_suffix = f"S{step['sec_number']}.Q{step['sec_q_num']}" if step["sec_q_num"] else ""
                                    blk["header_placeholder"].markdown(
                                        f"### Q{step['q_num']} ({sec_suffix}): {first_line}" if sec_suffix else f"### Q{step['q_num']}: {first_line}"
                                    )
                        else:
                            blk["mod_msg_buffer"] += delta
                            if blk["mod_msg_container"] is not None:
                                blk["mod_msg_container"].markdown(f"**Moderator**\n\n{blk['mod_msg_buffer'].strip()}")

                    if new_turn and role == "persona":
                        area = blk["answers_area"] if blk["answers_area"] is not None else grouped_stream
                        blk["last_answer_container"] = area.empty()
                        blk["last_answer_text"] = ""
                        blk["last_answer_name"] = speaker or "Participant"

                    if role == "persona" and delta:
                        blk["last_answer_text"] += delta
                        cleaned = strip_speaker_prefix(blk["last_answer_text"], blk["last_answer_name"])
                        if blk["last_answer_container"] is not None:
                            blk["last_answer_container"].markdown(
                                f"**{blk['last_answer_name']}**\n\n{cleaned.strip()}"
                            )

# ---------------- Personas (fixed regex, no rerun loops) ----------------
def _validate_persona(persona: Dict[str, Any]) -> tuple[bool, str]:
    if not isinstance(persona, dict): return False, "Persona must be a dictionary"
    name = persona.get("name", "").strip()
    if not name: return False, "Name is required"
    if len(name) > 50: return False, "Name too long (max 50 characters)"
    if not re.match(r'^[A-Za-z][A-Za-z0-9_\s\-]*$', name):
        return False, "Name contains invalid characters (letters, numbers, spaces, hyphens, underscores)"
    bio = persona.get("bio", "").strip()
    if len(bio) > 500: return False, "Bio too long (max 500 characters)"
    tone = persona.get("tone", "").strip()
    if len(tone) > 100: return False, "Tone too long (max 100 characters)"
    return True, ""

def _validate_personas_list(personas: List[Dict[str, Any]]) -> tuple[bool, str]:
    if not isinstance(personas, list): return False, "Personas must be a list"
    if len(personas) > 20: return False, "Too many personas (max 20)"
    if len(personas) == 0: return False, "At least one persona is required"
    names = []
    for i, persona in enumerate(personas):
        ok, err = _validate_persona(persona)
        if not ok: return False, f"Persona {i+1}: {err}"
        name_key = persona["name"].strip().lower()
        if name_key in names: return False, f"Duplicate name: {persona['name']}"
        names.append(name_key)
    return True, ""

def _sanitize_persona(persona: Dict[str, Any]) -> Dict[str, str]:
    return {
        "name": re.sub(r'[^A-Za-z0-9_\s\-]', '', str(persona.get("name", "")).strip())[:50],
        "bio": re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(persona.get("bio", "")).strip())[:500],
        "tone": re.sub(r'[\x00-\x08\x0B\x0C\x0E-\x1F\x7F]', '', str(persona.get("tone", "")).strip())[:100]
    }

def _safe_save_personas(personas: List[Dict[str, Any]], backup: bool = True) -> tuple[bool, str]:
    try:
        ok, err = _validate_personas_list(personas)
        if not ok:
            return False, err
        sanitized = [_sanitize_persona(p) for p in personas]
        personas_file = Path("personas.json")
        if backup and personas_file.exists():
            backup_file = Path(f"personas_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json")
            try:
                backup_file.write_text(personas_file.read_text(encoding="utf-8"), encoding="utf-8")
            except Exception:
                pass
        personas_json = json.dumps(sanitized, ensure_ascii=False, indent=2)
        personas_file.write_text(personas_json, encoding="utf-8")
        return True, "Personas saved successfully"
    except Exception as e:
        return False, f"Save failed: {str(e)}"

with tab_personas:
    st.subheader("Personas Management")
    st.caption("Edit focus group participants. Each persona needs a unique name, background, and speaking style.")
    current_count = len(st.session_state.personas or [])
    st.info(f"Current personas: {current_count}/20 (recommended: 4–8)")

    rows = st.data_editor(
        st.session_state.personas,
        key=f"personas_editor_{st.session_state.ui_salt}",
        num_rows="dynamic",
        use_container_width=True,
        hide_index=True,
        column_config={
            "name": st.column_config.TextColumn("Name", required=True, width="small"),
            "bio": st.column_config.TextColumn("Bio"),
            "tone": st.column_config.TextColumn("Tone"),
        },
    )

    validation_errors = []
    try:
        if hasattr(rows, "to_dict"):
            new_personas = rows.to_dict("records")  # type: ignore
        else:
            new_personas = list(rows)  # type: ignore
        ok, msg = _validate_personas_list(new_personas)
        if ok:
            st.session_state.personas = new_personas
        else:
            validation_errors.append(msg)
    except Exception as e:
        validation_errors.append(f"Data processing error: {str(e)}")

    if validation_errors:
        for error in validation_errors:
            st.error(error)

    col1, col2, col3 = st.columns([1, 1, 2])
    with col1:
        if st.button("Save Personas", use_container_width=True):
            if validation_errors:
                st.error("Cannot save: fix validation errors first")
            else:
                success, message = _safe_save_personas(st.session_state.personas)
                if success:
                    st.success(message)
                else:
                    st.error(message)
    with col2:
        if st.button("Reset to Defaults", use_container_width=True):
            default_personas = [
                {"name": "Alex", "bio": "27, tech-savvy early adopter, budget-conscious but loves trying new apps", "tone": "curious, upbeat, concise"},
                {"name": "Priya", "bio": "34, practical professional, busy schedule, values reliability over novelty", "tone": "measured, skeptical, detail-oriented"},
                {"name": "Marco", "bio": "41, avid gamer and lottery player, price-sensitive, passionate about UX", "tone": "casual, opinionated, friendly"}
            ]
            st.session_state.personas = default_personas
            st.success("Reset to default personas")

    with col3:
        if st.session_state.personas:
            names = [p.get("name", "") for p in st.session_state.personas]
            unique_names = len(set(n.lower() for n in names if n))
            st.caption(f"Stats: {len(names)} total, {unique_names} unique names")

    with st.expander("Import/Export Personas", expanded=False):
        if st.session_state.personas:
            personas_json = json.dumps(st.session_state.personas, ensure_ascii=False, indent=2)
            st.download_button(
                "Export Personas JSON",
                personas_json,
                file_name=f"personas_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                mime="application/json",
                use_container_width=True
            )

        # Stable key so we can track/ignore repeats
        uploaded_personas = st.file_uploader("Import Personas JSON", type=["json"], key="personas_uploader")
        if uploaded_personas:
            sig = (uploaded_personas.name, uploaded_personas.size)
            if st.session_state.personas_import_sig != sig:
                try:
                    if uploaded_personas.size > 100000:
                        st.error("File too large (max 100KB)")
                    else:
                        content = uploaded_personas.getvalue().decode("utf-8")
                        imported_personas = json.loads(content)
                        ok, msg = _validate_personas_list(imported_personas)
                        if ok:
                            st.session_state.personas = imported_personas
                            st.session_state.personas_import_sig = sig
                            st.success(f"Imported {len(imported_personas)} personas")
                            # Do NOT st.rerun(); editor will re-render with new state
                        else:
                            st.error(f"Invalid personas file: {msg}")
                except json.JSONDecodeError:
                    st.error("Invalid JSON format")
                except Exception as e:
                    st.error(f"Import failed: {str(e)}")

# ---------------- Tutorial ----------------
with tab_tutorial:
    st.header("Tutorial — How the app works (high-level)")

    st.markdown("""
**What this app does**

1. **Design or upload a research plan**  
   A *plan* is a JSON script with sections and steps. You can upload one or build it visually in **Script Designer**.

2. **Configure personas**  
   Add/edit participants in the **Personas** tab (names, bios, tones). These become the voices in the session.

3. **Run a session**  
   In **Run Session**, the Moderator (LLM) follows your plan step-by-step.  
   - Non-interactive steps (e.g., `moderator_prompt`, `read_script`) are narrated by the Moderator.  
   - Interactive steps (e.g., `question`, `round_robin`, `open_probe`, `targeted_probe`, `reaction_rounds`) elicit replies from all personas.

4. **Review and export the transcript**  
   The **Transcript** tab accumulates everything the Moderator and personas say. Export as TXT/JSON/CSV.

**Key mechanics**

- **Active vs Draft plan**: you edit a *Draft*; the session uses the *Active* plan. Promote Draft → Active when ready.  
- **Token substitution**: strings like `{BRAND}` or `{CONCEPT}` in your plan are replaced using `variables` and `stimuli` before the run.  
- **Merge behavior before run**: `variables`/`stimuli` from the Draft are merged into Active (so you can tweak values without overwriting structure).  
- **Model & temperature**: chosen in the **sidebar** and applied to the Moderator and all personas.  
- **Preflight**: a quick OpenAI call checks connectivity before a run starts.  
- **Optional web tools**: if `TAVILY_API_KEY` is set, the Moderator may do light web lookups; otherwise these calls are skipped safely.
""")

    st.markdown("---")

    # 1) Setup
    with st.expander("1) Setup and requirements", expanded=True):
        st.markdown("""
**Install**
- `pip install -r requirements.txt`

**Environment variables**
- `OPENAI_API_KEY` — required (OpenAI SDK is used by the agents).
- `OPENAI_BASE_URL` — optional (e.g., a compatible gateway).
- `OPENAI_ORG` or `OPENAI_ORGANIZATION` — optional.
- `TAVILY_API_KEY` — optional, enables web search tools used by the Moderator when available.

**Restart Streamlit** after changing env vars so they are detected.
**Model & temperature** are set from the **sidebar** at runtime.
""")

    # 2) Plan anatomy
    with st.expander("2) Plan anatomy and JSON schema", expanded=True):
        st.markdown("""
A **plan** is a JSON object with a list of **sections**, each containing ordered **steps**. Optional `variables` and `stimuli`
provide token values you can reference anywhere as `{TOKEN}`.

**Top-level keys**
- `title` (string)
- `variables` (object) — key/value pairs available to token replacement.
- `stimuli` (object) — additional key/value pairs for token replacement.
- `sections` (array of section objects)

**Section**
- `name` (string)
- `minutes` (number, optional, display only)
- `notes` (string, optional)
- `steps` (array of step objects)

**Step**
- `type` (string, required; see “Step types” below)
- `question` or `text` or `content` (string) — the prompt/instructions
- `turns` (integer) — only for `reaction_rounds`

**Constraints (validated by the app)**
- ≤ 50 sections per plan
- ≤ 100 steps per section
- Reasonable text lengths (very long strings may be truncated when rendering)
""")

        st.code("""
{
  "title": "Concept Evaluation — Round 1",
  "variables": { "BRAND": "Allwyn", "TOPIC": "Instant Win v2" },
  "stimuli":   { "CONCEPT_COPY": "Quick, fun, low-stakes daily play." },
  "sections": [
    {
      "name": "Warm-up",
      "minutes": 5,
      "notes": "Build rapport and baseline behavior",
      "steps": [
        { "type": "moderator_prompt", "text": "Welcome and ground rules." },
        { "type": "question", "question": "Tell me about the last time you played the lottery." }
      ]
    },
    {
      "name": "Concept Reactions",
      "minutes": 10,
      "steps": [
        { "type": "read_script", "text": "Here is the concept: {CONCEPT_COPY}" },
        { "type": "round_robin", "question": "First reactions to {BRAND} {TOPIC}?" },
        { "type": "reaction_rounds", "question": "Add one new thought you haven't said yet.", "turns": 2 }
      ]
    }
  ]
}
""".strip(), language="json")

    # 3) Step types
    with st.expander("3) Step types (the Type dropdown) — what each one does", expanded=True):
        st.markdown("""
**Non-interactive (Moderator speaks; participants do not reply automatically)**
- **`moderator_prompt`** — Moderator says guidance, transitions, or instructions. Use `text`.
- **`read_script`** — Moderator presents stimulus or copy verbatim. Use `text`.

**Interactive (personas reply; these are numbered Q1, Q2, … automatically)**
- **`question`** — Standard group prompt. Use `question` or `text`. Each persona answers once.
- **`round_robin`** — Each persona answers once, but the **starting speaker rotates** every time this type appears.
- **`open_probe`** — Looser follow-up prompt. Each persona answers once; keep your wording specific to avoid repetition.
- **`targeted_probe`** — You can address someone by name in the text (e.g., “Alex, does that resonate?”). Others give brief follow-ups.
- **`reaction_rounds`** — After the prompt, personas add short new points for `turns` micro-rounds (default 1). Use when you want quick, additive reactions without repeating earlier content.

**Fields respected**
- `type` (required) • `question`/`text`/`content` (prompt) • `turns` (only for `reaction_rounds`)

**Tips**
- Keep prompts to 1–2 sentences; ask one thing at a time.
- If an interactive step has no `question`/`text`, the Moderator will **generate** a concise question for that context.
""")

    # 4) Tokens
    with st.expander("4) Tokens and variable substitution — using {TOKEN}", expanded=False):
        st.markdown("""
You can insert tokens like `{BRAND}` or `{CONCEPT_COPY}` anywhere in strings (section names, notes, questions, etc.).
Values are taken from **`variables`** and **`stimuli`** at the top level of your plan. Token resolution:
- Runs before a session to produce the **resolved** plan used by the UI.
- Ignores circular references safely.
- Trims extremely long substituted values.

**Example**
- `variables`: `{ "BRAND": "Allwyn" }`
- `stimuli`: `{ "CONCEPT_COPY": "Quick, fun daily play." }`
- Step text: `"Initial reaction to {CONCEPT_COPY} from {BRAND}?"` → becomes `"Initial reaction to Quick, fun daily play. from Allwyn?"`
""")

    # 5) Personas
    with st.expander("5) Personas — editing, rules, import/export", expanded=False):
        st.markdown("""
Use the **Personas** tab to add/edit participants.

**Rules enforced**
- 1–20 personas, all with **unique** names.
- Name can include letters, digits, spaces, underscores, and hyphens; must start with a letter.
- Max lengths: name ≤ 50, bio ≤ 500, tone ≤ 100 characters.

**Saving**
- Click **Save Personas** to write `personas.json` (a timestamped backup is created if a file exists).

**Import/Export**
- Export current personas with **Export Personas JSON**.
- Import a JSON (≤ 100 KB). Invalid or duplicate entries will be rejected with a clear message.
""")

    # 6) Upload & Designer
    with st.expander("6) Upload, design, and export your plan", expanded=False):
        st.markdown("""
**Upload Plan**
- Upload a `.json` plan in **Upload Plan**. The app validates structure and sets it as both **Active Plan** and **Draft**.

**Script Designer**
- Use **Script Designer** to edit sections and steps.
- **Save Draft** keeps edits in memory.
- **Set as Active Plan** replaces the plan used when running a session.
- **Reload from Active Plan** discards unsaved edits and restores the last Active Plan.

**Export**
- Download the **Active Plan** from Upload tab, or **Export JSON** from the Designer.
""")

    # 7) Running a session
    with st.expander("7) Running a session — flow and UI behavior", expanded=True):
        st.markdown("""
**Preflight**
- Clicking **Start Session** runs a quick OpenAI check. If it fails, the error is shown and nothing else runs.

**Resolution and merging**
- Before running, the app merges **`variables/stimuli` from Draft into the Active Plan** so you can quickly tweak values without overwriting the plan, then resolves tokens.

**During the run**
- The top status shows **Now** and **Next** labels for context.
- **Moderator steps** show instructions or script text.
- **Interactive steps** display persona answers. For `round_robin`, the starting speaker rotates step-by-step.
- `reaction_rounds` performs additional short micro-rounds based on `turns`.
- If `TAVILY_API_KEY` is not set, any web lookups the Moderator might attempt are simply skipped.

**Reset**
- Use **Reset Session** to clear the transcript (does not change your plan or personas).
""")

    # 8) Troubleshooting
    with st.expander("8) Troubleshooting and common pitfalls", expanded=False):
        st.markdown("""
- **Start button disabled** — Ensure a plan is loaded and `OPENAI_API_KEY` is set.
- **OpenAI preflight failed** — Check key, network, or `OPENAI_BASE_URL` if pointing to a gateway.
- **“Invalid plan format/structure”** — The app enforces a conservative schema; see “Plan anatomy”.
- **Persona save error** — Names must be unique and match the allowed characters set. Fix invalid rows in the grid and retry.
- **Token didn’t resolve** — Ensure your token exists in `variables` or `stimuli` and is spelled exactly (case-sensitive inside braces).
- **Nothing appears during run** — If preflight is ok but responses don’t stream, verify your model choice in the sidebar and try a very simple plan to isolate the issue.
""")

    # 9) Quickstart plan
    with st.expander("9) Quickstart — copy/paste plan to try now", expanded=False):
        st.markdown("Paste this into a file (e.g., `quickstart.json`) and upload it in **Upload Plan**:")
        st.code("""
{
  "title": "Quickstart",
  "variables": { "BRAND": "Allwyn" },
  "stimuli": { "CONCEPT": "Daily spin for micro-prizes" },
  "sections": [
    {
      "name": "Warm-up",
      "minutes": 3,
      "steps": [
        { "type": "moderator_prompt", "text": "Welcome and thanks for joining." },
        { "type": "question", "question": "How often do you play games of chance?" }
      ]
    },
    {
      "name": "Concept",
      "minutes": 7,
      "steps": [
        { "type": "read_script", "text": "Concept: {CONCEPT}" },
        { "type": "round_robin", "question": "First reactions to {BRAND}'s concept?" },
        { "type": "reaction_rounds", "question": "Add one new thought you have not said yet.", "turns": 2 }
      ]
    }
  ]
}
""".strip(), language="json")

    # 10) FAQ
    with st.expander("10) FAQ", expanded=False):
        st.markdown("""
**Which models can I use?**  
Pick from the sidebar. The selected model is passed to the Moderator and all Personas.

**Do I need Tavily?**  
No. If `TAVILY_API_KEY` is missing, the session still runs; web lookups are simply skipped.

**Where are transcripts stored?**  
They live in memory until you export them from the **Transcript** tab.

**Draft vs Active Plan?**  
Draft is what you’re editing; Active is what **Run Session** will use. You can promote Draft to Active at any time.
""")
