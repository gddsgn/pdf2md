from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .converter import convert_file


def _parse_pages(spec: str) -> list[int]:
    pages: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            pages += range(int(a), int(b) + 1)
        else:
            pages.append(int(part))
    return pages


def _convert_one(src: Path, dest: Path | None, args) -> None:
    assets = None
    if args.images and dest is not None:
        assets = dest.with_suffix("").parent / f"{dest.stem}_assets"
    md = convert_file(
        src,
        pages=_parse_pages(args.pages) if args.pages else None,
        ocr=args.ocr,
        lang=args.lang,
        assets_dir=assets,
    )
    if dest is None:
        sys.stdout.write(md)
    else:
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(md, encoding="utf-8")
        print(f"{src} -> {dest}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pdf2md", description="Converte PDF em Markdown.")
    p.add_argument("input", type=Path, help="arquivo .pdf ou pasta com PDFs")
    p.add_argument("-o", "--output", type=Path, help="arquivo .md (ou pasta, no modo lote)")
    p.add_argument("--stdout", action="store_true", help="escreve o Markdown na saída padrão")
    p.add_argument("--pages", help="páginas, ex.: 1-3,7 (começa em 1)")
    p.add_argument("--ocr", choices=["auto", "on", "off"], default="auto")
    p.add_argument("--lang", default="por+eng", help="idiomas do Tesseract (padrão: por+eng)")
    p.add_argument("--no-images", dest="images", action="store_false", help="não extrai imagens")
    p.add_argument("--version", action="version", version=f"pdf2md {__version__}")
    args = p.parse_args(argv)

    # consoles do Windows (cp1252) não codificam todo o Unicode: saída sempre em UTF-8
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    try:
        if args.input.is_dir():
            out_dir = args.output or args.input
            pdfs = sorted(args.input.glob("*.pdf"))
            if not pdfs:
                print("Nenhum PDF encontrado.", file=sys.stderr)
                return 1
            for pdf in pdfs:
                _convert_one(pdf, out_dir / f"{pdf.stem}.md", args)
        else:
            if not args.input.exists():
                print(f"Arquivo não encontrado: {args.input}", file=sys.stderr)
                return 1
            dest = None if args.stdout else (args.output or args.input.with_suffix(".md"))
            _convert_one(args.input, dest, args)
    except (RuntimeError, ValueError) as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
