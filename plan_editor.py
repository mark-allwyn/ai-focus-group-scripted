from __future__ import annotations
import json
from typing import Dict, Any, List
import streamlit as st
from script_parser import ScriptPlan, Section

STEP_TYPES = [
    "read_script",
    "moderator_prompt",
    "question",
    "round_robin",
    "open_probe",
    "targeted_probe",
    "reaction_rounds",
]

def dict_to_plan(d: Dict[str, Any]) -> ScriptPlan:
    sections: List[Section] = []
    for sec in d.get("sections", []):
        steps: List[Dict[str, Any]] = []
        for s in sec.get("steps", []):
            entry = {"type": s.get("type", "moderator_prompt")}
            if "text" in s: entry["text"] = s["text"]
            if "question" in s: entry["question"] = s["question"]
            if entry["type"] == "reaction_rounds":
                entry["turns"] = int(s.get("turns", 1))
            if "meta" in s: entry["meta"] = s["meta"]
            steps.append(entry)
        sections.append(Section(name=sec.get("name", "Section"), duration_min=int(sec.get("duration_min", 8)), steps=steps))
    return ScriptPlan(title=d.get("title", "Discussion Guide"), sections=sections, diagnostics=d.get("diagnostics", {}))

def _step_content(step: Dict[str, Any]) -> str:
    t = step.get("type", "moderator_prompt")
    return step.get("text") if t in ("read_script", "moderator_prompt") else step.get("question", "")

def _set_step_content(step: Dict[str, Any], value: str) -> None:
    t = step.get("type", "moderator_prompt")
    if t in ("read_script", "moderator_prompt"):
        step["text"] = value
        step.pop("question", None)
    else:
        step["question"] = value
        step.pop("text", None)

def render_plan_editor(plan_dict: Dict[str, Any]) -> Dict[str, Any]:
    st.caption("Edit an imported JSON plan. Use **Save Draft** to store, then **Set as Active Plan** in the main app to use it in Run Session.")
    plan_dict = json.loads(json.dumps(plan_dict))
    plan_dict["title"] = st.text_input("Title", value=plan_dict.get("title",""), key="pe_title", help="The name of this discussion guide (Plan Editor).")

    st.markdown("---")
    st.caption("Sections & Steps")
    secs = plan_dict.setdefault("sections", [])
    rm_sections: List[int] = []
    for si, sec in enumerate(secs):
        with st.container():
            top = st.columns([2,1,1])
            with top[0]:
                sec["name"] = st.text_input("Section name", value=sec.get("name","Section"), key=f"pe_sec_name_{si}")
            with top[1]:
                sec["duration_min"] = int(st.number_input("Minutes", min_value=1, max_value=60, value=int(sec.get("duration_min", 8)), key=f"pe_sec_dur_{si}"))
            with top[2]:
                if st.button("Delete Section", key=f"pe_sec_del_{si}"):
                    rm_sections.append(si)

            st.write("Steps")
            rm_steps: List[int] = []
            for ti, step in enumerate(sec.get("steps", [])):
                cols = st.columns([1.5, 5, 1])
                with cols[0]:
                    step["type"] = st.selectbox("Type", STEP_TYPES, index=STEP_TYPES.index(step.get("type","moderator_prompt")), key=f"pe_step_type_{si}_{ti}")
                with cols[1]:
                    content = _step_content(step)
                    content = st.text_area("Content", value=content, height=120, key=f"pe_step_content_{si}_{ti}")
                    _set_step_content(step, content)
                with cols[2]:
                    if st.button("Delete", key=f"pe_step_del_{si}_{ti}"):
                        rm_steps.append(ti)
            for t in reversed(rm_steps):
                sec["steps"].pop(t)
            addc1, addc2 = st.columns([2,1])
            with addc1:
                st.selectbox("Type", STEP_TYPES, index=STEP_TYPES.index("question"), key=f"pe_add_type_{si}")
            with addc2:
                if st.button("Add step", key=f"pe_add_step_{si}"):
                    sel = st.session_state.get(f"pe_add_type_{si}", "question")
                    step = {"type": sel}
                    if sel in ("read_script","moderator_prompt"): step["text"] = ""
                    else: step["question"] = ""
                    sec.setdefault("steps", []).append(step)

    for s in reversed(rm_sections):
        secs.pop(s)
    return plan_dict
