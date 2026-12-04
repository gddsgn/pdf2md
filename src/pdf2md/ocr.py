"""OCR de páginas sem camada de texto (opcional: pip install pdf2md[ocr] + Tesseract).

Usa o TSV do Tesseract (posição e altura de cada palavra) para reconstruir linhas,
o que permite reaproveitar a detecção de títulos, listas e tabelas do texto normal.
"""

from __future__ import annotations

import re
import shutil
import statistics
from dataclasses import dataclass, field

DPI = 300
MIN_CONF = 30  # descarta palavras que o Tesseract mal reconheceu
SUSPECT_CONF = 70  # palavras mantidas, mas com leitura duvidosa, entram no relatório
_MAX_CELL_WORDS = 6  # células de tabela são curtas; prosa em colunas não vira tabela
_MIN_TABLE_ROWS = 3
_ROTATED_RATIO = 1.5
_CURRENCY = re.compile(r"^(R\$|US\$|\$|€|£)$")
_HEADER_MAX_LINES = 16


@dataclass
class OcrLine:
    top: float
    bottom: float
    x0: float
    x1: float
    size: float  # altura típica das palavras (percentil 75), em pontos
    words: list[tuple[float, float, str]] = field(default_factory=list)  # x0, x1, texto
    strokes: list[float | None] = field(default_factory=list)  # espessura do traço por palavra
    bold: bool = False  # linha inteira em negrito (preenchido por mark_bold)
    bold_words: list[bool] = field(default_factory=list)  # palavras em negrito

    @property
    def text(self) -> str:
        return " ".join(w[2] for w in self.words)


@dataclass
class OcrPage:
    width: float
    height: float
    lines: list[OcrLine]
    mean_conf: float | None = None  # média das confianças das palavras mantidas (0-100)
    words: int = 0  # palavras mantidas
    discarded: int = 0  # palavras descartadas por confiança abaixo de MIN_CONF
    suspects: list[tuple[str, float]] = field(default_factory=list)  # (palavra, confiança)
    lang: str = ""  # idioma(s) usados no Tesseract


def available() -> bool:
    try:
        import pytesseract  # noqa: F401
    except ImportError:
        return False
    return shutil.which("tesseract") is not None


_LINE_MIN_PX = int(DPI * 0.4)  # traço escuro contínuo de 10 mm ou mais é tratado como linha
_MAX_DARK_FRACTION = 0.35  # páginas quase pretas (fotos, fundo escuro) ficam como estão


_BOLD_LINE_RATIO = 1.2  # traço ≥ 20% mais grosso que o do texto comum: linha em negrito
_BOLD_WORD_RATIO = 1.5  # bem mais rígido no meio da linha: evita falso negrito
_STROKE_MIN_CHARS = 3  # palavras curtas ("de", "I", "§") não dão medida confiável
_STROKE_ERODE = 6


def stroke_depth(box) -> float | None:
    """Espessura média do traço da palavra, relativa à altura (maior = mais negrito).

    Erosões sucessivas da tinta: quanto mais grosso o traço, mais passos ele sobrevive.
    """
    import numpy as np

    ink = int(box.sum())
    height = box.shape[0]
    if ink == 0 or height < 4:
        return None
    cur = box.copy()
    total = 0
    for _ in range(_STROKE_ERODE):
        eroded = cur.copy()
        eroded[1:] &= cur[:-1]
        eroded[:-1] &= cur[1:]
        eroded[:, 1:] &= cur[:, :-1]
        eroded[:, :-1] &= cur[:, 1:]
        eroded[0] = eroded[-1] = False
        eroded[:, 0] = eroded[:, -1] = False
        cur = eroded
        total += int(np.count_nonzero(cur))
        if not cur.any():
            break
    return total / ink / height * 100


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
    import numpy as np

    dark = np.array(image.convert("L")) < 150
    data = pytesseract.image_to_data(image, lang=lang, output_type=pytesseract.Output.DICT)

    groups: dict[tuple, list[tuple[float, float, float, float, str, float | None]]] = {}
    confs: list[float] = []
    suspects: list[tuple[str, float]] = []
    discarded = 0
    for i, raw in enumerate(data["text"]):
        text = (raw or "").strip()
        if not text:
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf < MIN_CONF:
            discarded += 1
            continue
        confs.append(conf)
        if conf < SUSPECT_CONF and any(ch.isalnum() for ch in text):
            suspects.append((text, conf))
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        left, top = data["left"][i] / scale, data["top"][i] / scale
        width, height = data["width"][i] / scale, data["height"][i] / scale
        if len(text) >= 3 and height > _ROTATED_RATIO * width:
            continue  # texto girado (carimbo de assinatura na margem): caixa estreita e alta
        stroke = None
        if sum(ch.isalnum() for ch in text) >= _STROKE_MIN_CHARS:
            x, y = data["left"][i], data["top"][i]
            stroke = stroke_depth(dark[y : y + data["height"][i], x : x + data["width"][i]])
        groups.setdefault(key, []).append((left, left + width, top, top + height, text, stroke))

    lines = []
    for ws in groups.values():  # ordem de leitura do próprio Tesseract (blocos/colunas)
        ws.sort(key=lambda w: w[0])
        height = max(w[3] for w in ws) - min(w[2] for w in ws)
        width = max(w[1] for w in ws) - ws[0][0]
        if height > 3 * _line_size(ws) and height > 3 * width:
            continue  # linha girada inteira (palavras curtas escapam do filtro por palavra)
        lines.append(
            OcrLine(
                top=min(w[2] for w in ws),
                bottom=max(w[3] for w in ws),
                x0=ws[0][0],
                x1=max(w[1] for w in ws),
                size=_line_size(ws),
                words=[(w[0], w[1], w[4]) for w in ws],
                strokes=[w[5] for w in ws],
            )
        )
    return OcrPage(
        image.width / scale,
        image.height / scale,
        _attach_currency(lines),
        mean_conf=round(statistics.fmean(confs), 1) if confs else None,
        words=len(confs),
        discarded=discarded,
        suspects=suspects,
        lang=lang,
    )


def _attach_currency(lines: list[OcrLine]) -> list[OcrLine]:
    """Cola cada símbolo de moeda (lido acima do valor, em linha própria) ao número abaixo.

    Conforme a versão do Tesseract, os símbolos de uma tabela vêm como linhas de uma palavra
    ou como uma única linha "R$ R$"; por isso o encaixe é feito palavra a palavra.
    """
    only_symbols = [ln for ln in lines if ln.words and all(_CURRENCY.match(w[2]) for w in ln.words)]
    ids = {id(ln) for ln in only_symbols}
    for sym in only_symbols:
        left = []
        for sx0, sx1, text in sym.words:
            best = None  # (linha, índice da palavra) mais próximo abaixo, com sobreposição em x
            for ln in lines:
                gap = ln.top - sym.bottom
                if id(ln) in ids or ln.top < sym.top or gap > 1.5 * sym.size:
                    continue
                for k, (x0, x1, t) in enumerate(ln.words):
                    if x0 <= sx1 + sym.size and x1 >= sx0 - sym.size and not t.startswith(text):
                        if best is None or ln.top < best[0].top:
                            best = (ln, k)
                        break
            if best is None:
                left.append((sx0, sx1, text))
                continue
            ln, k = best
            x0, x1, t = ln.words[k]
            ln.words[k] = (x0, x1, f"{text} {t}")
            ln.top = min(ln.top, sym.top)
            ln.bottom = max(ln.bottom, sym.bottom)
        sym.words = left
        sym.strokes = [None] * len(left)
    return [ln for ln in lines if ln.words]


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
            anchor = lines[last[0]]
            ref = (anchor.top + anchor.bottom) / 2
            inside = anchor.top <= mid <= anchor.bottom or lines[i].top <= ref <= lines[i].bottom
            if inside or abs(mid - ref) <= 0.6 * max(lines[i].size, anchor.size):
                last.append(i)
                continue
        clusters.append([i])
    return clusters


def _cluster_cells(lines: list[OcrLine], members: list[int]):
    cells = [c for i in members for c in _cells(lines[i])]
    return sorted(cells, key=lambda c: c[0])


def _header_row(lines: list[OcrLine], rows, taken: set[int], skip: set[int]):
    """Monta um cabeçalho quebrado em várias linhas acima da tabela, palavra a palavra.

    Cada palavra vai para a coluna mais próxima. Só vale se preencher 2+ colunas, para
    não engolir uma legenda ou um título solto.
    """
    ncols = len(rows[0])
    cols = [(min(r[c][0] for r in rows), max(r[c][1] for r in rows)) for c in range(ncols)]
    size = statistics.median(ln.size for i, ln in enumerate(lines) if i in taken)
    first_top = min(lines[i].top for i in taken)
    above = sorted(
        (
            i
            for i in range(len(lines))
            if i not in taken and i not in skip and lines[i].bottom <= first_top + 1
        ),
        key=lambda i: -lines[i].bottom,
    )
    cells: list[list[tuple[float, float, str]]] = [[] for _ in range(ncols)]
    used: list[int] = []
    edge = first_top
    for i in above:
        ln = lines[i]
        if edge - ln.bottom > 4 * size or len(used) >= _HEADER_MAX_LINES:
            break
        if ln.size > 1.25 * size or len(ln.words) > 3 * ncols or ln.bottom - ln.top > 2 * size:
            continue
        placed = []
        for x0, x1, text in ln.words:
            mid = (x0 + x1) / 2
            dist = [max(c0 - mid, mid - c1, 0.0) for c0, c1 in cols]
            c = min(range(ncols), key=dist.__getitem__)
            if dist[c] > 1.5 * size:
                placed = []
                break
            placed.append((c, ln.top, x0, text))
        if not placed:
            continue
        for c, top, x0, text in placed:
            cells[c].append((top, x0, text))
        used.append(i)
        edge = ln.top
    if sum(1 for c in cells if c) < 2:
        return None, []
    row = []
    for col in cells:
        col.sort(key=lambda w: (round(w[0] / (0.6 * size)), w[1]))
        row.append(" ".join(w[2] for w in col))
    return row, used


def split_tables(lines: list[OcrLine]) -> list[tuple[str, object]]:
    """Separa trechos de tabela (3+ linhas alinhadas em colunas) do texto corrido.

    Retorna [("lines", [OcrLine...]) | ("table", ([[célula...]...], (x0, top, x1, bottom)))]. A tabela entra na
    posição da sua primeira linha na ordem de leitura do Tesseract.
    """
    clusters = _row_clusters(lines)
    cells = [_cluster_cells(lines, c) for c in clusters]
    tables: dict[int, tuple] = {}  # índice da 1ª linha -> (linhas da tabela, caixa)
    consumed: set[int] = set()
    k = 0
    while k < len(clusters):
        j = k
        body: list[int] = []
        if _is_row(cells[k]):
            size = max(lines[i].size for i in clusters[k])
            tol = max(8.0, 1.2 * size)
            tx0 = min(c[0] for c in cells[k]) - 3 * size
            tx1 = max(c[1] for c in cells[k]) + 3 * size
            j = k + 1
            body = [k]
            while j < len(clusters):
                if _is_row(cells[j]) and _aligned(cells[k], cells[j], tol):
                    body.append(j)
                elif not all(c[1] < tx0 or c[0] > tx1 for c in cells[j]):
                    break  # ruído na margem (carimbo) não interrompe a tabela
                j += 1
            while j - 1 > body[-1]:
                j -= 1  # não deixa o ruído final dentro do intervalo
        if len(body) >= _MIN_TABLE_ROWS:
            members = [i for r in body for i in clusters[r]]
            rows = [[c[2] for c in cells[r]] for r in body]
            head, used = _header_row(lines, [cells[r] for r in body], set(members), consumed)
            if head:
                rows.insert(0, head)
                members += used
            first = min(members)
            box = (
                min(lines[i].x0 for i in members),
                min(lines[i].top for i in members),
                max(lines[i].x1 for i in members),
                max(lines[i].bottom for i in members),
            )
            tables[first] = (rows, box)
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


def mark_bold(pages: list[OcrPage]) -> None:
    """Marca negrito comparando a espessura do traço de cada palavra com a mediana do documento.

    O Tesseract não informa negrito. Uma linha é negrito se quase todas as palavras medidas
    passam do limite; no meio da linha só valem sequências de 2+ palavras bem mais grossas.
    """
    values = [v for p in pages for ln in p.lines for v in ln.strokes if v is not None]
    if len(values) < 20:  # pouco texto para saber o que é "comum"
        return
    median = statistics.median(values)
    for page in pages:
        for ln in page.lines:
            ratios = [None if v is None else v / median for v in ln.strokes]
            measured = [r for r in ratios if r is not None]
            if not measured:
                continue
            ln.bold = len(measured) >= 1 and (
                sum(r >= _BOLD_LINE_RATIO for r in measured) / len(measured) >= 0.7
            )
            flags = [r is not None and r >= _BOLD_WORD_RATIO for r in ratios]
            ln.bold_words = _runs_of_two(flags, ratios)


def _runs_of_two(flags: list[bool], ratios: list[float | None]) -> list[bool]:
    """Mantém só sequências de 2+ palavras marcadas; palavras curtas sem medida entre duas
    marcadas entram na sequência."""
    out = [False] * len(flags)
    i = 0
    while i < len(flags):
        if not flags[i]:
            i += 1
            continue
        j = i + 1
        while j < len(flags) and (
            flags[j] or (ratios[j] is None and j + 1 < len(flags) and flags[j + 1])
        ):
            j += 1
        if sum(flags[i:j]) >= 2:
            out[i:j] = [True] * (j - i)
        i = j
    return out


AUTO_CANDIDATES = ("por", "eng")  # português primeiro: é o desempate
_AUTO_MARGIN = 2.0  # pontos de confiança média que outro idioma precisa ganhar


def installed_languages() -> set[str]:
    import pytesseract

    try:
        return set(pytesseract.get_languages(config=""))
    except Exception:  # noqa: BLE001 - versões antigas ou instalação incompleta
        return set()


def pick_language(pdf_path: str, page_index: int) -> tuple[str, OcrPage | None]:
    """Escolhe o idioma do OCR comparando a confiança numa página de amostra.

    Misturar modelos ("por+eng") faz o Tesseract trocar letras acentuadas por versões sem
    acento, então a melhor leitura vem de um idioma só. Vence o português, salvo se outro
    idioma tiver confiança média bem maior. Devolve também a página já lida, para não
    repetir o OCR dela.
    """
    have = [lang for lang in AUTO_CANDIDATES if lang in installed_languages()]
    if not have:
        return "por+eng", None
    best = read_page(pdf_path, page_index, have[0])
    for lang in have[1:]:
        page = read_page(pdf_path, page_index, lang)
        # o português lê inglês quase tão bem quanto o inglês; já o contrário perde os acentos.
        # Por isso os demais só vencem com folga.
        if (page.mean_conf or 0.0) > (best.mean_conf or 0.0) + _AUTO_MARGIN:
            best = page
    return best.lang, best
