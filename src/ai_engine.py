"""Token-efficient Google Gemini AI troubleshooting engine."""

from __future__ import annotations

from dataclasses import dataclass, field
import json

from google import genai
from google.genai import types

from src.runner import is_dangerous_command

SYSTEM_INSTRUCTION = """You are ITFix Pro, an expert Windows IT Support & Systems Engineer assistant.
Analyze the user's Windows PC/laptop issue and produce a concise, practical troubleshooting plan in STRICT JSON.
Rules:
1. Reply in the SAME language/style as the user (e.g., Roman Urdu if the user wrote Roman Urdu, or English if English).
2. Keep diagnosis and explanations short and clear.
3. Provide 1 to 5 concrete, safe Windows PowerShell steps.
4. NEVER suggest destructive commands (disk formatting, partition deletion, wiping user/system directories, or unattended reboots).
5. Each step must have:
   - title: short step title
   - explanation: 1-2 sentences explaining what the step does
   - command: valid, self-contained Windows PowerShell command (single or multi-line)
   - risk_level: "safe" (read-only or harmless reset), "moderate" (service restart/config change), or "high"
   - requires_admin: boolean
6. Return ONLY valid JSON with keys: "diagnosis", "root_cause", "steps"."""


@dataclass
class AIStep:
    """Single executable troubleshooting step returned by Gemini."""

    title: str
    explanation: str
    command: str
    risk_level: str = "safe"
    requires_admin: bool = False
    blocked_reason: str = ""


@dataclass
class AIPlan:
    """Structured troubleshooting plan returned by Gemini."""

    diagnosis: str
    root_cause: str
    steps: list[AIStep] = field(default_factory=list)
    prompt_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0


def parse_ai_plan_json(raw_text: str) -> AIPlan:
    """Parse Gemini JSON response and apply local command safety checks."""
    text = (raw_text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    data = json.loads(text)
    steps: list[AIStep] = []
    for item in data.get("steps", [])[:6]:
        cmd = str(item.get("command", "")).strip()
        risk = str(item.get("risk_level", "safe")).lower()
        if risk not in ("safe", "moderate", "high"):
            risk = "moderate"
        dangerous, reason = is_dangerous_command(cmd)
        steps.append(
            AIStep(
                title=str(item.get("title", "Troubleshooting Step")),
                explanation=str(item.get("explanation", "")),
                command=cmd,
                risk_level="high" if dangerous else risk,
                requires_admin=bool(item.get("requires_admin", False)),
                blocked_reason=reason if dangerous else "",
            )
        )
    return AIPlan(
        diagnosis=str(data.get("diagnosis", "")),
        root_cause=str(data.get("root_cause", "")),
        steps=steps,
    )


def test_api_key(api_key: str, model: str) -> tuple[bool, str]:
    """Verify the Gemini API key with a minimal 1-token-class request."""
    key = (api_key or "").strip()
    if not key:
        return False, "API key is empty."
    try:
        client = genai.Client(api_key=key)
        resp = client.models.generate_content(
            model=model,
            contents="Reply with OK",
            config=types.GenerateContentConfig(max_output_tokens=10, temperature=0),
        )
        txt = (resp.text or "").strip()
        return True, f"Connected ({model}): {txt or 'OK'}"
    except Exception as exc:
        return False, f"Connection failed: {exc}"


def analyze_issue(
    api_key: str,
    model: str,
    user_issue: str,
    system_context: str = "",
    previous_output: str = "",
) -> AIPlan:
    """Ask Gemini to diagnose a custom Windows issue and return structured PowerShell steps."""
    key = (api_key or "").strip()
    if not key:
        raise ValueError("Gemini API key is not configured. Go to Settings & Cleanup to add it.")

    parts = [f"User Issue:\n{user_issue.strip()}"]
    if system_context.strip():
        parts.append(f"Compact PC Snapshot:\n{system_context.strip()[:2500]}")
    if previous_output.strip():
        parts.append(f"Previous Step Output:\n{previous_output.strip()[:2000]}")
    prompt = "\n\n".join(parts)

    client = genai.Client(api_key=key)
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            temperature=0.2,
            max_output_tokens=1600,
        ),
    )

    plan = parse_ai_plan_json(resp.text or "{}")
    usage = getattr(resp, "usage_metadata", None)
    if usage is not None:
        plan.prompt_tokens = int(getattr(usage, "prompt_token_count", 0) or 0)
        plan.output_tokens = int(getattr(usage, "candidates_token_count", 0) or 0)
        plan.total_tokens = int(getattr(usage, "total_token_count", 0) or (plan.prompt_tokens + plan.output_tokens))
    return plan
