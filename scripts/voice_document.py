"""Prepare readable Markdown without fetching links or executing code."""

import textwrap
from pathlib import Path


def markdown_text(source, include_code=False):
    from markdown_it import MarkdownIt

    lines = []
    in_table = False
    cells = []
    for token in MarkdownIt("commonmark").enable("table").parse(source):
        if token.type in ("fence", "code_block"):
            lines.append(
                token.content.strip() if include_code else "Code block skipped."
            )
        elif token.type == "tr_open":
            cells = []
        elif token.type == "tr_close":
            lines.append(". ".join(cells))
        elif token.type == "inline":
            text = "".join(
                " " if item.type in ("softbreak", "hardbreak") else item.content
                for item in token.children
                if item.type
                in ("text", "code_inline", "image", "softbreak", "hardbreak")
            ).strip()
            if in_table:
                cells.append(text)
            elif text:
                lines.append(text)
        elif token.type == "table_open":
            in_table = True
        elif token.type == "table_close":
            in_table = False
    return "\n\n".join(lines)


def pages(text):
    result = []
    for para in text.split("\n\n"):
        for part in textwrap.wrap(para, width=600, break_on_hyphens=False):
            if result and len(result[-1]) + len(part) + 2 <= 600:
                result[-1] += "\n\n" + part
            else:
                result.append(part)
    return result or [""]


def read_file(path, include_code=False):
    path = Path(path)
    if not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError("Choose a text file under 2 MB")
    source = path.read_text(encoding="utf-8-sig")
    if "\x00" in source:
        raise ValueError("Choose a UTF-8 text file")
    if path.suffix.lower() in {".md", ".mdx", ".markdown"}:
        source = markdown_text(source, include_code)
    if not source.strip():
        raise ValueError("No readable text")
    return source


def selected_text(text):
    """Remove the dictation envelope only on a complete, marked user request."""
    text = text.strip()
    start, end = "[User request]", "[End user request]"
    if text.startswith(start) and end in text:
        body, tail = text[len(start) :].split(end, 1)
        if not tail.strip() or tail.lstrip().startswith(
            "[Accessibility response instruction]"
        ):
            return body.strip()
    return text


def kokoro_text(text):
    # The pinned English frontend rejects the literal square bracket phonemes.
    return text.replace("[", " left bracket ").replace("]", " right bracket ").strip()
