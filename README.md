# pdf2md

Conversor de **PDF para Markdown** em Python, via linha de comando ou API. Funciona com PDFs que têm texto e, com OCR opcional, com PDFs escaneados.

## O que converte

- Títulos (níveis 1–4, pelo tamanho e peso da fonte), parágrafos, **negrito** e *itálico*
- Listas com marcadores e numeradas
- Tabelas, como tabelas Markdown
- Duas colunas, na ordem certa de leitura
- Imagens, extraídas para uma pasta `<nome>_assets/`
- Limpeza: remove cabeçalho, rodapé e número de página repetidos, e desfaz hifenização de fim de linha
- Páginas sem texto (escaneadas): OCR com Tesseract, por padrão em `por+eng`

## Instalação

O repositório é privado: use `gh auth login` (ou um token) para instalar por `git+https`, ou clone e rode `pip install -e .`.

```bash
pip install git+https://github.com/gddsgn/pdf2md.git          # só PDFs com texto
pip install "pdf2md[ocr] @ git+https://github.com/gddsgn/pdf2md.git"  # + OCR
```

Para o OCR, instale também o Tesseract: `brew install tesseract tesseract-lang` (macOS) ou `apt install tesseract-ocr tesseract-ocr-por` (Linux).

## Uso

```bash
pdf2md relatorio.pdf                    # grava relatorio.md ao lado do PDF
pdf2md relatorio.pdf -o saida/doc.md    # destino escolhido
pdf2md relatorio.pdf --stdout           # imprime na saída padrão
pdf2md relatorio.pdf --pages 1-3,7      # só algumas páginas
pdf2md pasta/ -o saida/                 # lote: todos os PDFs da pasta
pdf2md scan.pdf --ocr on --lang eng     # força OCR, só inglês
pdf2md doc.pdf --no-images              # sem extrair imagens
```

`--ocr auto` (padrão) usa OCR só nas páginas sem camada de texto.

### API Python

```python
from pdf2md import convert_file

md = convert_file("relatorio.pdf", pages=[1, 2], ocr="auto", assets_dir="assets")
```

## Limites conhecidos

Fidelidade visual perfeita, fórmulas matemáticas (LaTeX), formulários e layouts com mais de duas colunas ficam fora do escopo da v0.1. A qualidade do OCR depende da resolução e do idioma do documento.

## Desenvolvimento

```bash
python -m venv .venv && source .venv/bin/activate
pip install -e ".[ocr,dev]"
ruff check . && pytest
```

## Licença

MIT. Os motores usados (pdfplumber, pypdfium2, pytesseract) têm licenças permissivas.
