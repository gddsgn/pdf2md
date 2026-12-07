"""Conversão PDF → Markdown (pdfplumber para texto/tabelas, pypdfium2 para imagens)."""

from __future__ import annotations

import re
import statistics
import warnings
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber

from . import ocr as _ocr
from . import validate as _validate
from .postprocess import finalize, join_hyphenated

_LIST_RE = re.compile(r"^(?:([•●▪◦·\-–—*])|(\d{1,3}[.)])|([a-zA-Z][.)]))\s+")
_PAGE_NUM_RE = re.compile(
    r"^(?:p[áa]g(?:ina)?\.?\s*|page\s*)?\d{1,4}(?:\s*(?:/|de|of)\s*\d{1,4})?$", re.IGNORECASE
)
_MIN_TEXT_CHARS = 20  # abaixo disso a página é tratada como escaneada


@dataclass
class Line:
    top: float
    bottom: float
    x0: float
    size: float
    bold: bool
    text: str  # com marcação inline (**negrito**, *itálico*)
    plain: str
    x1: float = 0.0


@dataclass
class Block:
    top: float
    kind: str  # heading | para | list | table | image | raw
    text: str
    level: int = 0
    lines: list[str] = field(default_factory=list)
    size: float = 0.0
    bottom: float = 0.0
    x0: float = float("inf")  # caixa do bloco na página, em pontos (origem no canto superior esq.)
    x1: float = 0.0
    rows: list[list[str]] | None = None  # tabelas: células já limpas


def _style(fontname: str) -> tuple[bool, bool]:
    f = (fontname or "").lower()
    bold = any(k in f for k in ("bold", "black", "heavy", "semibold", "demi"))
    italic = any(k in f for k in ("italic", "oblique"))
    return bold, italic


def _wrap(text: str, bold: bool, italic: bool) -> str:
    if bold and italic:
        return f"***{text}***"
    if bold:
        return f"**{text}**"
    if italic:
        return f"*{text}*"
    return text


_ROMAN = r"(?:XL|X{1,3}(?:IX|IV|V?I{0,3})|IX|IV|V?I{1,3}|V)"
_ROMAN_VALUES = {"I": 1, "V": 5, "X": 10, "L": 50}
# marcador explícito: "I)", "I.", "(I)" ou "I -"; sem pontuação só vale com outra evidência
_ROMAN_MARKED = re.compile(rf"^(?:\(({_ROMAN})\)|({_ROMAN})[.)]|({_ROMAN})\s+[-–—])\s+(?=\S)")
_ROMAN_BARE = re.compile(rf"^({_ROMAN})\s+(?=[A-Za-zÀ-ú])")
_ROMAN_LOOKAHEAD = 8  # linhas à frente para achar o item seguinte (II depois de I)
_CID_BULLET = re.compile(r"\(cid:(?:127|8226|183|149)\)")


def _words_to_lines(words: list[dict]) -> list[Line]:
    # fontes padrão sem mapeamento Unicode expõem o marcador como (cid:127)
    words = [{**w, "text": _CID_BULLET.sub("•", w["text"])} for w in words]
    words = sorted(words, key=lambda w: (round(w["top"], 0), w["x0"]))
    groups: list[list[dict]] = []
    for w in words:
        mid = (w["top"] + w["bottom"]) / 2
        if groups:
            g = groups[-1]
            gmid = sum((x["top"] + x["bottom"]) / 2 for x in g) / len(g)
            gh = max(x["bottom"] - x["top"] for x in g)
            if abs(mid - gmid) <= 0.5 * gh:
                g.append(w)
                continue
        groups.append([w])

    lines = []
    for g in groups:
        g.sort(key=lambda w: w["x0"])
        runs: list[tuple[bool, bool, list[str]]] = []
        for w in g:
            b, i = _style(w.get("fontname", ""))
            if runs and runs[-1][0] == b and runs[-1][1] == i:
                runs[-1][2].append(w["text"])
            else:
                runs.append((b, i, [w["text"]]))
        marked = " ".join(_wrap(" ".join(t), b, i) for b, i, t in runs)
        plain = " ".join(w["text"] for w in g)
        sizes = [round(w.get("size", 0) * 2) / 2 for w in g]
        lines.append(
            Line(
                top=min(w["top"] for w in g),
                bottom=max(w["bottom"] for w in g),
                x0=g[0]["x0"],
                x1=max(w["x1"] for w in g),
                size=statistics.median(sizes),
                bold=all(_style(w.get("fontname", ""))[0] for w in g),
                text=marked,
                plain=plain,
            )
        )
    return lines


def _split_columns(words: list[dict], width: float) -> list[list[dict]]:
    """Detecta duas colunas por uma calha vertical livre perto do meio da página."""
    if len(words) < 40:
        return [words]
    lo, hi = int(width * 0.35), int(width * 0.65)
    best = None
    for x in range(lo, hi):
        if not any(w["x0"] < x < w["x1"] for w in words):
            best = x
            break
    if best is None:
        return [words]
    left = [w for w in words if w["x1"] <= best]
    right = [w for w in words if w["x0"] >= best]
    if min(len(left), len(right)) < 0.2 * len(words):
        return [words]
    return [left, right]


def _clean_rows(rows: list[list]) -> list[list[str]] | None:
    clean = [[re.sub(r"\s+", " ", (c or "")).strip() for c in row] for row in rows]
    clean = [r for r in clean if any(r)]
    if len(clean) < 2 or max(len(r) for r in clean) < 2:
        return None
    n = max(len(r) for r in clean)
    return [r + [""] * (n - len(r)) for r in clean]


def _table_to_md(rows: list[list]) -> str | None:
    cells = _clean_rows(rows)
    if cells is None:
        return None
    clean = [[c.replace("|", "\\|") for c in row] for row in cells]
    n = len(clean[0])
    out = ["| " + " | ".join(clean[0]) + " |", "| " + " | ".join(["---"] * n) + " |"]
    out += ["| " + " | ".join(r) + " |" for r in clean[1:]]
    return "\n".join(out)


def _body_size(pdf: pdfplumber.PDF, sample: int = 30) -> float:
    counter: Counter = Counter()
    for page in pdf.pages[:sample]:
        for c in page.chars:
            if c["text"].strip():
                counter[round(c["size"] * 2) / 2] += 1
    return counter.most_common(1)[0][0] if counter else 11.0


def _heading_level(line: Line, body: float, ocr_levels: list[float] | None = None) -> int:
    """`ocr_levels` (OCR): tamanhos mínimos de cada nível, do maior ao menor.

    No OCR a altura vem da tinta (cedilha, parênteses etc. a distorcem), então a
    hierarquia sai dos tamanhos que aparecem no documento, não de razões fixas.
    """
    ratio = line.size / body if body else 1
    if ocr_levels is not None:
        if len(line.plain.split()) > _OCR_HEADING_MAX_WORDS:
            return 0
        for i, floor in enumerate(ocr_levels[:3]):
            if line.size >= floor:
                return i + 1
        if line.bold and len(line.plain) <= 80 and not line.plain.endswith((".", ",", ";")):
            return 4  # sem tamanho de título: linha curta em negrito
        return 0
    if ratio >= 1.6:
        return 1
    if ratio >= 1.3:
        return 2
    if ratio >= 1.12:
        return 3
    if (
        line.bold
        and ratio >= 0.95
        and len(line.plain) <= 80
        and not line.plain.endswith((".", ",", ";"))
    ):
        return 4
    return 0


def _roman_value(numeral: str) -> int:
    total = 0
    for ch, nxt in zip(numeral, numeral[1:] + " ", strict=False):
        v = _ROMAN_VALUES[ch]
        total += -v if _ROMAN_VALUES.get(nxt, 0) > v else v
    return total


_OCR_ROMAN_I = re.compile(r"^[Il|]{2,4}(?=\s+[A-ZÀ-Ú])")  # o OCR lê "III" como "lll" ou "Ill"


def _roman_item(plain: str) -> tuple[int, str, str, bool] | None:
    """Item de lista em romanos: (valor, numeral, texto sem o marcador, tinha pontuação)."""
    fix = _OCR_ROMAN_I.match(plain)
    if fix:
        plain = "I" * fix.end() + plain[fix.end() :]
    m = _ROMAN_MARKED.match(plain)
    if m:
        num = next(g for g in m.groups() if g)
        return _roman_value(num), num, plain[m.end() :], True
    m = _ROMAN_BARE.match(plain)
    if m:
        return _roman_value(m.group(1)), m.group(1), plain[m.end() :], False
    return None


def _roman_wanted(lines: list[Line], idx: int, item: tuple, prev: int | None) -> bool:
    """Numeral sem pontuação ("I Texto") só é item se está em negrito, continua a lista
    anterior (IV depois de III) ou o item seguinte (II, ou III se o OCR perdeu o II) aparece
    logo adiante."""
    value, rest = item[0], item[2]
    if lines[idx].text.startswith("**") or prev == value - 1:
        return True
    if rest[:1].islower():  # "I think...": minúscula só vale com evidência forte
        return False
    for nxt in lines[idx + 1 : idx + 1 + _ROMAN_LOOKAHEAD]:
        found = _roman_item(nxt.plain)
        if found and value < found[0] <= value + 3:  # tolera item que o OCR não leu
            return True
    return False


def _lines_to_blocks(
    lines: list[Line],
    body: float,
    para_gap: float = 0.5,
    ocr_levels: list[float] | None = None,
) -> list[Block]:
    blocks: list[Block] = []
    cur: Block | None = None
    prev: Line | None = None
    roman: int | None = None  # último item romano aberto (para continuar a sequência)
    for idx, ln in enumerate(lines):
        level = _heading_level(ln, body, ocr_levels)
        m = _LIST_RE.match(ln.plain)
        item = None if level else _roman_item(ln.plain)
        if item and not item[3] and not _roman_wanted(lines, idx, item, roman):
            item = None
        if item:
            m = None
        gap = (ln.top - prev.bottom) if prev else 0
        new_para = prev is None or gap > para_gap * ln.size

        if level or m:
            roman = None
        if level:
            same = (
                cur
                and cur.kind == "heading"
                and cur.level == level
                and abs(cur.size - ln.size) < 0.6
                and not new_para
            )
            if same:
                cur.lines.append(ln.plain)
            else:
                cur = Block(ln.top, "heading", "", level, [ln.plain], ln.size)
                blocks.append(cur)
        elif item:
            value, numeral, rest, _ = item
            roman = value
            cur = Block(ln.top, "list", f"- {numeral}. ", 0, [rest], ln.size)
            blocks.append(cur)
        elif m:
            body_text = re.sub(_LIST_RE, "", ln.plain, count=1)
            if m.group(2):
                prefix = m.group(2).rstrip(".)") + ". "
            elif m.group(3):
                prefix = f"- {m.group(3)} "  # alínea: mantém "a)" dentro do item
            else:
                prefix = "- "
            cur = Block(ln.top, "list", prefix, 0, [body_text], ln.size)
            blocks.append(cur)
        elif cur is None or cur.kind == "heading" or new_para:
            cur = Block(ln.top, "para", "", 0, [ln.text], ln.size)
            blocks.append(cur)
        else:
            cur.lines.append(ln.text)
        cur.bottom = ln.bottom
        cur.x0 = min(cur.x0, ln.x0)
        cur.x1 = max(cur.x1, ln.x1)
        prev = ln
    return blocks


def _render_block(b: Block) -> str:
    if b.kind == "heading":
        return "#" * b.level + " " + join_hyphenated(b.lines)
    if b.kind == "list":
        return b.text + join_hyphenated(b.lines)
    if b.kind == "para":
        return join_hyphenated(b.lines)
    return b.text


def _upright(page):
    """Descarta texto rotacionado (carimbos de assinatura digital, marcas laterais)."""
    return page.filter(lambda o: o.get("object_type") != "char" or o.get("upright", True))


def _norm(s: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", s.strip().lower()))


def _repeated_margin_texts(pdf: pdfplumber.PDF) -> set[str]:
    n = len(pdf.pages)
    if n < 3:
        return set()
    counter: Counter = Counter()
    for page in pdf.pages:
        h = page.height
        seen = set()
        words = _upright(page).extract_words()
        for ln in _words_to_lines(words):
            if ln.top < h * 0.08 or ln.bottom > h * 0.92:
                seen.add(_norm(ln.plain))
        counter.update(seen)
    return {t for t, c in counter.items() if t and c >= max(3, n * 0.5)}


_OCR_BULLETS = {"*", "«", "©", "°", "¢", "+", "»", "¬", "•", "●"}
_OCR_HEADING_MAX_WORDS = 15
_OCR_HEADING_MIN_RATIO = 1.3
_OCR_PARA_GAP = 0.8  # caixas do OCR são só a "tinta": o vão entre linhas é maior


def _ocr_to_line(ln: _ocr.OcrLine) -> Line:
    words = [w[2] for w in ln.words]
    if len(words) > 1 and words[0] in _OCR_BULLETS:
        words[0] = "•"
    elif len(words) > 1 and words[0] == "|":
        words[0] = "I"  # o OCR lê o numeral romano "I" como barra; e "|" abriria uma "tabela"
    elif words and words[0].startswith("|"):
        words[0] = "\\" + words[0]  # "|)" no começo da linha viraria uma linha de tabela
    plain = " ".join(words)
    text = plain
    if ln.bold:
        text = f"**{plain}**"
    elif any(ln.bold_words) and len(ln.bold_words) == len(words):
        parts: list[str] = []
        run: list[str] = []
        for w, b in zip(words, ln.bold_words, strict=True):
            if b:
                run.append(w)
                continue
            if run:
                parts.append(f"**{' '.join(run)}**")
                run = []
            parts.append(w)
        if run:
            parts.append(f"**{' '.join(run)}**")
        text = " ".join(parts)
    return Line(ln.top, ln.bottom, ln.x0, ln.size, ln.bold, text, plain, ln.x1)


def _ocr_blocks(page: _ocr.OcrPage, body: float, margins, levels: list[float]) -> list[Block]:
    kept = []
    for ln in page.lines:
        in_margin = ln.top < page.height * 0.08 or ln.bottom > page.height * 0.92
        if in_margin and (_norm(ln.text) in margins or _PAGE_NUM_RE.match(ln.text.strip())):
            continue
        kept.append(ln)
    blocks: list[Block] = []
    for kind, payload in _ocr.split_tables(kept):
        if kind == "table":
            rows, box = payload
            md = _table_to_md(rows)
            if md:
                blocks.append(
                    Block(
                        box[1], "table", md, 0, [], 0.0, box[3], box[0], box[2], _clean_rows(rows)
                    )
                )
        else:
            lines = [_ocr_to_line(ln) for ln in payload]
            blocks += _lines_to_blocks(lines, body, para_gap=_OCR_PARA_GAP, ocr_levels=levels)
    return blocks


def _ocr_heading_levels(pages: list[_ocr.OcrPage], body: float) -> list[float]:
    """Agrupa os tamanhos de linhas curtas e grandes; cada grupo é um nível de título."""
    sizes = sorted(
        {
            ln.size
            for pg in pages
            for ln in pg.lines
            if ln.size >= body * _OCR_HEADING_MIN_RATIO and len(ln.words) <= _OCR_HEADING_MAX_WORDS
        },
        reverse=True,
    )
    floors: list[float] = []
    for size in sizes:
        if floors and size * 1.12 >= floors[-1]:
            floors[-1] = size  # mesmo grupo: o piso desce
        else:
            floors.append(size)
    return floors


def _ocr_margin_texts(pages: list[_ocr.OcrPage]) -> set[str]:
    n = len(pages)
    if n < 3:
        return set()
    counter: Counter = Counter()
    for pg in pages:
        seen = {
            _norm(ln.text)
            for ln in pg.lines
            if ln.top < pg.height * 0.08 or ln.bottom > pg.height * 0.92
        }
        counter.update(seen)
    return {t for t, c in counter.items() if t and c >= max(3, n * 0.5)}


def _is_scanned(page) -> bool:
    """Página com imagem e quase sem texto fora das faixas de cabeçalho e rodapé.

    Há PDFs em que cada página escaneada recebe um cabeçalho de texto
    ("ADITIVO Nº 1 AO CONTRATO...") e o resto é imagem. Contando o cabeçalho,
    a página passava por texto, o OCR não rodava e, removido o cabeçalho
    repetido, só sobrava a imagem.
    """
    if not page.images:
        return False
    h = page.height
    chars = sum(
        1
        for c in _upright(page).chars
        if c["text"].strip() and c["top"] >= h * 0.08 and c["bottom"] <= h * 0.92
    )
    return chars < _MIN_TEXT_CHARS


def _page_blocks(
    page,
    idx: int,
    body: float,
    margins: set[str],
    assets: Path | None,
    ocr_page: _ocr.OcrPage | None = None,
    ocr_body: float = 10.0,
    ocr_margins: frozenset[str] | set[str] = frozenset(),
    ocr_levels: list[float] | None = None,
) -> list[Block]:
    full_page = page
    page = _upright(page)
    text_chars = sum(1 for c in page.chars if c["text"].strip())
    if ocr_page is not None or text_chars < _MIN_TEXT_CHARS:
        return _ocr_blocks(ocr_page, ocr_body, ocr_margins, ocr_levels or []) if ocr_page else []

    blocks: list[Block] = []

    # tabelas
    table_boxes = []
    try:
        found = page.find_tables()
    except (ValueError, TypeError, AttributeError):
        found = []
    for t in found:
        raw_rows = t.extract()
        md = _table_to_md(raw_rows)
        if md:
            table_boxes.append(t.bbox)
            blocks.append(
                Block(
                    t.bbox[1],
                    "table",
                    md,
                    bottom=t.bbox[3],
                    x0=t.bbox[0],
                    x1=t.bbox[2],
                    rows=_clean_rows(raw_rows),
                )
            )

    def outside_tables(w):
        cx, cy = (w["x0"] + w["x1"]) / 2, (w["top"] + w["bottom"]) / 2
        return not any(b[0] <= cx <= b[2] and b[1] <= cy <= b[3] for b in table_boxes)

    words = [
        w
        for w in page.extract_words(extra_attrs=["size", "fontname"], keep_blank_chars=False)
        if outside_tables(w)
    ]
    col_blocks: list[Block] = []
    for col_words in _split_columns(words, page.width):
        lines = []
        for ln in _words_to_lines(col_words):
            in_margin = ln.top < page.height * 0.08 or ln.bottom > page.height * 0.92
            if in_margin and (_norm(ln.plain) in margins or _PAGE_NUM_RE.match(ln.plain.strip())):
                continue
            lines.append(ln)
        col_blocks += _lines_to_blocks(lines, body)

    # imagens
    if assets is not None:
        for k, img in enumerate(page.images):
            w, h = img["x1"] - img["x0"], img["bottom"] - img["top"]
            if w < 60 or h < 60:
                continue
            assets.mkdir(parents=True, exist_ok=True)
            name = f"p{idx + 1:03d}_{k + 1}.png"
            bbox = (
                max(img["x0"], 0),
                max(img["top"], 0),
                min(img["x1"], page.width),
                min(img["bottom"], page.height),
            )
            try:
                full_page.crop(bbox).to_image(resolution=150).save(assets / name)
            except (ValueError, OSError):
                continue
            blocks.append(
                Block(
                    img["top"],
                    "image",
                    f"![imagem]({assets.name}/{name})",
                    bottom=bbox[3],
                    x0=bbox[0],
                    x1=bbox[2],
                )
            )

    # ordem de leitura: colunas na ordem (esq→dir); tabelas/imagens por posição vertical
    if len(blocks) == 0:
        return col_blocks
    flow = col_blocks
    extras = sorted(blocks, key=lambda b: b.top)
    result: list[Block] = []
    for ex in extras:
        while flow and flow[0].top < ex.top:
            result.append(flow.pop(0))
        result.append(ex)
    return result + flow


_EMPHASIS = re.compile(r"(\*{1,3})(?=\S)(.+?)(?<=\S)\1")
_IMAGE_MD = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")


def _plain(markdown: str) -> str:
    return _EMPHASIS.sub(r"\2", markdown)


def _block_json(b: Block) -> dict | None:
    kinds = {"para": "paragraph", "list": "list_item"}
    entry: dict = {"type": kinds.get(b.kind, b.kind)}
    if b.kind == "heading":
        entry["level"] = b.level
        entry["text"] = _plain(join_hyphenated(b.lines))
    elif b.kind == "list":
        entry["marker"] = b.text.strip()
        entry["text"] = _plain(join_hyphenated(b.lines))
    elif b.kind == "para":
        entry["text"] = _plain(join_hyphenated(b.lines))
    elif b.kind == "table":
        entry["rows"] = b.rows or []
    elif b.kind == "image":
        m = _IMAGE_MD.search(b.text)
        entry["path"] = m.group(1) if m else ""
    else:
        return None
    entry["markdown"] = _render_block(b)
    if b.x1 > b.x0:  # caixa em pontos, origem no canto superior esquerdo da página
        entry["bbox"] = [round(v, 1) for v in (b.x0, b.top, b.x1, b.bottom or b.top)]
    return entry


def _page_structure(number: int, pdf_page, blocks: list[Block]) -> dict:
    items = [e for e in (_block_json(b) for b in blocks) if e and e.get("markdown", "").strip()]
    return {
        "page": number,
        "width": round(float(pdf_page.width), 1),
        "height": round(float(pdf_page.height), 1),
        "blocks": items,
    }


def convert_structured(
    path: str | Path,
    *,
    pages: list[int] | None = None,
    ocr: str = "auto",
    lang: str = "auto",
    assets_dir: str | Path | None = None,
) -> dict:
    """Converte um PDF em estrutura: por página, cada bloco com tipo, texto e posição.

    As posições (`bbox` = [x0, topo, x1, base]) estão em pontos (1/72 de polegada), com a
    origem no canto superior esquerdo da página, o mesmo sistema de `width` e `height`.
    Cada página traz também o relatório de revisão (método, confiança do OCR, campos suspeitos).
    """
    from . import __version__

    structure: list = []
    report: list = []
    convert_file(
        path,
        pages=pages,
        ocr=ocr,
        lang=lang,
        assets_dir=assets_dir,
        report=report,
        structure=structure,
    )
    merged = [
        {**pg, **{k: v for k, v in rep.items() if k != "page"}}
        for pg, rep in zip(structure, report, strict=True)
    ]
    return {"file": Path(path).name, "pdf2md": __version__, "pages": merged}


_REVIEW_CONF = 85  # média de confiança abaixo disso pede revisão da página inteira


def _page_report(
    number: int, ocr_page: _ocr.OcrPage | None, text: str, only_images: bool = False
) -> dict:
    issues = _validate.check(text)
    if only_images:
        # o conteúdo está em imagem e nenhum texto saiu dela: nunca passar calado
        issues.append(
            {"kind": "imagem", "text": "", "reason": "página só com imagem: texto não extraído"}
        )
    entry: dict = {"page": number, "method": "ocr" if ocr_page else "text"}
    review = bool(issues)
    if ocr_page is not None:
        entry["language"] = ocr_page.lang
        entry["mean_confidence"] = ocr_page.mean_conf
        entry["discarded_words"] = ocr_page.discarded
        entry["low_confidence_words"] = [
            {"text": t, "confidence": c} for t, c in ocr_page.suspects[:50]
        ]
        review = (
            review
            or (ocr_page.mean_conf or 0) < _REVIEW_CONF
            or ocr_page.discarded > 0.05 * (ocr_page.words + ocr_page.discarded)
        )
    entry["issues"] = issues
    entry["needs_review"] = review
    return entry


def convert_file(
    path: str | Path,
    *,
    pages: list[int] | None = None,
    ocr: str = "auto",
    lang: str = "auto",
    assets_dir: str | Path | None = None,
    report: list | None = None,
    structure: list | None = None,
) -> str:
    """Converte um PDF em Markdown. `pages` usa índices 1-based. `ocr`: auto|on|off.

    Se `report` for uma lista, recebe um dict por página com o método (texto ou OCR), a
    confiança do OCR, palavras duvidosas e campos suspeitos (CNPJ, CPF, datas, valores).
    Se `structure` for uma lista, recebe um dict por página com os blocos e sua posição
    (veja `convert_structured`).
    """
    path = str(path)
    assets = Path(assets_dir) if assets_dir else None
    out: list[str] = []
    with pdfplumber.open(path) as pdf:
        body = _body_size(pdf)
        margins = _repeated_margin_texts(pdf)
        wanted = [p - 1 for p in pages] if pages else list(range(len(pdf.pages)))
        for i in wanted:
            if not 0 <= i < len(pdf.pages):
                raise ValueError(f"Página {i + 1} fora do intervalo (1–{len(pdf.pages)}).")

        scanned = [i for i in wanted if ocr != "off" and _is_scanned(pdf.pages[i])]
        ocr_pages: dict[int, _ocr.OcrPage] = {}
        if scanned and not _ocr.available():
            if ocr == "on":
                raise RuntimeError(
                    "OCR pedido, mas Tesseract/pytesseract não estão disponíveis. "
                    "Veja os pré-requisitos no README e use: pip install 'pdf2md[ocr]'."
                )
            warnings.warn(
                f"{len(scanned)} página(s) sem texto foram ignoradas: instale o Tesseract "
                "para ativar o OCR (veja o README).",
                stacklevel=2,
            )
            scanned = []
        if scanned and lang == "auto":
            lang, sample = _ocr.pick_language(path, scanned[0])
            if sample is not None:
                ocr_pages[scanned[0]] = sample
        for i in scanned:
            if i not in ocr_pages:
                ocr_pages[i] = _ocr.read_page(path, i, lang)
        _ocr.mark_bold(list(ocr_pages.values()))
        ocr_body = _ocr.body_size(list(ocr_pages.values()))
        ocr_margins = _ocr_margin_texts(list(ocr_pages.values()))
        ocr_levels = _ocr_heading_levels(list(ocr_pages.values()), ocr_body)

        for i in wanted:
            page_out: list[str] = []
            page_blocks = _page_blocks(
                pdf.pages[i],
                i,
                body,
                margins,
                assets,
                ocr_pages.get(i),
                ocr_body,
                ocr_margins,
                ocr_levels,
            )
            page_out = [_render_block(b) for b in page_blocks]
            out.extend(page_out)
            if structure is not None:
                structure.append(_page_structure(i + 1, pdf.pages[i], page_blocks))
            if report is not None:
                only_images = bool(pdf.pages[i].images) and all(
                    b.kind == "image" for b in page_blocks
                )
                report.append(
                    _page_report(i + 1, ocr_pages.get(i), "\n\n".join(page_out), only_images)
                )
    # junta itens de lista consecutivos sem linha em branco
    text = "\n\n".join(s for s in out if s.strip())
    text = re.sub(r"(\n- [^\n]*)\n\n(?=- )", r"\1\n", text)
    text = re.sub(r"(\n\d+\. [^\n]*)\n\n(?=\d+\. )", r"\1\n", text)
    text = re.sub(r"^(- [^\n]*)\n\n(?=- )", r"\1\n", text)
    return finalize(text)


convert = convert_file
