"""Render trusted compiled MCEL host markup."""
from __future__ import annotations
import html

VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}

def render(node):
    if "text" in node:
        return html.escape(node["text"], quote=False)
    tag = node["tag"]
    if not tag.replace("-", "").isalnum():
        raise ValueError(f"Invalid tag: {tag!r}")
    attrs = "".join(
        " " + key + "=\"" + html.escape(str(value), quote=True) + "\""
        for key, value in node.get("attrs", {}).items()
    )
    opening = "<" + tag + attrs + ">"
    if tag in VOID:
        if node.get("children"):
            raise ValueError(f"Void node {tag!r} has children")
        return opening
    return opening + "".join(render(child) for child in node.get("children", [])) + "</" + tag + ">"
