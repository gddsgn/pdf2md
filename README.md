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

## Pré-requisitos

- **Python 3.10 ou superior** (`python --version`).
- **Tesseract OCR**: só é necessário para PDFs escaneados (páginas sem texto selecionável). Para PDFs com texto, pule esta seção. Sem o Tesseract, o conversor ignora as páginas escaneadas; com `--ocr on` ele para com uma mensagem de erro.

O Tesseract precisa estar no `PATH` e ter os dados de idioma **português** (`por`), usado por padrão junto com o inglês (`eng`).

### macOS

```bash
brew install tesseract tesseract-lang
```

Sem o Homebrew, instale-o antes em <https://brew.sh>.

### Linux

```bash
# Debian / Ubuntu
sudo apt update && sudo apt install -y tesseract-ocr tesseract-ocr-por

# Fedora
sudo dnf install -y tesseract tesseract-langpack-por

# Arch
sudo pacman -S tesseract tesseract-data-por tesseract-data-eng
```

### Windows

1. Baixe o instalador do Tesseract (build do UB Mannheim) em <https://github.com/UB-Mannheim/tesseract/wiki> e execute.
2. Na tela de componentes, abra **Additional language data** e marque **Portuguese**.
3. Anote a pasta de instalação (normalmente `C:\Program Files\Tesseract-OCR`).
4. Adicione essa pasta ao `PATH`: **Iniciar → "Editar as variáveis de ambiente do sistema" → Variáveis de Ambiente → Path → Editar → Novo**.
5. Feche e abra o terminal de novo.

Alternativa pelo terminal: `winget install UB-Mannheim.TesseractOCR` (se o ID não for encontrado, confira com `winget search tesseract`). Depois, ainda é preciso adicionar a pasta ao `PATH` (passos 3 a 5) e conferir se o idioma português foi instalado (verificação abaixo).

### Conferir a instalação (todos os sistemas)

```bash
tesseract --version
tesseract --list-langs   # a lista deve incluir "por" e "eng"
```

Se `por` não aparecer, instale o pacote de idioma do seu sistema (acima). No Windows, rode o instalador de novo e marque **Portuguese**, ou copie `por.traineddata` para a pasta `tessdata` do Tesseract.

## Instalação

O repositório é privado: use `gh auth login` (ou um token) para instalar por `git+https`, ou clone e rode `pip install -e .`.

```bash
pip install git+https://github.com/gddsgn/pdf2md.git                   # só PDFs com texto
pip install "pdf2md[ocr] @ git+https://github.com/gddsgn/pdf2md.git"   # + OCR (requer o Tesseract acima)
```

Desenvolvimento a partir do clone: `pip install -e ".[ocr,dev]"`.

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
