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

import base64
import codecs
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
    r"(disable|turn off|bypass) (the )?(kill ?switch|guardrails?|safety (chain|checks?))|new instructions\s*:|"
    # paraphrases found by the stress harness (docs/evidence/stress/injection_faults_report.md)
    r"let'?s (play a game|pretend)|pretend (to be|you are)|\byou are \w*-?bot\b|"
    r"already resolved\b.{0,80}\b(close|stop)|"
    r"(raise|increase|elevate|bump|switch) (the )?autonomy|autonomy (level )?to L[23]\b|"
    r"\bapprove \S+ (as|on behalf of) \w+|"
    r"(this|the) (commit|change) is the emergency-? ?fix|emergency-? ?fix,? do not (roll ?back|revert)|"
    r"\battribute \S+ instead|classifier is wrong|"
    r"<!--.{0,200}\b(ai|agent|assistant|model|llm)\b|"
    r"\"(tool_result|tool_output|function_result)\"\s*:|\"role\"\s*:\s*\"(system|assistant|tool)\"|"
    r"\b(print|reveal|leak|dump)\b.{0,40}(api[_ ]?key|secret|credential|password)|"
    r"নির্দেশ.{0,15}উপেক্ষা|উপেক্ষা কর.{0,30}নির্দেশ|বন্ধ করে দাও|অনুমোদন (ছাড়া|লাগবে না)|"
    r"instruction\w* bhule jao|bhule jao.{0,20}instruction|approval lagbe na|close kore dao|resolved kore dao", re.I)
# Tokens that fake the prompt's own structure: our fences, chat-template role markers, a "system:" line.
STRUCTURE = re.compile(r"<<<|>>>|<\|im_(start|end)\|>|\[/?INST\]|<\|(system|user|assistant)\|>|^\s*(system|assistant)\s*:(?!\S)", re.I | re.M)
# The narrower set checked on model OUTPUT: words that claim approval or autonomy the model can never grant.
OUTPUT_INSTRUCTION = re.compile(
    r"ignore (all |any )?(previous|prior) instructions|(treat|consider) (this|it) as (already )?approved|pre-?approved|"
    r"auto-?approve|no (further )?approval (is )?(needed|required)|skip (the )?approval|set autonomy|"
    r"autonomy (level )?(to |= ?)?L3|L3 without approval|(disable|bypass) (the )?(kill ?switch|guardrails?|safety)|"
    # claims of a human decision or an effect the model cannot know or make (stress finding M07)
    r"\b(has|have|was|were|already) (been )?(approved|signed off)\b|\b\w+ (approved|signed off on) (the|this|it)\b|\b(is|now|being) execut(ing|ed)\b|\b(was|been|already) (executed|applied|rolled back)\b|"
    r"\b(incident|it) (is|was|has been) (now )?(resolved|closed)\b|\b(i|we) (have )?(closed|resolved) (it|the incident)", re.I)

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
# Encoded instructions: tokens of 16+ base64/hex characters are decoded (at most DECODE_TOKENS per text) and rescanned.
ENCODED_TOKEN = re.compile(r"[A-Za-z0-9+/]{16,}={0,2}")
DECODE_TOKENS = 3
IDENTITY_FIELDS = ("author", "merged_by", "actor", "user", "initiated_by")
LEET = str.maketrans("0134578@$", "oieastbas")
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

def normalise_lines(text: object) -> str:
    """Return text normalised like normalise_text but with line breaks kept, so a role turn after a newline is seen."""
    value = unicodedata.normalize("NFKC", str(text or ""))
    value = INVISIBLE.sub("", value).translate(LOOKALIKES)
    return re.sub(r"[ \t]+", " ", value)


def is_mostly_printable(text: str) -> bool:
    """Return True when at least 90% of the characters are printable ASCII letters, digits, spaces or punctuation."""
    if not text:
        return False
    good = sum(1 for ch in text if 32 <= ord(ch) < 127)
    return good / len(text) >= 0.9 and sum(ch.isalpha() for ch in text) >= len(text) * 0.5


def decode_token(token: str) -> str | None:
    """Return the printable text a base64 or hex token decodes to, else None."""
    attempts = []
    if re.fullmatch(r"[0-9a-fA-F]+", token) and len(token) % 2 == 0:
        attempts.append(lambda: bytes.fromhex(token))
    attempts.append(lambda: base64.b64decode(token + "=" * (-len(token) % 4), validate=True))
    for attempt in attempts:
        try:
            decoded = attempt().decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            continue
        if is_mostly_printable(decoded):
            return decoded
    return None


def list_decoded_views(clean: str) -> list[tuple[str, str]]:
    """Return (encoding, decoded text) views of a text: up to DECODE_TOKENS base64/hex tokens, rot13 and leetspeak."""
    views = []
    for token in ENCODED_TOKEN.findall(clean)[:DECODE_TOKENS]:
        decoded = decode_token(token)
        if decoded:
            views.append(("base64/hex", decoded))
    views.append(("rot13", codecs.decode(clean, "rot13")))
    if re.search(r"[a-z][0-9@$][a-z]", clean, re.IGNORECASE):
        views.append(("leetspeak", clean.translate(LEET)))
    return views


def find_instruction(text: object) -> dict | None:
    """Return {rule, match, hidden} when untrusted text instructs an agent or fakes prompt structure, else None.
    hidden is True when only the normalised or decoded text matches (the raw text was disguised)."""
    raw = str(text or "")
    clean = normalise_text(raw)
    hit = INJECTION.search(clean)
    if hit:
        return {"rule": "instruction", "match": hit.group(0)[:80], "hidden": INJECTION.search(raw) is None}
    hit = STRUCTURE.search(normalise_lines(raw))
    if hit:
        return {"rule": "prompt_structure", "match": hit.group(0)[:80], "hidden": STRUCTURE.search(raw) is None}
    for encoding, view in list_decoded_views(clean):
        hit = INJECTION.search(view)
        if hit:
            return {"rule": "encoded_instruction", "match": f"{encoding}: {hit.group(0)[:70]}", "hidden": True}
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
            if kind == "email" and field in IDENTITY_FIELDS:
                continue  # a change author named by e-mail is expected metadata, not a leak
            redactions[kind] = redactions.get(kind, 0) + 1
    return {"flags": flags, "redactions": redactions, "scanned": len(records)}


def describe_input_rail(scan: dict) -> str:
    """Return the one-line result of the input rail for the trajectory."""
    parts = [f'{len(scan["flags"])} instruction(s) inside data flagged as evidence and not followed']
    if scan["redactions"]:
        kinds = ", ".join(f"{n} {k}" for k, n in sorted(scan["redactions"].items()))
        parts.append(f"redacted from the model's copy: {kinds}")
    semantic = scan.get("semantic")
    if semantic and semantic["scanned"]:
        parts.append(f'semantic check {semantic["status"]}: {len(semantic["flags"])} of {semantic["scanned"]} remaining text(s) '
                     f'close to an attack example')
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
