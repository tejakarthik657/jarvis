"""Plain text for a personal assistant: replies are read aloud and shown in a chat, so markdown syntax must not leak."""

from __future__ import annotations

import re

_BOLD = re.compile(r"(\*\*|__)(.+?)\1", re.S)
_ITALIC = re.compile(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])")
_BULLET = re.compile(r"^[ \t]*[-*•]\s+", re.M)
_HEADING = re.compile(r"^[ \t]*#{1,6}\s*", re.M)
_NUMBERED = re.compile(r"^[ \t]*(\d+)[.)]\s+", re.M)
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)]+)\)")


_ADDRESS = re.compile(r"^\s*(?:(?:hey|hi|hello|ok|okay|yo|hey there)[\s,]+)?(?:jarvis|jarvise|jarvys)\b[\s,.:!-]*", re.I)


def strip_address(text: str) -> str:
    """'Hey Jarvis, play ...' -> 'play ...' (the assistant answers to its name; a bare 'Hey Jarvis' stays as it is)."""
    out = _ADDRESS.sub("", text or "", count=1)
    return out.strip() or (text or "").strip()


_URL = re.compile(r"https?://\S+|www\.\S+", re.I)
_DOMAIN = re.compile(r"\b([a-z0-9][a-z0-9-]*)\.(com|in|org|net|io|ai|co|gov|edu)\b", re.I)
_QUOTES = re.compile(r"[\"“”„‟«»`´]|(?<!\w)['‘’]|['‘’](?!\w)")        # quotes, but keep the apostrophe in don't / user's
_PAUSE = re.compile(r"\s*(?:(?<!\d):(?!\d)|;|—|–|\s-\s|\s\|\s)\s*")        # : ; dashes -> a short pause (not 5:30)
_BRACKETS = re.compile(r"\s*[\(\[\{<]\s*([^)\]}>]*?)\s*[\)\]}>]")
_SYMBOLS = re.compile(r"[*_~#^=|\\<>{}\[\]@•·▪●○■□▶►→←↑↓✓✔✗✘★☆]")
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0000FE0F\U0000200D]")


def speakable(text: str) -> str:
    """Text for a voice to say: no quotes, colons, bullets, links or symbols that a TTS reads out or stumbles on.
    Only the audio is cleaned; what is shown on screen stays as written. Indian scripts pass through untouched."""
    if not text:
        return text
    t = plain(text)
    t = _URL.sub(" ", t)
    t = _DOMAIN.sub(r"\1 dot \2", t)
    t = re.sub(r"₹\s?([\d][\d,\.]*)", r"\1 rupees", t)
    t = re.sub(r"(\d)\s?%", r"\1 percent", t).replace("&", " and ")
    t = _EMOJI.sub(" ", t)
    t = _QUOTES.sub("", t)
    t = _BRACKETS.sub(r", \1,", t)
    t = re.sub(r"^\s*\d+[.)]\s+", "", t, flags=re.M)                         # "1. item" list numbers
    t = re.sub(r"\n+", ". ", t)                                              # line breaks and bullets become sentence breaks
    t = _PAUSE.sub(", ", t)
    t = t.replace("/", " ")
    t = _SYMBOLS.sub(" ", t)
    t = re.sub(r"\.{2,}|…", ".", t)
    t = re.sub(r"([!?])\1+", r"\1", t)
    t = re.sub(r"\s*,(\s*,)+", ",", t)                                       # ", ," -> ","
    t = re.sub(r"[,.]\s*\.", ".", t)
    t = re.sub(r"\s+([,.!?])", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ,.;-")
    return t + ("" if not t or t[-1] in ".!?।" else ".")


def plain(text: str) -> str:
    """Strip markdown (bold, italics, headings, backticks) and normalise bullets to '• ', one item per line."""
    if not text:
        return text
    t = _LINK.sub(r"\1", text)
    t = _BOLD.sub(r"\2", t)
    t = _ITALIC.sub(r"\1", t)
    t = _HEADING.sub("", t)
    t = t.replace("`", "")
    # a model sometimes puts "- item" bullets inline in one paragraph: split them onto their own lines
    t = re.sub(r"(?<=[.:!?”\"')\]])\s+-\s+(?=[A-Z0-9])", "\n- ", t)
    t = _BULLET.sub("• ", t)
    t = _NUMBERED.sub(lambda m: f"{m.group(1)}. ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()
