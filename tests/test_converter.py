from __future__ import annotations

import json
import unicodedata

import pytest

from pdf2md import convert_file
from pdf2md import ocr as ocr_mod
from pdf2md.cli import main


def test_headings_and_inline(sample_pdf):
    md = convert_file(sample_pdf, ocr="off")
    assert "# Título 1" in md
    assert "## Seção principal" in md or "### Seção principal" in md
    assert "**negrito.**" in md


def test_hyphenation_joined(sample_pdf):
    md = convert_file(sample_pdf, ocr="off")
    assert "hifenização no fim." in md


def test_lists(sample_pdf):
    md = convert_file(sample_pdf, ocr="off")
    assert "- primeiro item\n- segundo item" in md
    assert "1. passo um\n2. passo dois" in md


def test_table(sample_pdf):
    md = convert_file(sample_pdf, ocr="off")
    assert "| Nome | Valor | Status |" in md
    assert "| --- | --- | --- |" in md
    assert "| B | 20 | falha |" in md


def test_header_footer_removed(sample_pdf):
    md = convert_file(sample_pdf, ocr="off")
    assert "Relatório Anual" not in md
    assert "Página 1" not in md


def test_pages_selection(sample_pdf):
    md = convert_file(sample_pdf, pages=[2], ocr="off")
    assert "Título 2" in md and "Título 1" not in md


def test_page_out_of_range(sample_pdf):
    with pytest.raises(ValueError):
        convert_file(sample_pdf, pages=[9], ocr="off")


def test_scanned_without_ocr_is_empty(scanned_pdf):
    assert convert_file(scanned_pdf, ocr="off").strip() == ""


def plain(text: str) -> str:
    """Sem acentos: o OCR varia entre versões do Tesseract (Título/Titulo)."""
    nfd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")


needs_ocr = pytest.mark.skipif(not ocr_mod.available(), reason="Tesseract não instalado")


@needs_ocr
def test_ocr_structure(scanned_pdf):
    md = plain(convert_file(scanned_pdf, ocr="on"))
    assert "# Titulo 1" in md
    assert "## Secao principal" in md
    assert "hifenizacao no fim." in md


@needs_ocr
def test_ocr_lists(scanned_pdf):
    md = convert_file(scanned_pdf, ocr="on")
    assert "- primeiro item\n- segundo item" in md
    assert "1. passo um\n2. passo dois" in md


@needs_ocr
def test_ocr_table(scanned_pdf):
    md = convert_file(scanned_pdf, ocr="on")
    assert "| Nome | Valor | Status |" in md
    assert "| B | 20 | falha |" in md


@needs_ocr
def test_ocr_header_footer_removed(scanned_pdf):
    md = plain(convert_file(scanned_pdf, ocr="on"))
    assert "Relatorio Anual" not in md
    assert "Pagina" not in md


def test_ocr_on_without_tesseract_errors(scanned_pdf, monkeypatch):
    monkeypatch.setattr(ocr_mod, "available", lambda: False)
    with pytest.raises(RuntimeError, match="Tesseract"):
        convert_file(scanned_pdf, ocr="on")


def test_ocr_auto_without_tesseract_warns(scanned_pdf, monkeypatch):
    monkeypatch.setattr(ocr_mod, "available", lambda: False)
    with pytest.warns(UserWarning, match="sem texto"):
        assert convert_file(scanned_pdf, ocr="auto").strip() == ""


def test_cli_stdout(sample_pdf, capsys):
    assert main([str(sample_pdf), "--stdout", "--ocr", "off"]) == 0
    assert "# Título 1" in capsys.readouterr().out


def test_cli_batch(sample_pdf, tmp_path):
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "a.pdf").write_bytes(sample_pdf.read_bytes())
    out = tmp_path / "out"
    assert main([str(folder), "-o", str(out), "--ocr", "off", "--no-images"]) == 0
    assert (out / "a.md").read_text(encoding="utf-8").startswith("# Título 1")


def test_rotated_stamp_ignored(rotated_stamp_pdf):
    md = convert_file(rotated_stamp_pdf, ocr="off")
    assert "CARIMBO" not in md and "assinado" not in md
    assert "Linha 0 do corpo" in md


def test_lettered_items_keep_marker(tmp_path):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    path = tmp_path / "alineas.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    c.setFont("Helvetica", 11)
    c.drawString(72, 700, "A rescisão poderá ocorrer:")
    c.drawString(72, 685, "a) Administrativamente, por ato unilateral;")
    c.drawString(72, 670, "b) Amigavelmente, mediante aviso prévio.")
    c.showPage()
    c.save()
    md = convert_file(path, ocr="off")
    assert "- a) Administrativamente" in md
    assert "- b) Amigavelmente" in md


@needs_ocr
def test_ocr_ignores_rotated_stamp(scanned_stamp_pdf):
    md = convert_file(scanned_stamp_pdf, ocr="on")
    assert "CARIMBO" not in md and "assinado" not in md
    assert "do corpo do contrato com texto suficiente" in md
    assert "#" not in md  # o carimbo não pode virar título


@needs_ocr
def test_ocr_cost_table_currency_and_header(scanned_cost_table_pdf):
    md = convert_file(scanned_cost_table_pdf, ocr="on")
    rows = [ln for ln in md.splitlines() if ln.startswith("|")]
    assert len(rows) == 6, md  # cabeçalho + separador + 4 linhas
    assert "Horas" in rows[0] and "mensal" in rows[0].lower()
    assert "R$ 25.754,40" in rows[2] and "R$ 76,65" in rows[2]
    assert "R$ 19.298,16" in rows[5]


def test_attach_currency_handles_one_line_of_symbols():
    # Tesseract 5.3 (Ubuntu) lê "R$ R$" como uma linha só, acima da linha com os valores
    sym = ocr_mod.OcrLine(100, 107, 300, 480, 7, [(300, 310, "R$"), (460, 470, "R$")])
    row = ocr_mod.OcrLine(
        112,
        120,
        72,
        520,
        7,
        [(72, 150, "Analista"), (250, 270, "336"), (300, 330, "76,65"), (460, 520, "25.754,40")],
    )
    out = ocr_mod._attach_currency([sym, row])
    assert out == [row]
    assert [w[2] for w in row.words] == ["Analista", "336", "R$ 76,65", "R$ 25.754,40"]
    assert row.top == 100


def _folder_with(tmp_path, sample_pdf, *names):
    folder = tmp_path / "in"
    folder.mkdir()
    for n in names:
        (folder / n).write_bytes(sample_pdf.read_bytes())
    return folder


def test_cli_does_not_overwrite_existing_md(sample_pdf, tmp_path):
    folder = _folder_with(tmp_path, sample_pdf, "a.pdf")
    (folder / "a.md").write_text("MEU TEXTO", encoding="utf-8")
    assert main([str(folder), "--ocr", "off", "--no-images"]) == 0
    assert (folder / "a.md").read_text(encoding="utf-8") == "MEU TEXTO"


def test_cli_on_exists_rename_and_overwrite(sample_pdf, tmp_path):
    folder = _folder_with(tmp_path, sample_pdf, "a.pdf")
    (folder / "a.md").write_text("MEU TEXTO", encoding="utf-8")
    args = [str(folder), "--ocr", "off", "--no-images", "--on-exists"]
    assert main([*args, "rename"]) == 0
    assert (folder / "a.md").read_text(encoding="utf-8") == "MEU TEXTO"
    assert (folder / "a_1.md").read_text(encoding="utf-8").startswith("# Título 1")
    assert main([*args, "overwrite"]) == 0
    assert (folder / "a.md").read_text(encoding="utf-8").startswith("# Título 1")


def test_cli_manifest_skips_unchanged_pdf(sample_pdf, tmp_path, capsys):
    folder = _folder_with(tmp_path, sample_pdf, "a.pdf")
    manifest = tmp_path / "m.json"
    args = [str(folder), "--ocr", "off", "--no-images", "--manifest", str(manifest)]
    assert main(args) == 0
    data = json.loads(manifest.read_text(encoding="utf-8"))
    (entry,) = data.values()
    assert len(entry["sha256"]) == 64 and entry["version"]
    (folder / "a.md").unlink()  # sem o .md de saída, o registro não vale
    assert main(args) == 0
    assert (folder / "a.md").exists()
    capsys.readouterr()
    assert main(args) == 0
    assert "já convertido" in capsys.readouterr().err
    (folder / "a.pdf").write_bytes(b"%PDF-1.4 outro conteudo")  # PDF mudou: nova conversão
    assert main([*args, "--on-exists", "overwrite"]) == 3  # falha: PDF inválido, registrada


def test_cli_failures_go_to_queue_and_batch_continues(sample_pdf, tmp_path):
    folder = _folder_with(tmp_path, sample_pdf, "a.pdf", "c.pdf")
    (folder / "b.pdf").write_bytes(b"isto nao e um pdf")
    queue = tmp_path / "falhas.jsonl"
    code = main([str(folder), "--ocr", "off", "--no-images", "--failures", str(queue)])
    assert code == 3
    assert (folder / "a.md").exists() and (folder / "c.md").exists()
    assert not (folder / "b.md").exists()
    (line,) = queue.read_text(encoding="utf-8").splitlines()
    entry = json.loads(line)
    assert entry["file"].endswith("b.pdf") and entry["error"] and entry["at"]


def test_cli_leaves_source_pdf_untouched(sample_pdf, tmp_path):
    folder = _folder_with(tmp_path, sample_pdf, "a.pdf")
    before = (folder / "a.pdf").read_bytes()
    assert main([str(folder), "--ocr", "off", "--no-images"]) == 0
    assert (folder / "a.pdf").read_bytes() == before


def test_validate_cnpj_cpf():
    from pdf2md import validate

    assert validate.valid_cnpj("00.000.000/0001-91")  # Banco do Brasil (documento público)
    assert not validate.valid_cnpj("00.000.000/0001-92")
    assert validate.valid_cpf("529.982.247-25")
    assert not validate.valid_cpf("529.982.247-26")
    assert not validate.valid_cpf("111.111.111-11")


def test_validate_flags_only_bad_fields():
    from pdf2md import validate

    ok = "CNPJ 00.000.000/0001-91, em 31/03/2022, no valor de R$ 28.572.022,08, R$ 76,65 e R$ 4,8 milhões."
    assert validate.check(ok) == []
    bad = "CNPJ 00.000.000/0001-92, em 31/02/2022, valor R$ 25.754.40 e R$ 1.23,45."
    assert [i["kind"] for i in validate.check(bad)] == ["cnpj", "data", "valor", "valor"]


def test_report_for_text_pdf(sample_pdf):
    report: list = []
    convert_file(sample_pdf, ocr="off", report=report)
    assert [r["page"] for r in report] == [1, 2, 3]
    assert all(r["method"] == "text" and r["needs_review"] is False for r in report)


@needs_ocr
def test_report_for_ocr_pdf(scanned_pdf):
    report: list = []
    convert_file(scanned_pdf, ocr="on", report=report)
    assert all(r["method"] == "ocr" for r in report)
    assert all(0 < r["mean_confidence"] <= 100 for r in report)


def test_cli_report_file(sample_pdf, tmp_path):
    folder = _folder_with(tmp_path, sample_pdf, "a.pdf")
    rep = tmp_path / "r.json"
    assert main([str(folder), "--ocr", "off", "--no-images", "--report", str(rep)]) == 0
    doc = json.loads(rep.read_text(encoding="utf-8"))
    (f,) = doc["files"]
    assert f["file"].endswith("a.pdf") and len(f["pages"]) == 3


def test_roman_numeral_items_become_list(roman_pdf):
    md = convert_file(roman_pdf, ocr="off")
    assert "- I. Não cumprimento de cláusulas contratuais;" in md
    assert "- II. Cumprimento irregular das especificações;" in md
    assert "- III. Atraso" in md and "- IV. Paralisação" in md
    assert "- V. Item com parêntese" in md
    # lista contínua: sem linha em branco entre os itens
    assert "contratuais;\n- II." in md


def test_plain_sentence_starting_with_i_is_not_a_list(roman_pdf):
    md = convert_file(roman_pdf, ocr="off")
    assert "\nI think this sentence" in "\n" + md
    assert "- I. think" not in md


def test_roman_value():
    from pdf2md.converter import _roman_value

    assert [_roman_value(n) for n in ("I", "IV", "IX", "XIII", "XL")] == [1, 4, 9, 13, 40]


@needs_ocr
def test_ocr_bold_heading_and_inline_bold(scanned_bold_pdf):
    md = convert_file(scanned_bold_pdf, ocr="on")
    assert "#### PAGAMENTO" in md
    assert "**CLAUSULA QUINTA** O pagamento" in md
    # o texto comum não pode virar negrito
    assert "**O pagamento" not in md and "relatório de serviços prestados.**" not in md


def test_mark_bold_needs_enough_text():
    line = ocr_mod.OcrLine(0, 10, 0, 100, 10, [(0, 50, "Titulo")], [9.0])
    ocr_mod.mark_bold([ocr_mod.OcrPage(600, 800, [line])])
    assert line.bold is False  # poucas palavras medidas: não dá para saber o que é comum


def test_structured_blocks_have_page_and_position(sample_pdf):
    from pdf2md import convert_structured

    doc = convert_structured(sample_pdf, ocr="off")
    assert doc["file"] == sample_pdf.name and doc["pdf2md"]
    assert [p["page"] for p in doc["pages"]] == [1, 2, 3]
    types = {b["type"] for p in doc["pages"] for b in p["blocks"]}
    assert {"heading", "paragraph", "table"} <= types
    for pg in doc["pages"]:
        assert pg["method"] == "text" and pg["width"] > 0
        tops = []
        for b in pg["blocks"]:
            x0, top, x1, bottom = b["bbox"]
            assert 0 <= x0 < x1 <= pg["width"] + 1 and 0 <= top <= bottom <= pg["height"] + 1
            tops.append(top)
        assert tops == sorted(tops)  # ordem de leitura de cima para baixo (página de 1 coluna)
    heading = next(b for p in doc["pages"] for b in p["blocks"] if b["type"] == "heading")
    assert heading["text"] == "Título 1" and heading["level"] == 1
    table = next(b for p in doc["pages"] for b in p["blocks"] if b["type"] == "table")
    assert len(table["rows"]) >= 2 and all(isinstance(c, str) for c in table["rows"][0])


def test_structured_list_item_and_plain_text(roman_pdf):
    from pdf2md import convert_structured

    blocks = convert_structured(roman_pdf, ocr="off")["pages"][0]["blocks"]
    item = next(b for b in blocks if b["type"] == "list_item")
    assert item["marker"] == "- I." and item["text"].startswith("Não cumprimento")
    assert "**" not in item["text"] and item["markdown"].startswith("- I. ")


def test_cli_json_format(sample_pdf, tmp_path):
    folder = _folder_with(tmp_path, sample_pdf, "a.pdf")
    assert main([str(folder), "--format", "json", "--ocr", "off", "--no-images"]) == 0
    doc = json.loads((folder / "a.json").read_text(encoding="utf-8"))
    assert len(doc["pages"]) == 3 and doc["pages"][0]["blocks"]
    assert not (folder / "a.md").exists()


@needs_ocr
def test_structured_ocr_page(scanned_pdf):
    from pdf2md import convert_structured

    doc = convert_structured(scanned_pdf, ocr="on")
    pg = doc["pages"][0]
    assert pg["method"] == "ocr" and pg["mean_confidence"] > 0
    assert all(b["bbox"][2] > b["bbox"][0] for b in pg["blocks"])


@needs_ocr
def test_ocr_auto_language_keeps_accents(scanned_pdf):
    if "por" not in ocr_mod.installed_languages():
        pytest.skip("modelo português do Tesseract não instalado")
    assert ocr_mod.pick_language(str(scanned_pdf), 0)[0] == "por"
    report: list = []
    md = convert_file(scanned_pdf, ocr="on", report=report)
    assert report[0]["language"] == "por"
    assert "Título" in md  # com "por+eng" o Tesseract devolvia "Titulo"


@needs_ocr
def test_ocr_explicit_language_is_respected(scanned_pdf):
    report: list = []
    convert_file(scanned_pdf, ocr="on", lang="eng", report=report)
    assert report[0]["language"] == "eng"


def test_ocr_leading_bar_is_not_a_table_row():
    from pdf2md.converter import _ocr_to_line

    bar = ocr_mod.OcrLine(
        0, 10, 0, 100, 10, [(0, 5, "|"), (10, 60, "Não"), (70, 99, "cumprimento")]
    )
    assert _ocr_to_line(bar).plain.startswith("I Não")
    paren = ocr_mod.OcrLine(0, 10, 0, 100, 10, [(0, 5, "|)"), (10, 60, "descumprimento")])
    assert _ocr_to_line(paren).plain.startswith("\\|)")


def test_cli_batch_recursive(sample_pdf, tmp_path):
    folder, out = tmp_path / "in", tmp_path / "out"
    (folder / "a" / "b").mkdir(parents=True)
    for pdf in (folder / "doc.pdf", folder / "a" / "doc.pdf", folder / "a" / "b" / "doc.pdf"):
        pdf.write_bytes(sample_pdf.read_bytes())
    args = [str(folder), "--ocr", "off", "--no-images"]

    assert main([*args, "-o", str(out)]) == 0  # sem -r, as subpastas ficam de fora
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.md")) == ["doc.md"]

    assert main([*args, "-o", str(out), "--recursive"]) == 0
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*.md")) == [
        "a/b/doc.md",
        "a/doc.md",
        "doc.md",
    ]

    assert main([*args, "-r"]) == 0  # sem -o, cada .md fica ao lado do seu PDF
    assert (folder / "a" / "b" / "doc.md").exists()


def test_cli_batch_includes_uppercase_extension(sample_pdf, tmp_path):
    folder, out = tmp_path / "in", tmp_path / "out"
    (folder / "anexos").mkdir(parents=True)
    (folder / "CONTRATO.PDF").write_bytes(sample_pdf.read_bytes())
    (folder / "anexos" / "aditivo.Pdf").write_bytes(sample_pdf.read_bytes())
    assert main([str(folder), "-r", "-o", str(out), "--ocr", "off", "--no-images"]) == 0
    assert (out / "CONTRATO.md").exists()
    assert (out / "anexos" / "aditivo.md").exists()


@needs_ocr
def test_scanned_page_with_text_header_gets_ocr(scanned_with_header_pdf):
    report: list = []
    md = plain(convert_file(scanned_with_header_pdf, report=report))
    assert "Secao principal" in md
    assert all(r["method"] == "ocr" for r in report)


def test_image_only_page_is_flagged_for_review(scanned_with_header_pdf):
    report: list = []
    convert_file(scanned_with_header_pdf, ocr="off", report=report)
    assert all(r["needs_review"] for r in report)
    assert all(any(i["kind"] == "imagem" for i in r["issues"]) for r in report)
