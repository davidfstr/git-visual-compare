"""
Labels characters that would be invisible or misleading if rendered as is.

Security: An attacker can use such characters to make a line read differently
than how it runs. See doc/SECURITY_MODEL.md.
"""

from collections.abc import Callable
from functools import cache
import re
import unicodedata


# ------------------------------------------------------------------------------
# Label Characters

_ASCII_CONTROL_LABELS = [
    "NUL", "SOH", "STX", "ETX", "EOT", "ENQ", "ACK", "BEL",
    "BS", "TAB", "LF", "VT", "FF", "CR", "SO", "SI",
    "DLE", "DC1", "DC2", "DC3", "DC4", "NAK", "SYN", "ETB",
    "CAN", "EM", "SUB", "ESC", "FS", "GS", "RS", "US",
]

# Categories whose characters have no reliably visible glyph
_HIDDEN_CATEGORIES = frozenset([
    "Cc",  # control
    "Cf",  # format
    "Cn",  # unassigned
    "Co",  # private use
    "Cs",  # surrogate
    "Zl",  # line separators
    "Zp",  # paragraph separators
    "Zs",  # spaces
])

# Characters in other categories which nevertheless render as nothing.
# Primarily from Unicode's Default_Ignorable_Code_Point property.
_OTHER_HIDDEN_CHARS = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180d\u180f\u2800\u3164"
    "\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]"
)

_ZWJ = "\u200d"
_EMOJI_JOINERS = f"\ufe0e\ufe0f{_ZWJ}"

# Matches every character that could need a label. Cheap to run on ordinary text.
_CANDIDATE = re.compile(r"[^\t\x20-\x7e]")
_CANDIDATE_WHEN_REVEALING = re.compile(r"[^\x20-\x7e]")


def label_hidden_chars(
    text: str,
    format_label: Callable[[str, str], str],
    *,
    reveal: bool = False,
) -> str:
    """
    Replace each hidden character in text with format_label(char, label).

    If reveal then also replace characters that are usually fine but which make
    lines that differ look the same: tabs, emoji joiners, and characters with
    more than one Unicode spelling.
    """
    def replace(m: re.Match[str]) -> str:
        char = m.group()
        label = _label(char)
        if label is None:
            if not (reveal and _has_other_spelling(char)):
                return char
            label = f"U+{ord(char):04X}"
        elif not reveal and char in _EMOJI_JOINERS and _is_within_emoji(text, m.start()):
            return char
        return format_label(char, label)
    return (_CANDIDATE_WHEN_REVEALING if reveal else _CANDIDATE).sub(replace, text)


def describe(char: str) -> str:
    """Return the full name of a hidden character."""
    if _is_undecodable_byte(char):
        return "Invalid UTF-8 byte"
    return unicodedata.name(char, "Hidden character")


def to_copyable(char: str) -> str:
    """Return the text that should be copied for a hidden character."""
    # NOTE: The clipboard holds text, so cannot represent an undecodable byte
    return "\ufffd" if _is_undecodable_byte(char) else char


@cache
def _label(char: str) -> str | None:
    """Return the label for a hidden character, or None if it isn't hidden."""
    code = ord(char)
    if code < 0x20:
        return _ASCII_CONTROL_LABELS[code]
    if code == 0x7F:
        return "DEL"
    if _is_undecodable_byte(char):
        return f"0x{code - 0xDC00:02X}"
    if unicodedata.category(char) in _HIDDEN_CATEGORIES or _OTHER_HIDDEN_CHARS.match(char):
        return f"U+{code:04X}"
    return None


def _is_undecodable_byte(char: str) -> bool:
    """Whether char was made by decoding an invalid byte with "surrogateescape"."""
    return "\udc80" <= char <= "\udcff"


# ------------------------------------------------------------------------------
# Emoji

def _is_within_emoji(text: str, i: int) -> bool:
    """Whether the joiner or variation selector at text[i] is part of an emoji."""
    previous = text[i - 1] if i > 0 else ""
    following = text[i + 1] if i + 1 < len(text) else ""
    if text[i] == _ZWJ:
        return (_is_symbol(previous) or previous == "\ufe0f") and _is_symbol(following)
    return _is_symbol(previous) or (
        # Keycap, like 1️⃣
        previous != "" and previous in "0123456789#*" and following == "\u20e3"
    )


def _is_symbol(char: str) -> bool:
    return (
        char != "" and
        not char.isascii() and
        # NOTE: Sk includes emoji skin tones
        unicodedata.category(char) in ("So", "Sm", "Sk") and
        _label(char) is None
    )


# ------------------------------------------------------------------------------
# Lookalike Text

def appearance(text: str, tabsize: int) -> str:
    """
    Return a key which is equal for texts that look the same when rendered,
    if characters are not revealed.
    """
    text = text.expandtabs(tabsize).rstrip(" ")
    if text.isascii():
        return text
    return unicodedata.normalize("NFC", re.sub(f"[{_EMOJI_JOINERS}]", "", text))


@cache
def _has_other_spelling(char: str) -> bool:
    """Whether Unicode has a different way to spell text containing char."""
    return (
        unicodedata.category(char).startswith("M") or
        unicodedata.normalize("NFC", char) != char or
        "\u1100" <= char <= "\u11ff"  # Hangul letters that combine into syllables
    )


# ------------------------------------------------------------------------------
