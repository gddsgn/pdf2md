"""OCR de páginas sem camada de texto (opcional: pip install pdf2md[ocr] + Tesseract).

Usa o TSV do Tesseract (posição e altura de cada palavra) para reconstruir linhas,
o que permite reaproveitar a detecção de títulos, listas e tabelas do texto normal.
"""

from __future__ import annotations

import shutil
import statistics
from dataclasses import dataclass, field

DPI = 300
MIN_CONF = 30  # descarta palavras que o Tesseract mal reconheceu
_MAX_CELL_WORDS = 6  # células de tabela são curtas; prosa em colunas não vira tabela
_MIN_TABLE_ROWS = 3
_ROTATED_RATIO = 1.5


@dataclass
class OcrLine:
    top: float
    bottom: float
    x0: float
    x1: float
    size: float  # altura típica das palavras (percentil 75), em pontos
    words: list[tuple[float, float, str]] = field(default_factory=list)  # x0, x1, texto

    @property
    def text(self) -> str:
        return " ".join(w[2] for w in self.words)


@dataclass
class OcrPage:
    width: float
    height: float
    lines: list[OcrLine]


def available() -> bool:
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return shutil.which("tesseract") is not None


_LINE_MIN_PX = int(DPI * 0.4)  # traço escuro contínuo de 10 mm ou mais é tratado como linha
_MAX_DARK_FRACTION = 0.35  # páginas quase pretas (fotos, fundo escuro) ficam como estão


def _runs(mask_1d):
    import numpy as np

    padded = np.concatenate(([0], mask_1d.astype(np.int8), [0]))
    diff = np.diff(padded)
    return np.flatnonzero(diff == 1), np.flatnonzero(diff == -1)


def remove_rules(image):
    """Apaga linhas de grade (bordas de tabela, filetes) que o Tesseract confunde com texto."""
    import numpy as np
    from PIL import Image

    gray = np.array(image.convert("L"))
    dark = gray < 150
    if dark.mean() > _MAX_DARK_FRACTION:
        return image
    rules = np.zeros_like(dark)
    for y in range(dark.shape[0]):
        for a, b in zip(*_runs(dark[y]), strict=True):
            if b - a >= _LINE_MIN_PX:
                rules[y, a:b] = True
    for x in range(dark.shape[1]):
        for a, b in zip(*_runs(dark[:, x]), strict=True):
            if b - a >= _LINE_MIN_PX:
                rules[a:b, x] = True
    if not rules.any():
        return image
    grown = rules.copy()  # cobre o serrilhado nas bordas do traço
    for d in (1, 2):
        for axis in (0, 1):
            grown |= np.roll(rules, d, axis) | np.roll(rules, -d, axis)
    gray[grown] = 255
    return Image.fromarray(gray)


def read_page(pdf_path: str, page_index: int, lang: str = "por+eng") -> OcrPage:
    import pypdfium2 as pdfium
    import pytesseract

    scale = DPI / 72
    pdf = pdfium.PdfDocument(pdf_path)
    try:
        image = pdf[page_index].render(scale=scale).to_pil()
    finally:
        pdf.close()
    image = remove_rules(image)
    data = pytesseract.image_to_data(image, lang=lang, output_type=pytesseract.Output.DICT)

    groups: dict[tuple, list[tuple[float, float, float, float, str]]] = {}
    for i, raw in enumerate(data["text"]):
        text = (raw or "").strip()
        if not text:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf < MIN_CONF:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        left, top = data["left"][i] / scale, data["top"][i] / scale
        width, height = data["width"][i] / scale, data["height"][i] / scale
        if len(text) >= 3 and height > _ROTATED_RATIO * width:
            continue  # texto girado (carimbo de assinatura na margem): caixa estreita e alta
        groups.setdefault(key, []).append((left, left + width, top, top + height, text))

    lines = []
    for ws in groups.values():  # ordem de leitura do próprio Tesseract (blocos/colunas)
        ws.sort(key=lambda w: w[0])
        lines.append(
            OcrLine(
                top=min(w[2] for w in ws),
                bottom=max(w[3] for w in ws),
                x0=ws[0][0],
                x1=max(w[1] for w in ws),
                size=_line_size(ws),
                words=[(w[0], w[1], w[4]) for w in ws],
            )
        )
    return OcrPage(image.width / scale, image.height / scale, lines)


_TALL_GLYPHS = set("()[]{}/|\\\"'")  # inflam a altura da caixa sem indicar fonte maior


def _line_size(words: list[tuple[float, float, float, float, str]]) -> float:
    """Tamanho robusto da linha: 75º percentil das alturas, sem palavras com parênteses etc."""
    plain = [w for w in words if not (_TALL_GLYPHS & set(w[4]))] or words
    heights = sorted(w[3] - w[2] for w in plain)
    return heights[int(0.75 * (len(heights) - 1))]


def body_size(pages: list[OcrPage]) -> float:
    sizes = [ln.size for p in pages for ln in p.lines for _ in ln.words]
    return statistics.median(sizes) if sizes else 10.0


def _cells(line: OcrLine) -> list[tuple[float, float, str]]:
    """Divide a linha em células nos vãos largos entre palavras."""
    gap = max(2.0 * line.size, 16.0)
    cells: list[list] = []
    prev_x1 = None
    for x0, x1, text in line.words:
        if prev_x1 is None or x0 - prev_x1 > gap:
            cells.append([x0, x1, [text]])
        else:
            cells[-1][1] = x1
            cells[-1][2].append(text)
        prev_x1 = x1
    return [(c[0], c[1], " ".join(c[2])) for c in cells]


def _is_row(cells: list[tuple[float, float, str]]) -> bool:
    return len(cells) >= 2 and all(len(c[2].split()) <= _MAX_CELL_WORDS for c in cells)


def _aligned(a, b, tol: float) -> bool:
    return len(a) == len(b) and all(
        abs(x[0] - y[0]) <= tol or abs(x[1] - y[1]) <= tol for x, y in zip(a, b, strict=True)
    )


def _row_clusters(lines: list[OcrLine]) -> list[list[int]]:
    """Agrupa linhas na mesma altura (o Tesseract separa as colunas de uma tabela em blocos)."""
    order = sorted(range(len(lines)), key=lambda i: lines[i].top)
    clusters: list[list[int]] = []
    for i in order:
        mid = (lines[i].top + lines[i].bottom) / 2
        if clusters:
            last = clusters[-1]
            ref = (lines[last[0]].top + lines[last[0]].bottom) / 2
            if abs(mid - ref) <= 0.6 * max(lines[i].size, lines[last[0]].size):
                last.append(i)
                continue
        clusters.append([i])
    return clusters


def _cluster_cells(lines: list[OcrLine], members: list[int]):
    cells = [c for i in members for c in _cells(lines[i])]
    return sorted(cells, key=lambda c: c[0])


def split_tables(lines: list[OcrLine]) -> list[tuple[str, object]]:
    """Separa trechos de tabela (3+ linhas alinhadas em colunas) do texto corrido.

    Retorna [("lines", [OcrLine...]) | ("table", [[célula...]...])]. A tabela entra na
    posição da sua primeira linha na ordem de leitura do Tesseract.
    """
    clusters = _row_clusters(lines)
    cells = [_cluster_cells(lines, c) for c in clusters]
    tables: dict[int, list[list[str]]] = {}  # índice da 1ª linha -> linhas da tabela
    consumed: set[int] = set()
    k = 0
    while k < len(clusters):
        j = k
        if _is_row(cells[k]):
            size = max(lines[i].size for i in clusters[k])
            tol = max(8.0, 1.2 * size)
            j = k + 1
            while j < len(clusters) and _is_row(cells[j]) and _aligned(cells[k], cells[j], tol):
                j += 1
        if j - k >= _MIN_TABLE_ROWS:
            members = [i for c in clusters[k:j] for i in c]
            tables[min(members)] = [[c[2] for c in cells[r]] for r in range(k, j)]
            consumed.update(members)
            k = j
        else:
            k += 1

    out: list[tuple[str, object]] = []
    buf: list[OcrLine] = []
    for i, ln in enumerate(lines):
        if i in tables:
            if buf:
                out.append(("lines", buf))
                buf = []
            out.append(("table", tables[i]))
        elif i not in consumed:
            buf.append(ln)
    if buf:
        out.append(("lines", buf))
    return out
