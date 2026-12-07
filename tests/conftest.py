from __future__ import annotations

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas


def _page_chrome(c: canvas.Canvas, n: int) -> None:
    c.setFont("Helvetica", 9)
    c.drawString(72, 810, "Relatório Anual 2026")
    c.drawString(280, 30, f"Página {n}")


@pytest.fixture(scope="session")
def sample_pdf(tmp_path_factory):
    path = tmp_path_factory.mktemp("pdf") / "sample.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    for n in range(1, 4):
        _page_chrome(c, n)
        c.setFont("Helvetica-Bold", 24)
        c.drawString(72, 740, f"Título {n}")
        c.setFont("Helvetica-Bold", 16)
        c.drawString(72, 700, "Seção principal")
        c.setFont("Helvetica", 11)
        first = "Este é um parágrafo com texto normal e uma palavra"
        c.drawString(72, 670, first)
        c.setFont("Helvetica-Bold", 11)
        c.drawString(72 + stringWidth(first + " ", "Helvetica", 11), 670, "negrito.")
        c.setFont("Helvetica", 11)
        c.drawString(72, 655, "segunda linha do mesmo parágrafo com hifeniza-")
        c.drawString(72, 640, "ção no fim.")
        c.drawString(72, 600, "• primeiro item")
        c.drawString(72, 585, "• segundo item")
        c.drawString(72, 550, "1. passo um")
        c.drawString(72, 535, "2. passo dois")
        # tabela com grade
        x0, y0, cw, rh = 72, 480, 120, 20
        data = [["Nome", "Valor", "Status"], ["A", "10", "ok"], ["B", "20", "falha"]]
        for r, row in enumerate(data):
            for k, cell in enumerate(row):
                c.rect(x0 + k * cw, y0 - r * rh, cw, rh)
                c.drawString(x0 + k * cw + 5, y0 - r * rh + 6, cell)
        c.showPage()
    c.save()
    return path


@pytest.fixture(scope="session")
def scanned_pdf(tmp_path_factory, sample_pdf):
    """PDF só com imagens (sem camada de texto): rasteriza as 3 páginas da amostra."""
    import pypdfium2 as pdfium

    folder = tmp_path_factory.mktemp("pdf")
    path = folder / "scan.pdf"
    src = pdfium.PdfDocument(str(sample_pdf))
    c = canvas.Canvas(str(path), pagesize=A4)
    for n in range(len(src)):
        img_path = folder / f"p{n}.png"
        src[n].render(scale=3).to_pil().convert("RGB").save(img_path)
        c.drawImage(str(img_path), 0, 0, width=A4[0], height=A4[1])
        c.showPage()
    c.save()
    return path


@pytest.fixture(scope="session")
def rotated_stamp_pdf(tmp_path_factory):
    """Texto normal com um carimbo lateral rotacionado (como assinatura digital)."""
    path = tmp_path_factory.mktemp("pdf") / "stamp.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica", 11)
    for i in range(10):
        c.drawString(72, 700 - i * 15, f"Linha {i} do corpo do contrato com texto suficiente aqui.")
    c.saveState()
    c.translate(560, 300)
    c.rotate(90)
    c.drawString(0, 0, "Documento assinado digitalmente CARIMBO")
    c.restoreState()
    c.showPage()
    c.save()
    return path


@pytest.fixture(scope="session")
def scanned_stamp_pdf(tmp_path_factory, rotated_stamp_pdf):
    """Versão só-imagem do PDF com carimbo lateral rotacionado."""
    import pypdfium2 as pdfium

    folder = tmp_path_factory.mktemp("pdf")
    path = folder / "scan_stamp.pdf"
    png = folder / "stamp.png"
    page = pdfium.PdfDocument(str(rotated_stamp_pdf))[0]
    page.render(scale=3).to_pil().convert("RGB").save(png)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.drawImage(str(png), 0, 0, width=A4[0], height=A4[1])
    c.save()
    return path


@pytest.fixture(scope="session")
def scanned_cost_table_pdf(tmp_path_factory):
    """Tabela de custos escaneada: cabeçalho em 2 linhas e `R$` acima de cada valor."""
    import pypdfium2 as pdfium

    folder = tmp_path_factory.mktemp("pdf")
    src = folder / "cost.pdf"
    c = canvas.Canvas(str(src), pagesize=A4)
    c.setFont("Helvetica-Bold", 16)
    c.drawString(72, 780, "DEMONSTRATIVO DE CUSTOS")
    cols = (72, 250, 360, 460)
    c.setFont("Helvetica", 9)
    for x, top, bottom in zip(
        cols,
        ("Perfil", "Quantidade", "Custo hora", "Custo total"),
        ("", "de Horas", "por perfil", "mensal"),
        strict=True,
    ):
        c.drawString(x, 735, top)
        if bottom:
            c.drawString(x, 723, bottom)
    rows = (
        ("Analista Pleno", "336", "76,65", "25.754,40"),
        ("Analista Senior", "504", "114,87", "57.894,48"),
        ("Designer Pleno", "168", "82,11", "13.794,48"),
        ("Designer Senior", "168", "114,87", "19.298,16"),
    )
    for i, (name, qty, hour, total) in enumerate(rows):
        y = 680 - i * 40
        c.drawString(cols[0], y - 6, name)
        c.drawString(cols[1], y - 6, qty)
        for x, val in ((cols[2], hour), (cols[3], total)):
            c.drawString(x, y + 6, "R$")  # símbolo acima do número, como no contrato
            c.drawString(x, y - 6, val)
    c.showPage()
    c.save()
    path = folder / "cost_scan.pdf"
    png = folder / "cost.png"
    pdfium.PdfDocument(str(src))[0].render(scale=3).to_pil().convert("RGB").save(png)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.drawImage(str(png), 0, 0, width=A4[0], height=A4[1])
    c.showPage()
    c.save()
    return path


@pytest.fixture(scope="session")
def roman_pdf(tmp_path_factory):
    """Itens em romanos: negrito sem pontuação, "IV)" e frase comum que começa com "I"."""
    path = tmp_path_factory.mktemp("pdf") / "roman.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    y = 780
    c.setFont("Helvetica", 11)
    c.drawString(72, y, "A rescisão poderá ocorrer nas seguintes hipóteses:")
    y -= 24
    for numeral, text in (
        ("I", "Não cumprimento de cláusulas contratuais;"),
        ("II", "Cumprimento irregular das especificações;"),
        ("III", "Atraso injustificado no início do serviço;"),
        ("IV", "Paralisação do serviço sem justa causa."),
    ):
        c.setFont("Helvetica-Bold", 11)
        c.drawString(72, y, numeral)
        c.setFont("Helvetica", 11)
        c.drawString(100, y, text)
        y -= 20
    y -= 10
    c.drawString(72, y, "V) Item com parêntese depois da lista anterior;")
    y -= 36
    c.drawString(72, y, "I think this sentence is plain English and not a list item at all.")
    c.showPage()
    c.save()
    return path


@pytest.fixture(scope="session")
def scanned_bold_pdf(tmp_path_factory):
    """Escaneado com um título curto em negrito e um destaque em negrito no início do texto."""
    import pypdfium2 as pdfium

    folder = tmp_path_factory.mktemp("pdf")
    src = folder / "bold.pdf"
    c = canvas.Canvas(str(src), pagesize=A4)
    y = 780
    body = [
        "O pagamento será realizado em parcelas mensais, conforme as condições abaixo,",
        "mediante apresentação da nota fiscal e do relatório de serviços prestados.",
    ]
    for block in range(3):
        c.setFont("Helvetica-Bold", 11)
        c.drawString(72, y, "PAGAMENTO" if block == 0 else f"ROTINAS DE EXECUCAO {block}")
        y -= 22
        c.setFont("Helvetica-Bold", 11)
        c.drawString(72, y, "CLAUSULA QUINTA")
        c.setFont("Helvetica", 11)
        c.drawString(190, y, body[0])
        for line in body[1:] + body * 3:
            y -= 15
            c.drawString(72, y, line)
        y -= 34
    c.showPage()
    c.save()
    path = folder / "bold_scan.pdf"
    png = folder / "bold.png"
    pdfium.PdfDocument(str(src))[0].render(scale=3).to_pil().convert("RGB").save(png)
    c = canvas.Canvas(str(path), pagesize=A4)
    c.drawImage(str(png), 0, 0, width=A4[0], height=A4[1])
    c.showPage()
    c.save()
    return path


@pytest.fixture(scope="session")
def scanned_with_header_pdf(tmp_path_factory, sample_pdf):
    """Páginas escaneadas com cabeçalho e rodapé de texto real, como nos aditivos.

    O cabeçalho repetido passa de 20 caracteres, mas o conteúdo está só na imagem.
    """
    import pypdfium2 as pdfium

    folder = tmp_path_factory.mktemp("pdf")
    path = folder / "scan_header.pdf"
    src = pdfium.PdfDocument(str(sample_pdf))
    c = canvas.Canvas(str(path), pagesize=A4)
    for n in range(len(src)):
        img_path = folder / f"h{n}.png"
        src[n].render(scale=3).to_pil().convert("RGB").save(img_path)
        c.drawImage(str(img_path), 0, 40, width=A4[0], height=A4[1] - 100)
        c.setFont("Helvetica", 9)
        c.drawString(72, 815, "-" * 60)
        c.drawString(72, 803, "ADITIVO Nº 1 AO CONTRATO Nº 2022 CELEBRADO ENTRE AS PARTES")
        c.drawString(280, 20, str(n + 1))
        c.showPage()
    c.save()
    return path
