from __future__ import annotations
import io
import re
from dataclasses import dataclass
from typing import List, Dict, Any, Tuple

try:
    from docx import Document  # type: ignore
except Exception:
    Document = None  # optional dependency for .docx

@dataclass
class Section:
    name: str
    duration_min: int
    steps: List[Dict[str, Any]]

@dataclass
class ScriptPlan:
    title: str
    sections: List[Section]
    diagnostics: Dict[str, Any] | None = None

def _read_text_from_stream(uploaded) -> List[str]:
    name = getattr(uploaded, "name", "").lower()
    try:
        data = uploaded.read()
    except Exception:
        data = uploaded.getvalue()  # type: ignore
    if name.endswith(".docx"):
        if Document is None:
            raise RuntimeError("python-docx not installed; cannot parse .docx")
        doc = Document(io.BytesIO(data))
        lines: List[str] = []
        for para in doc.paragraphs:
            lines.append(para.text.rstrip("\n"))
        return lines
    # default treat as text
    text = data.decode("utf-8", errors="ignore")
    return [ln.rstrip("\n") for ln in text.splitlines()]

def _is_heading(line: str) -> bool:
    u = line.strip()
    if not u:
        return False
    if len(u) <= 80 and u == u.upper() and re.search(r"[A-Z]", u):
        return True
    if re.match(r"^\d+\s*[\.-]\s+.+", u):
        return True
    heading_cues = ["INTRO","INTRODUCTION","WARM","DISCUSSION","EVALUATION","COMPARISON","WRAP","CLOS","CONCLUDE","DEBRIEF"]
    if len(u) <= 120 and any(cue in u.upper() for cue in heading_cues):
        return True
    return False

def _find_sections(lines: List[str]) -> List[Tuple[str, List[str]]]:
    sections: List[Tuple[str, List[str]]] = []
    current_name = "Guide"
    current_buf: List[str] = []
    for ln in lines:
        if _is_heading(ln):
            if current_buf:
                sections.append((current_name, current_buf))
                current_buf = []
            current_name = ln.strip()
        else:
            current_buf.append(ln)
    if current_buf:
        sections.append((current_name, current_buf))
    return sections

def plan_from_uploaded(uploaded) -> ScriptPlan:
    lines = _read_text_from_stream(uploaded)
    sec_buffers = _find_sections(lines)
    sections: List[Section] = []
    for name, buf in sec_buffers:
        steps: List[Dict[str, Any]] = []
        chunk = "\n".join(buf).strip()
        if not chunk:
            continue
        # naïve split: question marks begin a new "question" step
        parts = re.split(r"(?<=\?)\s*\n+", chunk)
        for p in parts:
            p = p.strip()
            if not p:
                continue
            if p.endswith("?"):
                steps.append({"type": "question", "question": p})
            else:
                steps.append({"type": "moderator_prompt", "text": p})
        sections.append(Section(name=name, duration_min=8, steps=steps))
    return ScriptPlan(title="Imported Guide", sections=sections, diagnostics={"source": getattr(uploaded, "name", "")})
