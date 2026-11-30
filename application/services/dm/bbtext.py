"""dm's BbText: stored as BB code, rendered per the `X-Dm-Bb-Render-Mode` request header (Html by default)."""

import html
import re
from typing import Optional

RENDER_MODE_HEADER = "X-Dm-Bb-Render-Mode"

_SIMPLE_TAGS = {"b": "b", "i": "i", "u": "u", "s": "s", "quote": "blockquote", "code": "pre"}
_TAG = re.compile(r"\[(/?)([a-z]+)(?:=([^\]]*))?\]", re.IGNORECASE)


def _to_html(value: str) -> str:
    def replace(match: re.Match[str]) -> str:
        closing, name, argument = match.group(1), match.group(2).lower(), match.group(3)
        if name in _SIMPLE_TAGS:
            return f"<{closing}{_SIMPLE_TAGS[name]}>"
        if name == "url":
            return "</a>" if closing else f'<a href="{argument or ""}">'
        return match.group(0)

    return _TAG.sub(replace, html.escape(value, quote=False)).replace("\n", "<br/>")


def render(value: Optional[str], mode: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    if mode == "Bb":
        return value
    if mode == "Text":
        return _TAG.sub("", value)
    return _to_html(value)
