"""Linha de comando: python -m reqlens examples/historias.txt --out saida/ [--offline]"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import ai as ai_mod
from .lint import lint_story
from .report import write_outputs


def read_stories(path: Path) -> list[str]:
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")]


def main(argv: list[str] | None = None, client: ai_mod.LLMClient | None = None) -> int:
    p = argparse.ArgumentParser(prog="reqlens", description="Audita histórias de usuário (linter + IA).")
    p.add_argument("arquivo", type=Path, help="arquivo .txt com uma história por linha")
    p.add_argument("--out", type=Path, default=Path("saida"), help="pasta de saída")
    p.add_argument("--offline", action="store_true", help="roda só o linter (sem IA)")
    args = p.parse_args(argv)

    stories = read_stories(args.arquivo)
    if not stories:
        print("Nenhuma história encontrada.", file=sys.stderr)
        return 1

    use_ai = not args.offline
    if use_ai and client is None:
        try:
            client = ai_mod.AnthropicClient()
        except RuntimeError as e:
            print(f"{e}", file=sys.stderr)
            return 2

    items = []
    for i, s in enumerate(stories, 1):
        sid = f"US-{i:02d}"
        lint = lint_story(s)
        analysis = ai_mod.analyze(lint, client) if use_ai else None
        items.append((sid, lint, analysis))
        status = "" if analysis is None else (" | IA: ERRO" if analysis.error else f" | IA: {len(analysis.cenarios)} cenários")
        print(f"{sid}: nota {lint.score}/100 | INVEST violado: {','.join(lint.invest_violations) or '—'}{status}")

    write_outputs(args.out, items, ai_enabled=use_ai)
    print(f"\nRelatório: {args.out / 'relatorio.md'}")
    return 0
