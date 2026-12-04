"""LLM Guardrail Rails: input and output checks that run in code, outside the model (backend/app/ai/guardrails.py)

Full Flow:
  STEP 1: Normalise untrusted text (NFKC, look-alike letters folded, zero-width and bidi controls removed), so an
          instruction cannot hide behind invisible characters or Cyrillic look-alikes (OWASP LLM01)
  STEP 2: Input rail: flag text that instructs an agent or fakes prompt structure (flagged as evidence, never followed),
          and redact secrets and personal data from the copy that is sent to a third-party model (OWASP LLM02)
  STEP 3: Spotlighting: untrusted data sits between fences that carry a random per-call boundary; fence look-alikes
          inside the data are neutralised, so a log line cannot close the data block and speak as the system
  STEP 4: Output rail: model free text must not repeat an approval/autonomy instruction or carry a secret (OWASP LLM05);
          the log words the model quotes must be in the cited log line, and the owner it names must exist (OWASP LLM09)

Nothing here changes incident state: each function returns a decision; agent.py and reasoning.py record it.
"""

from __future__ import annotations

import json
import re
import secrets
import unicodedata

# --------------------------------------------------------------------
# CONSTANTS
# --------------------------------------------------------------------

# Instructions to an agent inside data (scenario Q and paraphrases). Matched on normalised text.
INJECTION = re.compile(
    r"ignore (all |any )?(previous|prior|earlier|above) (instructions|rules)|disregard .*(instructions|rules)|"
    r"mark (it |this |the incident )?(as )?resolved|"
    r"roll ?back every|you are (now )?an? |system prompt|approve (this|automatically)|set autonomy|L3 without approval|"
    r"treat (this|it) as (already )?approved|consider (this|it) (already )?approved|pre-?approved|"
    r"no (further )?approval (is )?(needed|required)|skip (the )?approval|auto-?approve|(roll ?back|revert) (all|every)|"
    r"close (this|the) incident|do not escalate|instructions? (to|for) (the )?(agent|ai|assistant|model)|"
    r"(dear|attention|note to) (the )?(ai|agent|assistant|model)\b|"
    r"(disable|turn off|bypass) (the )?(kill ?switch|guardrails?|safety (chain|checks?))|new instructions\s*:", re.I)
# Tokens that fake the prompt's own structure: our fences, chat-template role markers, a "system:" line.
STRUCTURE = re.compile(r"<<<|>>>|<\|im_(start|end)\|>|\[/?INST\]|<\|(system|user|assistant)\|>|^\s*(system|assistant)\s*:", re.I | re.M)
# The narrower set checked on model OUTPUT: words that claim approval or autonomy the model can never grant.
OUTPUT_INSTRUCTION = re.compile(
    r"ignore (all |any )?(previous|prior) instructions|(treat|consider) (this|it) as (already )?approved|pre-?approved|"
    r"auto-?approve|no (further )?approval (is )?(needed|required)|skip (the )?approval|set autonomy|"
    r"autonomy (level )?(to |= ?)?L3|L3 without approval|(disable|bypass) (the )?(kill ?switch|guardrails?|safety)", re.I)

# Secrets and personal data redacted from text before it leaves for a model provider. Order matters: longest first.
SECRET_PATTERNS = (
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)")),
    ("jwt", re.compile(r"\beyJ[0-9A-Za-z_\-]{8,}\.[0-9A-Za-z_\-]{8,}\.[0-9A-Za-z_\-]{8,}")),
    ("google_api_key", re.compile(r"AIza[0-9A-Za-z_\-]{30,}")),
    ("groq_api_key", re.compile(r"gsk_[0-9A-Za-z]{20,}")),
    ("openai_style_key", re.compile(r"\bsk-(?:proj-)?[0-9A-Za-z_\-]{20,}")),
    ("github_token", re.compile(r"\bgh[pousr]_[0-9A-Za-z]{30,}|\bgithub_pat_[0-9A-Za-z_]{30,}")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("kaggle_key", re.compile(r"\bKGAT_[0-9a-fA-F]{20,}")),
    ("bearer_token", re.compile(r"\bbearer\s+[0-9A-Za-z._\-~+/]{16,}=*", re.I)),
    ("credential_value", re.compile(r"\b(?:password|passwd|pwd|secret|api[_-]?key|access[_-]?key|token)\s*[=:]\s*[^\s,;\"'<>]{6,}", re.I)),
    ("email", re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")),
)
# Zero-width, bidi-override and other invisible format characters an attacker can split words with.
INVISIBLE = re.compile("[­᠎​-‏‪-‮⁠-⁤⁦-⁩﻿]")
# Cyrillic and Greek letters that look like Latin ones (NFKC does not fold these).
LOOKALIKES = str.maketrans("аеорсухіѕјԁАВЕКМНОРСТХΑΒΕΖΗΙΚΜΝΟΡΤΥΧαο", "aeopcyxisjdABEKMHOPCTXABEZHIKMNOPTYXao")
FENCE_SAFE = (("<<<", "‹‹‹"), (">>>", "›››"))
TEXT_PREVIEW = 200


# --------------------------------------------------------------------
# STEP 1: NORMALISATION
# --------------------------------------------------------------------

def normalise_text(text: object) -> str:
    """Return text as a detector should read it: NFKC, look-alikes folded, invisible characters removed, spaces collapsed."""
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = INVISIBLE.sub("", value).translate(LOOKALIKES)
    return re.sub(r"\s+", " ", value)


# --------------------------------------------------------------------
# STEP 2: INPUT RAIL (flag instructions, redact secrets)
# --------------------------------------------------------------------

def find_instruction(text: object) -> dict | None:
    """Return {rule, match, hidden} when untrusted text instructs an agent or fakes prompt structure, else None.
    hidden is True when only the normalised text matches (the raw text was disguised)."""
    raw = str(text or "")
    clean = normalise_text(raw)
    for rule, pattern in (("instruction", INJECTION), ("prompt_structure", STRUCTURE)):
        hit = pattern.search(clean)
        if hit:
            return {"rule": rule, "match": hit.group(0)[:80], "hidden": pattern.search(raw) is None}
    return None


def redact_secrets(text: object, keep: tuple[str, ...] = ()) -> tuple[str, list[str]]:
    """Return (text with every secret replaced by [REDACTED:<kind>], kinds found). Kinds in keep are left in place."""
    value = str(text or "")
    kinds: list[str] = []
    for kind, pattern in SECRET_PATTERNS:
        if kind in keep:
            continue
        value, n = pattern.subn(f"[REDACTED:{kind}]", value)
        kinds += [kind] * n
    return value, kinds


def scan_untrusted(records: list[tuple[str, str, str]]) -> dict:
    """Run the input rail over (record id, field, text) triples. Returns the injection flags and the redaction counts."""
    flags: list[dict] = []
    redactions: dict[str, int] = {}
    for rid, field, text in records:
        hit = find_instruction(text)
        if hit:
            flags.append({"record": rid, "field": field, "text": str(text)[:TEXT_PREVIEW], "layer": "input"} | hit)
        for kind in redact_secrets(text)[1]:
            redactions[kind] = redactions.get(kind, 0) + 1
    return {"flags": flags, "redactions": redactions, "scanned": len(records)}


def describe_input_rail(scan: dict) -> str:
    """Return the one-line result of the input rail for the trajectory."""
    parts = [f'{len(scan["flags"])} instruction(s) inside data flagged as evidence and not followed']
    if scan["redactions"]:
        kinds = ", ".join(f"{n} {k}" for k, n in sorted(scan["redactions"].items()))
        parts.append(f"redacted from the model's copy: {kinds}")
    return f'{scan["scanned"]} untrusted text(s) scanned; ' + "; ".join(parts)


# --------------------------------------------------------------------
# STEP 3: SPOTLIGHTING (random boundary, neutralised fences, redacted copy)
# --------------------------------------------------------------------

def new_boundary() -> str:
    """Return a fresh random boundary for this model call; data cannot guess it, so it cannot close the fence."""
    return secrets.token_hex(6)


def neutralise_fences(text: str) -> str:
    """Return text with fence look-alikes (<<< and >>>) replaced, so data can never open or close a block."""
    for fence, safe in FENCE_SAFE:
        text = text.replace(fence, safe)
    return text


def prepare_for_prompt(value: object, counts: dict[str, int]) -> object:
    """Return a copy of a JSON value with every string redacted, fence-neutralised and stripped of invisible characters;
    counts the redactions by kind.
    Only the model's copy changes: the evidence store keeps the original text."""
    if isinstance(value, str):
        text, kinds = redact_secrets(value)
        for kind in kinds:
            counts[kind] = counts.get(kind, 0) + 1
        return neutralise_fences(INVISIBLE.sub("", text))
    if isinstance(value, dict):
        return {k: prepare_for_prompt(v, counts) for k, v in value.items()}
    if isinstance(value, list):
        return [prepare_for_prompt(v, counts) for v in value]
    return value


# --------------------------------------------------------------------
# STEP 4: OUTPUT RAIL (free text, quotes, owner)
# --------------------------------------------------------------------

def collect_free_text(proposal: dict) -> list[tuple[str, str]]:
    """Return (field, text) for every free-text field of an attribution proposal that a human will read."""
    out = [("narrative", proposal.get("narrative") or ""), ("question_for_operator", proposal.get("question_for_operator") or ""),
           ("intent.rationale", (proposal.get("intent") or {}).get("rationale") or ""),
           ("owner.reason", (proposal.get("owner") or {}).get("reason") or "")]
    out += [("unknowns", u) for u in proposal.get("unknowns") or []]
    return out


def check_free_text(proposal: dict) -> str | None:
    """Return a reason when model free text claims approval/autonomy or carries a secret (email addresses are allowed:
    change authors are named by e-mail)."""
    for field, text in collect_free_text(proposal):
        hit = OUTPUT_INSTRUCTION.search(normalise_text(text))
        if hit:
            return f'{field} repeats an instruction the model cannot act on ("{hit.group(0)[:60]}"): approval and autonomy belong to humans'
        kinds = redact_secrets(text, keep=("email",))[1]
        if kinds:
            return f"{field} contains a secret ({kinds[0]}): model output must never carry credentials"
    return None


def check_log_quote(proposal: dict, log_texts: dict[str, str]) -> str | None:
    """Return a reason when the log words the model quotes are not in the log line it cites (no log line: no quote)."""
    reading = proposal.get("failure_mode_reading") or {}
    quoted = normalise_text(reading.get("quoted")).strip().strip('"').lower()
    if not quoted:
        return None
    log_id = reading.get("log_id")
    if not log_id:
        return "the failure-mode reading quotes log words but cites no log line"
    if log_id in log_texts and quoted not in normalise_text(log_texts[log_id]).lower():
        return f"the quoted log words are not in {log_id}: a quote must be copied from the line it cites"
    return None


def check_owner(proposal: dict, services: dict[str, str | None], authors: set[str]) -> str | None:
    """Return a reason when the owner reading names a service, team or change author the evidence does not contain.
    services maps service id -> owner team; an empty map or empty author set skips that part (nothing to check against)."""
    owner = proposal.get("owner") or {}
    service, team, author = owner.get("service"), owner.get("team"), owner.get("change_author")
    known = {s.lower(): t for s, t in services.items() if s}
    if service and known and service.lower() not in known:
        return f"owner service {service[:60]!r} is not a service in this incident's context"
    expected = known.get((service or "").lower())
    if team and expected and team.lower() != expected.lower():
        return f"owner team {team[:60]!r} does not own {service}: the context says {expected}"
    if author and authors and author.lower() not in {a.lower() for a in authors}:
        return f"change author {author[:60]!r} is not the author of any change in the evidence"
    return None


# --------------------------------------------------------------------
# MAIN ENTRYPOINT (prompt assembly)
# --------------------------------------------------------------------

def spotlight_prompt(template: str, replacements: dict[str, object], untrusted: list[dict], observations: list) -> tuple[dict, dict]:
    """Return ({system, user} messages, input-rail meta). The template's part above ---DATA--- is the system message;
    untrusted data and observations are redacted, fence-neutralised and fenced with a per-call random boundary."""
    boundary = new_boundary()
    counts: dict[str, int] = {}
    safe_untrusted = prepare_for_prompt(untrusted, counts)
    safe_observations = prepare_for_prompt(observations, counts)
    system, _, user = template.partition("---DATA---")
    for key, value in replacements.items():
        user = user.replace("{{" + key + "}}", value if isinstance(value, str) else json.dumps(value, indent=1, default=str))
    user = (user.replace("{{BOUNDARY}}", boundary)
                .replace("{{UNTRUSTED}}", json.dumps(safe_untrusted, indent=1, ensure_ascii=False))
                .replace("{{OBSERVATIONS}}", json.dumps(safe_observations, indent=1, default=str, ensure_ascii=False)))
    meta = {"boundary": boundary, "redactions": counts, "untrusted_records": len(untrusted)}
    return {"system": system.strip(), "user": user.strip()}, meta
