"""Limpeza do texto: hifenização, espaços e linhas em branco."""

from __future__ import annotations

import re

_HYPHEN = re.compile(r"(\w)-\n(\w)")


def clean_paragraph_text(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text).strip()


def join_hyphenated(lines: list[str]) -> str:
    """Junta linhas de um parágrafo, desfazendo hifenização de fim de linha."""
    out = ""
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if out.endswith("-") and out[-2:-1].isalpha() and line[:1].islower():
            out = out[:-1] + line
        else:
            out = f"{out} {line}" if out else line
    return out


def finalize(markdown: str) -> str:
    markdown = re.sub(r"\n{3,}", "\n\n", markdown)
    return markdown.strip() + "\n"
