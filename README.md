# pdf2md

Conversor de **PDF para Markdown** em Python, via linha de comando ou API. Funciona com PDFs que têm texto e, com OCR opcional, com PDFs escaneados.

## O que converte

- Títulos (níveis 1–4, pelo tamanho e peso da fonte), parágrafos, **negrito** e *itálico*
- Listas com marcadores, numeradas, com alíneas (`a)`) e em algarismos romanos (`I`, `II`, `III`...), estas saindo como `- I. texto`
- Tabelas, como tabelas Markdown
- Duas colunas, na ordem certa de leitura
- Imagens, extraídas para uma pasta `<nome>_assets/`
- Limpeza: remove cabeçalho, rodapé e número de página repetidos, e desfaz hifenização de fim de linha
- Páginas sem texto (escaneadas), mesmo com cabeçalho ou rodapé de texto: OCR com Tesseract, com idioma escolhido sozinho (português ou inglês), com títulos, listas, tabelas simples e remoção de cabeçalho/rodapé (veja [Limites do OCR](#limites-do-ocr))

## Pré-requisitos

- **Python 3.10 ou superior** (`python --version`).
- **Tesseract OCR**: só é necessário para PDFs escaneados (páginas sem texto selecionável). Para PDFs com texto, pule esta seção. Sem o Tesseract, o conversor ignora as páginas escaneadas; com `--ocr on` ele para com uma mensagem de erro.

O Tesseract precisa estar no `PATH` e ter os dados de idioma **português** (`por`). O inglês (`eng`) é opcional: por padrão (`--lang auto`) o `pdf2md` lê uma página de amostra em cada idioma instalado e fica com o de maior confiança, preferindo o português.

### macOS

**Mac com Apple Silicon (M1 ou mais novo): Homebrew**

```bash
brew install tesseract tesseract-lang
```

Sem o Homebrew, instale-o antes em <https://brew.sh>.

**Mac com processador Intel: MacPorts**

O instalador atual do Homebrew recusa Macs Intel ("Homebrew on macOS is only supported on Apple Silicon"). Use o MacPorts:

1. Instale as ferramentas de linha de comando da Apple: `xcode-select --install` (se `xcode-select -p` já mostrar um caminho, pule).
2. Baixe o instalador `.pkg` da sua versão do macOS em <https://www.macports.org/install.php> e execute.
3. Abra um terminal **novo** e confira com `port version`.
4. Instale o Tesseract e os idiomas (pede a senha de administrador e pode demorar, porque compila dependências):
   ```bash
   sudo port install tesseract tesseract-por tesseract-eng
   ```
5. O MacPorts instala em `/opt/local/bin`. Se `which tesseract` não mostrar nada, adicione ao `PATH` no `~/.zprofile`: `export PATH="/opt/local/bin:$PATH"`.

Para saber qual você tem: `uname -m` mostra `arm64` (Apple Silicon) ou `x86_64` (Intel).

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

Instale direto do GitHub ou clone o repositório e rode `pip install -e .`.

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
pdf2md pasta/ -o saida/ --recursive     # lote com subpastas (ou -r)
pdf2md scan.pdf --ocr on --lang eng     # força OCR e o idioma (padrão: auto)
pdf2md doc.pdf --no-images              # sem extrair imagens
```

`--ocr auto` (padrão) usa OCR só nas páginas sem camada de texto.

No lote, só os PDFs da própria pasta são convertidos. Com `--recursive`, as subpastas entram também: sem `-o`, cada `.md` fica ao lado do seu PDF; com `-o`, a estrutura de subpastas é repetida no destino.

### Lotes e documentos importantes

Os PDFs originais nunca são alterados, e o `.md` é gravado num arquivo temporário e só então renomeado, então uma falha não deixa um arquivo pela metade.

```bash
pdf2md pasta/ -o saida/ --manifest saida/processados.json --failures saida/falhas.jsonl
```

- `--on-exists skip|overwrite|rename`: o que fazer quando o `.md` já existe. O padrão é `skip`, que **não sobrescreve**. `rename` grava `nome_1.md`, `nome_2.md`... e `overwrite` substitui.
- `--manifest ARQ.json`: registra o SHA-256 de cada PDF convertido, as opções e a versão do pdf2md. Um PDF idêntico, com as mesmas opções e a mesma versão, não é convertido de novo. Se o PDF mudar, ele é convertido outra vez, respeitando `--on-exists`.
- `--failures ARQ.jsonl`: no modo lote, um PDF que falha não interrompe os demais. Cada falha vira uma linha com arquivo, motivo e data, e o comando termina com código 3.

Códigos de saída: `0` ok, `1` nada a converter, `2` erro de uso ou de arquivo único, `3` houve falhas no lote.

### Relatório de revisão

```bash
pdf2md pasta/ -o saida/ --report saida/revisao.json
```

Grava um JSON com, por página: o método (`text` ou `ocr`), `needs_review` e, no OCR, a confiança média do Tesseract (`mean_confidence`), as palavras descartadas e as de leitura duvidosa (`low_confidence_words`). Em qualquer página, também confere campos que o OCR costuma errar e lista os que não passam em `issues`:

- **CNPJ e CPF:** dígitos verificadores.
- **Datas** `dd/mm/aaaa` ou `dd.mm.aaaa`: dia e mês existentes.
- **Valores em reais:** separadores de milhar e de centavos (`R$ 25.754.40` é apontado).

O relatório não corrige nada, só indica onde olhar. Uma página fica com `needs_review` se tiver campo suspeito, confiança média abaixo de 85, muitas palavras descartadas ou se ficar só com imagem, sem texto extraído (`issues` traz o tipo `imagem`). Um CNPJ inválido pode ser erro de leitura ou erro do próprio documento. A confiança do Tesseract não é garantia de acerto: nomes, datas e valores continuam pedindo conferência humana.

### Saída em JSON, com página e posição

```bash
pdf2md contrato.pdf --format json       # grava contrato.json
pdf2md pasta/ -o saida/ --format json   # lote
```

Cada página traz `page`, `width`, `height` e a lista `blocks`, na ordem de leitura. Cada bloco tem `type` (`heading`, `paragraph`, `list_item`, `table` ou `image`), o `text` sem marcação, o `markdown` equivalente e o `bbox`. Títulos têm `level`, itens de lista têm `marker`, tabelas têm `rows` (lista de linhas de células) e imagens têm `path`.

```json
{"type": "list_item", "marker": "- I.", "text": "Não cumprimento de cláusulas...",
 "markdown": "- I. Não cumprimento de cláusulas...", "bbox": [173.1, 72.1, 465.3, 82.9]}
```

O `bbox` é `[x0, topo, x1, base]` em pontos (1/72 de polegada), com a origem no canto superior esquerdo da página, o mesmo sistema de `width` e `height`. Serve para citar de onde veio um trecho ou para marcá-lo no PDF. O JSON inclui por página os mesmos campos do relatório de revisão (método, confiança do OCR, `issues` e `needs_review`). O `--manifest` e o `--on-exists` valem também para o JSON.

Na API Python: `convert_structured("contrato.pdf")` devolve o mesmo dicionário.

### API Python

```python
from pdf2md import convert_file

md = convert_file("relatorio.pdf", pages=[1, 2], ocr="auto", assets_dir="assets")

report = []  # opcional: recebe um dict por página, como no --report
md = convert_file("relatorio.pdf", report=report)
```

## Guia para Windows: converter uma pasta automaticamente

Instala o `pdf2md` e agenda a conversão dos PDFs de uma pasta, gravando cada `.md` ao lado do PDF, sem alterar o original. Os exemplos usam `C:\Pdf2MdService` (programa e registros) e `C:\Documentos` (PDFs); troque se quiser.

### 1. Instalar os programas

No PowerShell:

```powershell
winget install Python.Python.3.12
winget install Git.Git
```

O Git é necessário para instalar direto do GitHub. Para PDFs escaneados, instale também o Tesseract com o idioma português, seguindo [os passos para Windows](#windows) acima.

Feche e abra o PowerShell e confira:

```powershell
py --version
git --version
tesseract --list-langs   # só se instalou o Tesseract; deve incluir "por"
```

### 2. Instalar o pdf2md

```powershell
py -m venv C:\Pdf2MdService\venv
C:\Pdf2MdService\venv\Scripts\python.exe -m pip install "pdf2md[ocr] @ git+https://github.com/gddsgn/pdf2md.git"
C:\Pdf2MdService\venv\Scripts\pdf2md.exe --version
```

### 3. Testar à mão

Coloque um PDF de teste em `C:\Documentos` e rode:

```powershell
C:\Pdf2MdService\venv\Scripts\pdf2md.exe C:\Documentos --manifest C:\Pdf2MdService\processados.json --failures C:\Pdf2MdService\falhas.jsonl
```

Confira o `.md` criado ao lado do PDF. Se houver PDFs escaneados, teste um deles: sem o Tesseract, as páginas escaneadas são ignoradas, e o `.md` incompleto não é refeito nas próximas execuções (apague-o para converter de novo).

### 4. Agendar a execução

Este comando cria uma tarefa que roda a cada 5 minutos e não inicia uma nova enquanto a anterior estiver em andamento:

```powershell
$action = New-ScheduledTaskAction -Execute "C:\Pdf2MdService\venv\Scripts\pdf2md.exe" -Argument "C:\Documentos --manifest C:\Pdf2MdService\processados.json --failures C:\Pdf2MdService\falhas.jsonl"
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 2)
Register-ScheduledTask -TaskName "pdf2md" -Action $action -Trigger $trigger -Settings $settings
```

Criada assim, a tarefa só roda com o seu usuário conectado, e uma janela de console pode aparecer a cada execução. Para rodar em segundo plano, abra o **Agendador de Tarefas**, entre nas propriedades da tarefa `pdf2md` e marque **Executar estando o usuário conectado ou não** (o Windows pede a senha da conta).

A conta da tarefa precisa ler os PDFs e gravar na pasta. Unidades de rede mapeadas (como `Z:\`) podem não existir para a tarefa; use o caminho `\\servidor\pasta`.

Para testar, parar ou remover:

```powershell
Start-ScheduledTask -TaskName "pdf2md"
Get-ScheduledTaskInfo -TaskName "pdf2md"        # LastTaskResult: código de saída da última execução
Disable-ScheduledTask -TaskName "pdf2md"
Unregister-ScheduledTask -TaskName "pdf2md"
```

### O que esperar

- **Subpastas:** só são lidas se você acrescentar `--recursive` aos argumentos.
- **PDF com erro:** é tentado de novo a cada execução, e cada tentativa acrescenta uma linha em `falhas.jsonl`. Retire o arquivo da pasta ou corrija-o.
- **Código de saída:** `0` ok, `1` pasta sem PDFs, `3` houve falhas (veja [Lotes e documentos importantes](#lotes-e-documentos-importantes)).
- **Arquivos grandes:** copie para outra pasta do mesmo disco e depois mova para `C:\Documentos`, para a tarefa não pegar um PDF pela metade.
- **PDF substituído:** o `.md` existente é mantido. Para gerar `nome_1.md` quando o PDF mudar, acrescente `--on-exists rename` aos argumentos, mantendo o `--manifest`.

Para atualizar o `pdf2md`, desative a tarefa, rode o comando abaixo e ative-a com `Enable-ScheduledTask -TaskName "pdf2md"`:

```powershell
C:\Pdf2MdService\venv\Scripts\python.exe -m pip install --upgrade "pdf2md[ocr] @ git+https://github.com/gddsgn/pdf2md.git"
```

## Limites do OCR

O OCR reconstrói a estrutura a partir da posição das palavras, então tem limites que o texto normal não tem:

- **Algarismos romanos:** `I`, `II`, `III`... viram lista quando têm pontuação (`I)`, `I.`, `I -`), estão em negrito ou fazem parte de uma sequência. No OCR o numeral às vezes não é lido (`II` some com frequência), e esse item sai como parágrafo, sem inventar o número que faltou.
- **Acentos:** misturar idiomas (`--lang por+eng`) faz o Tesseract trocar `ç`, `ã` e `é` por `c`, `a` e `e`; num contrato real, só 29% das palavras acentuadas saíam certas, contra 99% com `por` sozinho. Por isso o padrão `auto` usa um idioma só. Scans de baixa resolução ainda podem perder acentos. Confira nomes e valores importantes.
- **Títulos e negrito:** a hierarquia (`#`, `##`, `###`) vem dos tamanhos de linha que aparecem no documento. O Tesseract não informa negrito, então ele é estimado pela espessura do traço em relação ao resto do documento: linha curta em negrito vira título de nível 4 (`####`) e sequências de palavras bem mais grossas, como `**CLÁUSULA QUINTA**`, viram negrito. A estimativa é conservadora: marcadores curtos como `§ 2º` e negrito de uma palavra só costumam não ser detectados, e scans de baixa resolução ou muito ruidosos podem falhar.
- **Tabelas:** só tabelas simples, com 3 ou mais linhas alinhadas em colunas, são reconstruídas. O símbolo de moeda lido acima do número (`R$` em linha própria) é colado ao valor e o cabeçalho quebrado em várias linhas é montado por coluna. Células com várias linhas de texto continuam saindo como texto corrido. As linhas de grade são apagadas da imagem antes do OCR.
- **Texto girado:** carimbos de assinatura digital na margem são ignorados.
- **Desempenho:** cerca de 5 s por página a 300 dpi.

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
