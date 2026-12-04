# Segurança

## Reportar uma vulnerabilidade

Use **Security → Report a vulnerability** neste repositório (aviso privado, visível só para o mantenedor). Não abra issue pública com detalhes de exploração.

## Ao converter PDFs de terceiros

PDFs são entrada não confiável. O `pdf2md` não executa JavaScript nem comandos do PDF e não faz chamadas de rede, mas os parsers (`pdfminer.six`, `pdfplumber`, `pypdfium2`) podem consumir muita memória ou CPU com arquivos malformados. Para arquivos de origem desconhecida, rode com limite de memória e tempo (container ou `ulimit`) e mantenha as dependências atualizadas.

PDFs **criptografados** dependem do pacote `cryptography`, que o projeto exige em versão sem CVEs conhecidas (>=50.0.2) em todas as plataformas com wheel. No macOS Intel, onde não há wheels recentes, a versão fica a critério do ambiente; os CVEs conhecidos (verificação X.509 e PKCS7) não são usados pelo `pdf2md`. O CI roda `pip-audit` a cada push e o Dependabot propõe atualizações.

## Dados sensíveis

A conversão é 100% local. Nada é enviado a serviços externos, e o OCR usa o Tesseract instalado na sua máquina. Os `.md` e as imagens gerados contêm o conteúdo do PDF: não os versione se o documento for confidencial.
