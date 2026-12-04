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
