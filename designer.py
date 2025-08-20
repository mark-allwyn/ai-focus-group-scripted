# designer.py
from __future__ import annotations
import json
from typing import Dict, Any, List
import streamlit as st
import json as _json  # for meta JSON parsing in the grid

# Supported step types
STEP_TYPES = [
    "read_script", "question", "round_robin",
    "open_probe", "targeted_probe", "reaction_rounds",
    "moderator_prompt",
]

# ---------- State & defaults ----------

def _default_plan() -> Dict[str, Any]:
    return {
        "title": "New Discussion Guide",
        "overview": "",
        "goals": ["Understand current perceptions"],
        "metadata": {
            "moderator": "Moderator",
            "agency": "",
            "topic": "",
            "sequence_hint": "",
        },
        "variables": {"TOPIC": "Lottery advertising"},
        "stimuli": {"SCRIPT_A": "Ad A script..."},
        "sections": [
            {
                "name": "Warm-up",
                "duration_min": 6,
                "notes": "",
                "steps": [
                    {"type": "round_robin", "question": "First association with {TOPIC} recently?"}
                ],
            }
        ],
    }

def _ensure_state(plan_dict: Dict[str, Any] | None) -> Dict[str, Any]:
    """Ensure session state exists; initialize once."""
    if "plan_draft" not in st.session_state or st.session_state.plan_draft is None:
        st.session_state.plan_draft = json.loads(json.dumps(plan_dict or _default_plan()))
    if "designer_sel_sec" not in st.session_state:
        st.session_state.designer_sel_sec = 0
    if "sec_ui_nonce" not in st.session_state:
        st.session_state.sec_ui_nonce = 0  # force left-panel widgets to remount after mutations
    return st.session_state.plan_draft

# ---------- Helpers ----------

def _records_from_editor(edited):
    """Convert st.data_editor result to list-of-dicts robustly."""
    if edited is None:
        return []
    if hasattr(edited, "to_dict"):
        try:
            return edited.to_dict("records")
        except Exception:
            pass
    try:
        return list(edited)
    except Exception:
        return []

def _kv_editor_df(label: str, data: Dict[str, str], key: str, *, multiline: bool) -> Dict[str, str]:
    """Inline KV editor using st.data_editor (add/rename/delete in one control)."""
    st.markdown(f"**{label}**")
    rows = [{"key": k, "value": v} for k, v in sorted((data or {}).items(), key=lambda x: x[0].lower())]
    edited = st.data_editor(
        rows,
        key=key,
        num_rows="dynamic",
        hide_index=True,
        use_container_width=True,
        column_config={
            "key": st.column_config.TextColumn("Key", width="small", required=True),
            "value": (
                st.column_config.TextColumn("Value", help="Use {TOKENS} in steps.")
                if not multiline
                else st.column_config.TextColumn("Value", help="Large text; supports {TOKENS}.")
            ),
        },
    )
    newd: Dict[str, str] = {}
    for r in _records_from_editor(edited):
        k = (r.get("key") or "").strip()
        if k:
            newd[k] = r.get("value") or ""
    return newd

def _steps_to_rows(steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert plan steps into grid rows, preserving turns + meta (as JSON string)."""
    rows: List[Dict[str, Any]] = []
    for i, s in enumerate(steps or []):
        t = s.get("type", "question")
        content = s.get("text") if t in ("read_script", "moderator_prompt") else s.get("question", "")
        meta = s.get("meta", None)
        rows.append({
            "order": i + 1,
            "type": t if t in STEP_TYPES else "question",
            "content": content or "",
            "turns": int(s.get("turns", 1)) if t == "reaction_rounds" else None,
            "meta": _json.dumps(meta, ensure_ascii=False) if isinstance(meta, dict) else "",
        })
    return rows

def _rows_to_steps(rows: List[Dict[str, Any]], prev_steps: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Convert grid rows back to plan steps:
    - Sort by 'order'
    - Keep 'turns' for reaction_rounds
    - Parse 'meta' JSON when provided; otherwise preserve previous meta at same position (best effort)
    - Ignore totally-empty rows (except reaction_rounds which can be content-light)
    """
    def _int_or_default(v, d):
        try:
            return int(v)
        except Exception:
            return d

    rows_sorted = sorted(rows or [], key=lambda r: _int_or_default(r.get("order"), 10**9))
    out: List[Dict[str, Any]] = []

    for idx, r in enumerate(rows_sorted):
        t = (r.get("type") or "question").strip()
        if t not in STEP_TYPES:
            t = "question"
        content = (r.get("content") or "").strip()

        # Skip fully-empty rows (except reaction_rounds, which rely on turns)
        if not content and t != "reaction_rounds":
            continue

        if t in ("read_script", "moderator_prompt"):
            step = {"type": t, "text": content}
        else:
            step = {"type": t, "question": content}

        if t == "reaction_rounds":
            step["turns"] = _int_or_default(r.get("turns"), 1)

        # Handle meta JSON
        meta_raw = (r.get("meta") or "").strip()
        if meta_raw:
            try:
                parsed = _json.loads(meta_raw)
                if isinstance(parsed, dict):
                    step["meta"] = parsed
            except Exception:
                # ignore malformed meta input
                pass
        else:
            # best-effort: preserve prior meta at same relative index
            if idx < len(prev_steps) and isinstance(prev_steps[idx], dict) and isinstance(prev_steps[idx].get("meta"), dict):
                step["meta"] = prev_steps[idx]["meta"]

        out.append(step)

    return out

# ---------- Public API ----------

def example_designer_plan() -> Dict[str, Any]:
    """Used by app.py for initial content when none is provided."""
    return _default_plan()

def render_script_designer(plan_dict: Dict[str, Any]) -> Dict[str, Any]:
    plan = _ensure_state(plan_dict)

    # Minimal styling for clear panels
    st.markdown("""
        <style>
          .sd-panel { border:1px solid #e5e7eb; padding:12px; border-radius:12px; }
          .sd-soft { background:#fafafa; }
          .sd-title { font-weight:600; margin-bottom:6px; }
        </style>
    """, unsafe_allow_html=True)

    st.header("Script Designer")

    tab_overview, tab_vars, tab_sections, tab_review = st.tabs(
        ["Overview", "Variables & Stimuli", "Sections", "Review"]
    )

    # ---------- Overview ----------
    with tab_overview:
        box1, box2 = st.columns([1, 1])
        with box1:
            st.markdown('<div class="sd-panel sd-soft">', unsafe_allow_html=True)
            st.markdown('<div class="sd-title">Plan</div>', unsafe_allow_html=True)
            plan["title"] = st.text_input("Title", value=plan.get("title", ""), key="ov_title")
            plan["overview"] = st.text_area("Overview", value=plan.get("overview", ""), height=120, key="ov_overview")
            st.markdown('</div>', unsafe_allow_html=True)
        with box2:
            st.markdown('<div class="sd-panel sd-soft">', unsafe_allow_html=True)
            st.markdown('<div class="sd-title">Metadata</div>', unsafe_allow_html=True)
            plan.setdefault("metadata", {})
            md = plan["metadata"]
            md["moderator"] = st.text_input("Moderator", value=md.get("moderator", "Moderator"), key="ov_mod")
            md["agency"] = st.text_input("Agency", value=md.get("agency", ""), key="ov_agency")
            md["topic"] = st.text_input("Topic", value=md.get("topic", ""), key="ov_topic")
            md["sequence_hint"] = st.text_input("Sequence hint", value=md.get("sequence_hint", ""), key="ov_seq")
            st.markdown('</div>', unsafe_allow_html=True)
        st.caption("Changes are live in memory. Use **Save Draft** or **Set as Active Plan** in the main app when ready.")

    # ---------- Variables & Stimuli ----------
    with tab_vars:
        plan["variables"] = _kv_editor_df("Variables (resolve {TOKENS})", plan.get("variables", {}), "vars_editor", multiline=False)
        plan["stimuli"] = _kv_editor_df("Stimuli (large text; used with {TOKENS})", plan.get("stimuli", {}), "stim_editor", multiline=True)
        st.info("Use tokens like `{TOPIC}` or `{SCRIPT_A}` inside step content. Tokens are resolved when you click **Start Session**.")

    # ---------- Sections ----------
    with tab_sections:
        cols = st.columns([1.1, 2.9])
        left, right = cols

        # Left: sections list & actions
        with left:
            st.markdown('<div class="sd-panel sd-soft">', unsafe_allow_html=True)
            st.markdown('<div class="sd-title">Sections</div>', unsafe_allow_html=True)

            sections = plan.setdefault("sections", [])
            nonce = st.session_state.sec_ui_nonce  # used to force remount of widgets after mutations

            # Add section
            if st.button("➕ New section", use_container_width=True, key=f"sec_add_{nonce}"):
                sections.append({"name": "New Section", "duration_min": 8, "notes": "", "steps": []})
                st.session_state.designer_sel_sec = len(sections) - 1
                st.session_state.sec_ui_nonce += 1
                st.rerun()

            if not sections:
                st.info("No sections yet.")
                st.markdown('</div>', unsafe_allow_html=True)
            else:
                # Ensure selected index is in range
                max_index = len(sections) - 1
                st.session_state.designer_sel_sec = min(st.session_state.designer_sel_sec, max_index)

                sel = st.radio(
                    "Select",
                    options=list(range(len(sections))),
                    format_func=lambda i: f"{i+1}. {sections[i].get('name','Section')}",
                    key=f"sec_radio_{nonce}",
                    label_visibility="collapsed",
                    index=st.session_state.designer_sel_sec,
                )
                st.session_state.designer_sel_sec = sel

                c1, c2, c3 = st.columns(3)
                with c1:
                    if st.button("⬆️ Up", use_container_width=True, key=f"sec_up_{nonce}") and sel > 0:
                        sections[sel-1], sections[sel] = sections[sel], sections[sel-1]
                        st.session_state.designer_sel_sec = sel - 1
                        st.session_state.sec_ui_nonce += 1
                        st.rerun()
                with c2:
                    if st.button("⬇️ Down", use_container_width=True, key=f"sec_down_{nonce}") and sel < len(sections)-1:
                        sections[sel], sections[sel+1] = sections[sel+1], sections[sel]
                        st.session_state.designer_sel_sec = sel + 1
                        st.session_state.sec_ui_nonce += 1
                        st.rerun()
                with c3:
                    if st.button("🗑️ Delete", use_container_width=True, key=f"sec_del_{nonce}"):
                        sections.pop(sel)
                        st.session_state.designer_sel_sec = max(0, sel-1)
                        st.session_state.sec_ui_nonce += 1
                        st.rerun()

                st.markdown('</div>', unsafe_allow_html=True)

        # Right: section details & steps
        with right:
            st.markdown('<div class="sd-panel">', unsafe_allow_html=True)
            if not plan.get("sections"):
                st.info("Add a section to begin.")
                st.markdown('</div>', unsafe_allow_html=True)
            else:
                sel_idx = st.session_state.designer_sel_sec
                s = plan["sections"][sel_idx]

                st.markdown('<div class="sd-title">Section details</div>', unsafe_allow_html=True)
                r1c1, r1c2, r1c3 = st.columns([2.5, 1, 2])
                with r1c1:
                    s["name"] = st.text_input("Name", value=s.get("name", "Section"), key=f"sec_name_{sel_idx}")
                with r1c2:
                    s["duration_min"] = int(st.number_input("Minutes", min_value=1, max_value=60, value=int(s.get("duration_min", 8)), key=f"sec_dur_{sel_idx}"))
                with r1c3:
                    s["notes"] = st.text_input("Notes (optional)", value=s.get("notes", ""), key=f"sec_notes_{sel_idx}")

                st.divider()
                st.markdown('<div class="sd-title">Steps</div>', unsafe_allow_html=True)

                step_rows = _steps_to_rows(s.get("steps", []))

                # If empty, seed a placeholder + show a helper button
                if not step_rows:
                    st.info("No steps yet.")
                    placeholder = [{
                        "order": 1,
                        "type": "question",
                        "content": "",
                        "turns": None,
                        "meta": "",
                    }]
                    if st.button("➕ Add first step", key=f"add_first_step_{sel_idx}"):
                        s["steps"].append({"type": "question", "question": ""})
                        st.rerun()
                    step_rows = placeholder

                edited = st.data_editor(
                    step_rows,
                    key=f"steps_editor_{sel_idx}",  # unique per section to avoid stale data bleed
                    num_rows="dynamic",
                    hide_index=True,
                    use_container_width=True,
                    column_order=["order", "type", "content", "turns", "meta"],
                    column_config={
                        "order": st.column_config.NumberColumn(
                            "Order", min_value=1, step=1,
                            help="Rows are saved sorted by this value."
                        ),
                        "type": st.column_config.SelectboxColumn(
                            "Type", options=STEP_TYPES,
                            help="Choose how this prompt behaves."
                        ),
                        "content": st.column_config.TextColumn(
                            "Content", help="Question text or script to read."
                        ),
                        "turns": st.column_config.NumberColumn(
                            "Turns (reaction_rounds)", min_value=1, step=1
                        ),
                        "meta": st.column_config.TextColumn(
                            "Meta (JSON)", help='Optional: e.g. {"target":"prefers_A"}'
                        ),
                    },
                )
                new_rows = _records_from_editor(edited)
                s["steps"] = _rows_to_steps(new_rows, prev_steps=s.get("steps", []))

                st.caption("Tip: Use **Order** to re-sequence. Add/Delete rows in the table; blank rows are ignored on save.")
                st.markdown('</div>', unsafe_allow_html=True)

    # ---------- Review ----------
    with tab_review:
        st.markdown('<div class="sd-panel sd-soft">', unsafe_allow_html=True)
        st.markdown("**Outline**")
        secs = plan.get("sections", [])
        total_min = sum(int(s.get("duration_min", 0)) for s in secs)
        st.info(f"Total duration: ~{total_min} min across {len(secs)} sections.")
        for i, sec in enumerate(secs):
            st.markdown(
                f"- **{i+1}. {sec.get('name','Section')}** "
                f"({int(sec.get('duration_min',0))} min, {len(sec.get('steps',[]))} steps)"
            )
        st.markdown('</div>', unsafe_allow_html=True)

    # Return a deep copy for the caller (app.py) to store
    return json.loads(json.dumps(plan))
