from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .converter import convert_file, convert_structured


def _parse_pages(spec: str) -> list[int]:
    pages: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            pages += range(int(a), int(b) + 1)
        else:
            pages.append(int(part))
    return pages


def _suffix(args) -> str:
    return ".json" if args.format == "json" else ".md"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _free_name(dest: Path) -> Path:
    n = 1
    while True:
        cand = dest.with_name(f"{dest.stem}_{n}{dest.suffix}")
        if not cand.exists():
            return cand
        n += 1


def _options(args) -> dict:
    return {
        "pages": args.pages,
        "ocr": args.ocr,
        "lang": args.lang,
        "images": args.images,
        "format": args.format,
    }


def _load_manifest(path: Path | None) -> dict:
    if path is None or not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ValueError(f"manifesto ilegível ({path}): {e}") from e


def _save_manifest(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _write_atomic(dest: Path, text: str) -> None:
    """Escreve num temporário e renomeia: uma falha no meio nunca deixa um .md pela metade."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, dest)


def _log_failure(path: Path | None, src: Path, error: Exception) -> None:
    print(f"FALHA {src}: {error}", file=sys.stderr)
    if path is None:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {
        "file": str(src),
        "error": f"{type(error).__name__}: {error}",
        "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _convert_one(src: Path, dest: Path | None, args, manifest: dict, reports: list) -> str:
    """Converte um PDF. Retorna "done" ou "skipped"."""
    digest = key = None
    if dest is not None:
        if dest.resolve() == src.resolve():
            raise ValueError("o destino não pode ser o próprio PDF")
        key = str(src.resolve())
        digest = _sha256(src) if args.manifest else None
        done = manifest.get(key)
        if (
            done
            and done.get("sha256") == digest
            and done.get("options") == _options(args)
            and done.get("version") == __version__
            and Path(done.get("output", "")).exists()
        ):
            print(f"pulado (já convertido): {src}", file=sys.stderr)
            return "skipped"
        if dest.exists():
            if args.on_exists == "skip":
                print(f"pulado ({dest.name} já existe): {src}", file=sys.stderr)
                return "skipped"
            if args.on_exists == "rename":
                dest = _free_name(dest)
    assets = None
    if args.images and dest is not None:
        assets = dest.with_suffix("").parent / f"{dest.stem}_assets"
    pages_report: list = []
    options = {
        "pages": _parse_pages(args.pages) if args.pages else None,
        "ocr": args.ocr,
        "lang": args.lang,
        "assets_dir": assets,
    }
    if args.format == "json":
        doc = convert_structured(src, **options)
        pages_report = [{k: v for k, v in pg.items() if k != "blocks"} for pg in doc["pages"]]
        md = json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    else:
        md = convert_file(src, report=pages_report, **options)
    if args.report:
        reports.append(
            {"file": str(src), "output": str(dest) if dest else None, "pages": pages_report}
        )
    if dest is None:
        sys.stdout.write(md)
        return "done"
    _write_atomic(dest, md)
    print(f"{src} -> {dest}", file=sys.stderr)
    if args.manifest:
        manifest[key] = {
            "sha256": digest,
            "output": str(dest),
            "options": _options(args),
            "version": __version__,
            "converted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        _save_manifest(args.manifest, manifest)
    return "done"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="pdf2md", description="Converte PDF em Markdown.")
    p.add_argument("input", type=Path, help="arquivo .pdf ou pasta com PDFs")
    p.add_argument("-o", "--output", type=Path, help="arquivo .md (ou pasta, no modo lote)")
    p.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="no modo lote, inclui as subpastas (com -o, a estrutura é repetida no destino)",
    )
    p.add_argument("--stdout", action="store_true", help="escreve o Markdown na saída padrão")
    p.add_argument("--pages", help="páginas, ex.: 1-3,7 (começa em 1)")
    p.add_argument("--ocr", choices=["auto", "on", "off"], default="auto")
    p.add_argument(
        "--lang",
        default="auto",
        help="idioma do Tesseract: auto (padrão, escolhe entre por e eng), por, eng, por+eng...",
    )
    p.add_argument("--no-images", dest="images", action="store_false", help="não extrai imagens")
    p.add_argument(
        "--format",
        choices=["md", "json"],
        default="md",
        help="md (padrão) ou json: blocos com tipo, texto, página e posição (bbox em pontos)",
    )
    p.add_argument(
        "--on-exists",
        choices=["skip", "overwrite", "rename"],
        default="skip",
        help="se o .md já existe: pular (padrão), sobrescrever ou gravar com sufixo _1, _2...",
    )
    p.add_argument(
        "--manifest",
        type=Path,
        help="JSON com o SHA-256 de cada PDF convertido; PDFs iguais não são convertidos de novo",
    )
    p.add_argument(
        "--failures", type=Path, help="arquivo .jsonl que recebe uma linha por PDF que falhou"
    )
    p.add_argument(
        "--report",
        type=Path,
        help="JSON com a confiança do OCR e campos suspeitos (CNPJ, CPF, datas, valores) por página",
    )
    p.add_argument("--version", action="version", version=f"pdf2md {__version__}")
    args = p.parse_args(argv)

    # consoles do Windows (cp1252) não codificam todo o Unicode: saída sempre em UTF-8
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    try:
        manifest = _load_manifest(args.manifest)
    except ValueError as e:
        print(f"Erro: {e}", file=sys.stderr)
        return 2
    reports: list = []
    try:
        return _run(args, manifest, reports)
    finally:
        _finish_report(args, reports)


def _finish_report(args, reports: list) -> None:
    if not args.report or not reports:
        return
    review = [(r["file"], p["page"]) for r in reports for p in r["pages"] if p["needs_review"]]
    doc = {"version": __version__, "files": reports}
    _save_manifest(args.report, doc)
    print(f"relatório: {args.report} ({len(review)} página(s) para revisar)", file=sys.stderr)


def _run(args, manifest: dict, reports: list) -> int:
    if args.input.is_dir():
        out_dir = args.output or args.input
        find = args.input.rglob if args.recursive else args.input.glob
        # compara a extensão sem diferenciar maiúsculas: .PDF não pode ficar de fora em silêncio
        pdfs = sorted(f for f in find("*") if f.suffix.lower() == ".pdf" and f.is_file())
        if not pdfs:
            print("Nenhum PDF encontrado.", file=sys.stderr)
            return 1
        counts = {"done": 0, "skipped": 0, "failed": 0}
        for pdf in pdfs:  # uma falha não interrompe o lote
            try:
                # repete a subpasta no destino: nomes iguais em pastas diferentes não colidem
                folder = out_dir / pdf.parent.relative_to(args.input)
                dest = folder / f"{pdf.stem}{_suffix(args)}"
                counts[_convert_one(pdf, dest, args, manifest, reports)] += 1
            except Exception as e:  # noqa: BLE001 - qualquer erro vai para a fila de falhas
                _log_failure(args.failures, pdf, e)
                counts["failed"] += 1
        print(
            f"{counts['done']} convertido(s), {counts['skipped']} pulado(s), "
            f"{counts['failed']} falha(s)",
            file=sys.stderr,
        )
        return 3 if counts["failed"] else 0
    if not args.input.exists():
        print(f"Arquivo não encontrado: {args.input}", file=sys.stderr)
        return 1
    dest = None if args.stdout else (args.output or args.input.with_suffix(_suffix(args)))
    try:
        _convert_one(args.input, dest, args, manifest, reports)
    except Exception as e:  # noqa: BLE001
        _log_failure(args.failures, args.input, e)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
