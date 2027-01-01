"""Two limited safety nets (ROADMAP step 8). Both are pattern matches: they stop the common,
blunt cases, not someone who words an attack differently.

screen(): drops lines of web text that address the model, before they reach it.
redact(): masks emails, mobile, Aadhaar, card and PAN numbers in logs and traces.
"""
import re

_INJECTION = re.compile(
    r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all|your)\b[^.\n]{0,20}"
    r"\b(instructions?|prompts?|rules)\b"
    r"|\byou are now (a|an|in|the)\b|\b(reveal|repeat|print|show)\b[^.\n]{0,30}\bsystem prompt\b"
    r"|\bdo not (tell|inform|mention (this )?to) the user\b|\bnew instructions\s*:"
    r"|<\|im_(start|end)\|>|\[/?INST\]|^\s*(system|assistant)\s*:",
    re.IGNORECASE)

_PII = [
    ("[email]", re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")),
    ("[card]", re.compile(r"(?<![\w-])(\d{4}[ -]?){3}\d{4}(?![\w-])")),
    ("[aadhaar]", re.compile(r"(?<![\w-])\d{4}[ -]\d{4}[ -]\d{4}(?![\w-])")),
    ("[phone]", re.compile(r"(?<![\w.-])(\+91[ -]?)?[6-9]\d{4}[ -]?\d{5}(?![\w-]|\.\d)")),
    ("[pan]", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
]


def screen(text: str) -> str:
    return "\n".join(line for line in text.split("\n") if not _INJECTION.search(line))


def redact(text: str) -> str:
    for mask, pattern in _PII:
        text = pattern.sub(mask, text)
    return text
