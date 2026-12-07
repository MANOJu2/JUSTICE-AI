"""
ai_service.py
--------------
Single choke-point for every AI call the app makes (OCR cleanup, question
generation, profile generation, roadmap generation, chat advisor).

Why funnel everything through one module:
  - The Gemini <-> OpenAI fallback logic only needs to be written once.
  - Every caller gets the same retry/error handling instead of duplicating it.
  - Swapping providers later (e.g. adding Claude via the Anthropic API) only
    touches this file.

Provider order:
  1. Gemini, called through a Google Apps Script Web App that proxies the
     request (this project's README notes GEMINI_APPS_SCRIPT_URL as the
     deployed proxy -- useful when direct Gemini API access is geofenced
     or rate-limited for the hackathon's API key).
  2. OpenAI, used automatically if Gemini errors, times out, or returns
     an empty response.

Both branches are optional: if neither key/URL is configured, callers get a
clear RuntimeError rather than a silent empty string, so the UI can surface
"AI not configured" instead of pretending to have generated something.
"""
import json
import logging
import os

import requests

logger = logging.getLogger(__name__)

GEMINI_APPS_SCRIPT_URL = os.environ.get("GEMINI_APPS_SCRIPT_URL")
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY")
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")

REQUEST_TIMEOUT = 45


class AIServiceError(RuntimeError):
    pass


def _call_gemini(prompt: str, system: str = "") -> str:
    if not GEMINI_APPS_SCRIPT_URL:
        raise AIServiceError("GEMINI_APPS_SCRIPT_URL not configured")

    payload = {
        "apiKey": GEMINI_API_KEY,  # Apps Script proxy expects the key in the body
        "system": system,
        "prompt": prompt,
    }
    resp = requests.post(GEMINI_APPS_SCRIPT_URL, json=payload, timeout=REQUEST_TIMEOUT)
    resp.raise_for_status()
    data = resp.json()

    # Apps Script proxies commonly just relay Gemini's generateContent shape,
    # but may also be customized to return {"text": "..."}. Handle both.
    if isinstance(data, dict):
        if "text" in data:
            return data["text"]
        candidates = data.get("candidates") or []
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            if parts and "text" in parts[0]:
                return parts[0]["text"]
    raise AIServiceError(f"Unexpected Gemini proxy response shape: {data!r}")


def _call_openai(prompt: str, system: str = "") -> str:
    if not OPENAI_API_KEY:
        raise AIServiceError("OPENAI_API_KEY not configured")

    try:
        from openai import OpenAI
        client = OpenAI(api_key=OPENAI_API_KEY)
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        resp = client.chat.completions.create(
            model=OPENAI_MODEL,
            messages=messages,
            temperature=0.3,
        )
        return resp.choices[0].message.content
    except ImportError:
        # SDK not installed: fall back to a raw HTTP call so the app still works.
        headers = {
            "Authorization": f"Bearer {OPENAI_API_KEY}",
            "Content-Type": "application/json",
        }
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        body = {"model": OPENAI_MODEL, "messages": messages, "temperature": 0.3}
        resp = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers=headers, json=body, timeout=REQUEST_TIMEOUT,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


def generate(prompt: str, system: str = "", prefer: str = "gemini") -> str:
    """
    Run a prompt through the preferred provider, falling back to the other
    on any failure. Raises AIServiceError only if BOTH fail / are unconfigured.
    """
    providers = [_call_gemini, _call_openai] if prefer == "gemini" else [_call_openai, _call_gemini]
    last_err = None

    for provider in providers:
        try:
            result = provider(prompt, system)
            if result and result.strip():
                return result.strip()
        except Exception as exc:  # noqa: BLE001 - we want to try the next provider regardless of failure type
            logger.warning("AI provider %s failed: %s", provider.__name__, exc)
            last_err = exc
            continue

    raise AIServiceError(
        "All AI providers failed or are unconfigured. "
        "Check GEMINI_APPS_SCRIPT_URL/GEMINI_API_KEY and OPENAI_API_KEY. "
        f"Last error: {last_err}"
    )


def generate_json(prompt: str, system: str = "", prefer: str = "gemini") -> dict:
    """
    Same as generate(), but strips markdown code fences and parses JSON.
    Used for every structured-output call (profiles, roadmap, locations)
    so parsing failures are handled in one place instead of at each call site.
    """
    raw = generate(prompt, system=system, prefer=prefer)
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    cleaned = cleaned.strip()

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        # Last resort: find the first {...} or [...] block in the text.
        start_candidates = [i for i in (cleaned.find("{"), cleaned.find("[")) if i != -1]
        if not start_candidates:
            raise AIServiceError(f"AI did not return parseable JSON: {raw[:300]}")
        start = min(start_candidates)
        end = max(cleaned.rfind("}"), cleaned.rfind("]")) + 1
        try:
            return json.loads(cleaned[start:end])
        except json.JSONDecodeError as exc:
            raise AIServiceError(f"AI did not return parseable JSON: {raw[:300]}") from exc
