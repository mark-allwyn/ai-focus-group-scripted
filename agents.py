import os
import logging
from typing import List, Dict, Any, Iterable, Optional

from transcript import Transcript

# We use the official OpenAI SDK v1.x
#   pip install --upgrade "openai>=1.40.0"
# No proxies are passed in code; set HTTPS_PROXY/HTTP_PROXY env vars if needed.
try:
    from openai import OpenAI
except Exception as e:
    raise RuntimeError(
        "OpenAI SDK not installed or mismatched. Install with: pip install --upgrade 'openai>=1.40.0'"
    ) from e

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# -----------------------------------------------------------------------------
# Client factory: lazy singleton to avoid doing any work at import-time
# -----------------------------------------------------------------------------
_CLIENT: Optional[OpenAI] = None

def get_client() -> OpenAI:
    """
    Create a single OpenAI client instance the first time we need it.
    No network calls happen here; this simply configures the client.
    """
    global _CLIENT
    if _CLIENT is not None:
        return _CLIENT

    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY not set")

    # Optional settings
    base_url = os.getenv("OPENAI_BASE_URL")  # e.g., "https://api.openai.com/v1" or an OpenAI-compatible gateway
    organization = os.getenv("OPENAI_ORG") or os.getenv("OPENAI_ORGANIZATION")

    # DO NOT pass "proxies" here. The SDK picks up HTTPS_PROXY/HTTP_PROXY env vars automatically.
    # Timeout is set per-call below to keep UI responsive.
    _CLIENT = OpenAI(
        api_key=api_key,
        base_url=base_url if base_url else None,
        organization=organization if organization else None,
    )
    return _CLIENT


# -----------------------------------------------------------------------------
# Small helper around Chat Completions with per-request timeout
# -----------------------------------------------------------------------------
def _chat_completion(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    temperature: float = 0.7,
    max_tokens: int = 300,
    request_timeout: float = 12.0,
) -> str:
    """
    Use the OpenAI Chat Completions API with a strict per-request timeout so the UI can't hang.
    """
    client = get_client()
    chosen_model = model or os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    # SDK v1.x interface:
    #   client.chat.completions.create(model=..., messages=[...], ...)
    resp = client.chat.completions.create(
        model=chosen_model,
        messages=messages,
        temperature=float(temperature),
        max_tokens=int(max_tokens),
        timeout=request_timeout,  # <- keep tight for Streamlit responsiveness
    )
    return (resp.choices[0].message.content or "").strip()


# -----------------------------------------------------------------------------
# Agents
# -----------------------------------------------------------------------------
class ModeratorAgent:
    def __init__(self, model: str = "gpt-4o-mini", temperature: float = 0.6):
        self.model = model
        self.temperature = temperature
        self.name = os.getenv("MODERATOR_NAME", "Moderator")

    def generate_question(self, context: str) -> str:
        sys = "You are a professional qualitative research moderator. Write a single concise question."
        user = f"Write one clear, concrete question for the group based on this context:\n\n{context}\n"
        return _chat_completion(
            [{"role": "system", "content": sys}, {"role": "user", "content": user}],
            model=self.model,
            temperature=self.temperature,
            max_tokens=160,
            request_timeout=float(os.getenv("OPENAI_TIMEOUT", "12")),
        )


class PersonaAgent:
    def __init__(self, name: str, bio: str, tone: str = "", model: str = "gpt-4o-mini", temperature: float = 0.7):
        self.name = name
        self.bio = bio or ""
        self.tone = tone or ""
        self.model = model
        self.temperature = temperature

    def respond(self, prompt: str) -> str:
        sys = (
            "You are a research participant. Answer in first person. Be concise, concrete, and natural.\n"
            f"Persona: {self.name}. Background: {self.bio}. Speaking style: {self.tone}."
        )
        msgs = [
            {"role": "system", "content": sys},
            {"role": "user", "content": prompt.strip()},
        ]
        return _chat_completion(
            msgs,
            model=self.model,
            temperature=self.temperature,
            max_tokens=220,
            request_timeout=float(os.getenv("OPENAI_TIMEOUT", "12")),
        )


# -----------------------------------------------------------------------------
# Orchestrator
# -----------------------------------------------------------------------------
def _coerce_sections(plan_obj: Any) -> List[Dict[str, Any]]:
    """Accept dataclasses or plain dicts and normalize to a list of dict sections."""
    sections: List[Dict[str, Any]] = []
    secs = getattr(plan_obj, "sections", None)
    if secs is None and isinstance(plan_obj, dict):
        secs = plan_obj.get("sections", [])
    if not secs:
        return []
    for sec in secs:
        if isinstance(sec, dict):
            steps = list(sec.get("steps", []))
            name = sec.get("name") or "Section"
            duration = sec.get("duration_min") or sec.get("minutes") or 0
        else:
            name = getattr(sec, "name", "Section")
            duration = getattr(sec, "duration_min", 0)
            steps = list(getattr(sec, "steps", []))
        sections.append({"name": name, "duration_min": duration, "steps": steps})
    return sections


class Orchestrator:
    def __init__(self, plan_obj: Any, moderator: ModeratorAgent, personas: List[PersonaAgent], transcript: Transcript):
        self.plan_obj = plan_obj
        self.sections = _coerce_sections(plan_obj)
        self.moderator = moderator
        self.personas = personas or []
        self.transcript = transcript
        self._rr_offset = 0  # round-robin start index

    def _yield_chunk(self, role: str, speaker: str, text: str):
        """Yield one big chunk per message; UI already handles incremental display."""
        yield {"role": role, "speaker": speaker, "delta": "", "new_turn": True}
        if text:
            yield {"role": role, "speaker": speaker, "delta": text, "new_turn": False}

    def run(self) -> Iterable[Dict[str, Any]]:
        for sec in self.sections:
            sec_name = sec.get("name", "Section")
            steps = sec.get("steps", []) or []
            for step in steps:
                stype = (step.get("type") or "question").strip()
                question = (step.get("question") or step.get("text") or step.get("content") or "").strip()

                # Signal new moderator turn so the UI opens a block
                yield {"role": "moderator", "speaker": self.moderator.name, "delta": "", "new_turn": True}

                # Non-interactive moderator steps
                if stype in ("read_script", "moderator_prompt"):
                    if not question:
                        question = "(no content)"
                    for ev in self._yield_chunk("moderator", self.moderator.name, question):
                        yield ev
                    self.transcript.append(self.moderator.name, "moderator", question, sec_name, stype)
                    continue

                # Interactive: ensure we have a question
                if not question:
                    question = self.moderator.generate_question(f"Section: {sec_name}. Step type: {stype}")

                # Speaking order (round robin rotates)
                order = list(range(len(self.personas)))
                if stype == "round_robin" and self.personas:
                    off = self._rr_offset % len(self.personas)
                    order = order[off:] + order[:off]
                    self._rr_offset += 1

                # Everyone answers once
                for idx in order:
                    p = self.personas[idx]
                    answer = p.respond(question)
                    for ev in self._yield_chunk("persona", p.name, answer):
                        yield ev
                    self.transcript.append(p.name, "persona", answer, sec_name, stype)

                # reaction_rounds: add micro follow-ups
                if stype == "reaction_rounds":
                    turns = int(step.get("turns") or 1)
                    turns = max(1, min(5, turns))
                    for _ in range(turns - 1):  # initial already done
                        for idx in order:
                            p = self.personas[idx]
                            prompt = "Add one short new point building on the discussion. Do not repeat yourself."
                            follow = p.respond(f"{prompt}\n\nTopic: {question}")
                            for ev in self._yield_chunk("persona", p.name, follow):
                                yield ev
                            self.transcript.append(p.name, "persona", follow, sec_name, stype)
