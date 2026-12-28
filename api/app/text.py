"""Small text helpers shared by the lookups and the checks."""
import re

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ة": "ه"})
_ARABIC = re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufeff]")


def ascii_digits(text: str) -> str:
    """Arabic-Indic and Persian digits as 0-9, and the Arabic decimal and thousands signs as . and ,"""
    return text.translate(_DIGITS)


def arabic_plain(text: str) -> str:
    """Arabic in one spelling, for matching: no vowel marks or stretching, one alef, ي for ى and ه for ة."""
    return _MARKS.sub("", ascii_digits(text)).translate(_LETTERS)


def arabic_share(text: str) -> float:
    letters = re.findall(r"[^\W\d_]", text)
    return sum(bool(_ARABIC.match(c)) for c in letters) / len(letters) if letters else 0.0
