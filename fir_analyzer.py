"""
fir_analyzer.py
----------------
FIR-specific analysis built on top of ai_service.generate/generate_json.

Every function here is a thin, single-purpose wrapper: one prompt in, one
structured (or cleaned-text) result out. Keeping them separate -- rather
than one mega-prompt asking for everything at once -- means:
  - Each piece can be re-run independently (e.g. "regenerate just the
    roadmap" after a manual text edit) without paying for/re-triggering
    the others.
  - A malformed JSON response from one call doesn't take down the rest
    of the dashboard.
  - Prompts stay small and are easier to tune per output type.

All prompts explicitly tell the model this is for INVESTIGATIVE SUPPORT on
a fictionalized/uploaded document, not for generating accusations treated
as fact -- profiles and questions are investigative leads for a human
officer to verify, not conclusions.
"""
from app.services.ai_service import generate, generate_json

SYSTEM_PROMPT = (
    "You are an assistant supporting a police investigator by analyzing the "
    "text of a First Information Report (FIR). You surface structured leads, "
    "open questions, and a plausible next-steps roadmap. You never invent "
    "facts not present or reasonably inferable from the text -- if something "
    "is unclear, say so explicitly rather than guessing. Output must be "
    "strictly valid JSON with no markdown formatting or commentary when a "
    "JSON schema is requested."
)


def clean_ocr_text(raw_text: str) -> str:
    """
    Fix OCR artifacts (broken words, stray line breaks, misread characters)
    without altering the actual factual content of the FIR.
    """
    if not raw_text or not raw_text.strip():
        return ""

    prompt = f"""The following text was extracted via OCR from a scanned FIR
(First Information Report) and likely contains broken words, misplaced line
breaks, and misrecognized characters.

Clean it up:
- Fix obvious OCR character errors (e.g. "l" vs "1", "O" vs "0") only when
  contextually unambiguous.
- Rejoin words split across line breaks.
- Preserve every fact, name, date, and number exactly as intended -- do not
  summarize, remove, or add information.
- Keep the original paragraph/section structure where it's discernible.

Return ONLY the cleaned text, no preamble or explanation.

RAW OCR TEXT:
---
{raw_text}
---"""
    return generate(prompt, system=SYSTEM_PROMPT)


def generate_questions(fir_text: str) -> list:
    """Investigative follow-up questions an officer should ask, derived from the FIR."""
    prompt = f"""Based on this FIR text, generate 8-12 specific investigative
follow-up questions an officer should ask to fill gaps or verify claims.
Group them implicitly by relevance (who/what/when/where/why/how) but return
a flat list.

Return strict JSON:
{{"questions": [{{"question": "...", "category": "who|what|when|where|why|how", "priority": "high|medium|low"}}]}}

FIR TEXT:
---
{fir_text}
---"""
    data = generate_json(prompt, system=SYSTEM_PROMPT)
    return data.get("questions", [])


def generate_profiles(fir_text: str) -> list:
    """Character/entity profiles (complainant, accused, witnesses, victims) mentioned in the FIR."""
    prompt = f"""Extract every person or entity mentioned in this FIR
(complainant, accused, victim, witness, officer, organization, etc.) and
build a short profile for each based ONLY on what the text states or
reasonably implies.

Return strict JSON:
{{"profiles": [
  {{
    "name": "...",
    "role": "complainant|accused|victim|witness|officer|other",
    "description": "1-3 sentence summary of what the FIR says about them",
    "known_details": ["short fact", "short fact"],
    "gaps": ["missing info investigators should establish about this person"]
  }}
]}}

If a person is referred to by relation only (e.g. "the complainant's
neighbor"), use that description as their name. Do not invent names.

FIR TEXT:
---
{fir_text}
---"""
    data = generate_json(prompt, system=SYSTEM_PROMPT)
    return data.get("profiles", [])


def generate_roadmap(fir_text: str) -> list:
    """Chronological investigation roadmap: ordered next steps."""
    prompt = f"""Based on this FIR, produce a chronological investigation
roadmap: an ordered sequence of concrete next steps an investigating officer
should take, from immediate actions to longer-term follow-up.

Return strict JSON:
{{"roadmap": [
  {{
    "step": 1,
    "title": "short title",
    "description": "1-2 sentence description of the action",
    "timeframe": "immediate|short-term|ongoing",
    "rationale": "why this step matters given the FIR content"
  }}
]}}

Aim for 6-10 steps.

FIR TEXT:
---
{fir_text}
---"""
    data = generate_json(prompt, system=SYSTEM_PROMPT)
    return data.get("roadmap", [])


def extract_locations(fir_text: str) -> list:
    """Place names mentioned in the FIR, for geocoding + map display."""
    prompt = f"""Extract every distinct place name mentioned in this FIR
(incident location, police station, addresses, landmarks, villages,
districts, etc.). Prefer specific, geocodable names over vague references.

Return strict JSON:
{{"locations": [
  {{"name": "...", "context": "why this place is relevant per the FIR"}}
]}}

FIR TEXT:
---
{fir_text}
---"""
    data = generate_json(prompt, system=SYSTEM_PROMPT)
    return data.get("locations", [])


def chat_advisor(fir_text: str, history: list, user_message: str) -> str:
    """
    Context-aware follow-up chat: answers investigator questions grounded in
    the specific FIR text, remembering prior turns in this session.
    """
    history_text = "\n".join(
        f"{turn['role'].upper()}: {turn['content']}" for turn in history[-10:]
    )
    prompt = f"""You are advising an investigator about this specific FIR.
Answer their question grounded in the FIR text below. If the FIR doesn't
contain enough information to answer, say so plainly and suggest what to
verify instead of speculating as fact.

FIR TEXT:
---
{fir_text}
---

CONVERSATION SO FAR:
{history_text}

INVESTIGATOR: {user_message}

Respond conversationally, concisely, and only as ADVISOR (do not repeat the
"INVESTIGATOR:" label or restate the question)."""
    return generate(prompt, system=SYSTEM_PROMPT)


def full_analysis(fir_text: str) -> dict:
    """Run every analysis step and bundle results (used after upload/rescan)."""
    return {
        "questions": generate_questions(fir_text),
        "profiles": generate_profiles(fir_text),
        "roadmap": generate_roadmap(fir_text),
        "locations": extract_locations(fir_text),
    }
