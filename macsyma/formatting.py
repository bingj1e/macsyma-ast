"""Formatting helpers for numeric tokens and legacy text output."""

from __future__ import annotations

import re
from typing import Optional


NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"


def number_value(s: str) -> Optional[float]:
    try:
        return float(s)
    except ValueError:
        return None


def format_number(s: str) -> str:
    token = s.strip()
    if token.startswith("+"):
        token = token[1:]

    sign = ""
    if token.startswith("-"):
        sign = "-"
        token = token[1:]

    if "e" in token or "E" in token:
        parts = re.split(r"[eE]", token, maxsplit=1)
        if len(parts) != 2:
            return s
        mantissa, exponent = parts
        if mantissa.startswith("."):
            mantissa = "0" + mantissa
        if "." in mantissa:
            mantissa = mantissa.rstrip("0").rstrip(".")
        if not mantissa:
            mantissa = "0"

        exp_sign = ""
        if exponent.startswith(("+", "-")):
            if exponent[0] == "-":
                exp_sign = "-"
            exponent = exponent[1:]
        exponent = exponent.lstrip("0") or "0"

        if mantissa == "0":
            return "0"
        return f"{sign}{mantissa}e{exp_sign}{exponent}"

    if token.startswith("."):
        token = "0" + token
    if "." in token:
        token = token.rstrip("0").rstrip(".")
    if not token:
        token = "0"
    if token == "0":
        return "0"
    return sign + token


def is_number_token(s: str) -> bool:
    return bool(re.fullmatch(NUM, s))


def format_offset(offset: str) -> str:
    if not offset:
        return ""
    sign = offset[0]
    body = format_number(offset[1:])
    if body == "0":
        return ""
    return f"{sign}{body}"


__all__ = ["number_value", "format_number", "is_number_token", "format_offset"]
