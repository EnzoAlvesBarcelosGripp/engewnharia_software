"""Geração do relatório Markdown, arquivos .feature (Gherkin) e matriz de rastreabilidade."""
from __future__ import annotations

from pathlib import Path

from .ai import AIAnalysis
from .lint import LintResult


def to_gherkin(story_id: str, lint: LintResult, ai: AIAnalysis) -> str:
    title = ai.historia_reescrita or lint.story
    lines = [f"# language: pt", f"@{story_id}", f"Funcionalidade: {title}", ""]
    for i, c in enumerate(ai.cenarios, 1):
        lines.append(f"  @{story_id}-C{i:02d} @{c['tipo']}")
        lines.append(f"  Cenário: {c['titulo']}")
        for key, kw in (("dado", "Dado"), ("quando", "Quando"), ("entao", "Então")):
            for j, step in enumerate(c[key]):
                lines.append(f"    {kw if j == 0 else 'E'} {step}")
        lines.append("")
    return "\n".join(lines)


def build_report(items: list[tuple[str, LintResult, AIAnalysis | None]], ai_enabled: bool) -> str:
    out = ["# Relatório ReqLens", ""]
    if not ai_enabled:
        out += ["> ⚠️ Modo offline: apenas o linter determinístico foi executado. **A IA não participou desta análise.**", ""]
    out += ["## Resumo", "", "| ID | Nota (linter) | INVEST violado | Ambiguidades (IA) | Cenários (IA) | Alertas |",
            "|---|---|---|---|---|---|"]
    for sid, lint, ai in items:
        amb = len(ai.ambiguidades) if ai else "-"
        cen = len(ai.cenarios) if ai else "-"
        warn = (len(ai.warnings) + (1 if ai.error else 0)) if ai else "-"
        out.append(f"| {sid} | {lint.score} | {', '.join(lint.invest_violations) or '—'} | {amb} | {cen} | {warn} |")
    out.append("")

    for sid, lint, ai in items:
        out += [f"## {sid}", "", f"> {lint.story}", "", f"**Nota do linter:** {lint.score}/100", ""]
        if lint.findings:
            out += ["**Achados determinísticos:**", ""]
            for f in lint.findings:
                out.append(f"- `{f.code}` (INVEST-{f.invest}, {f.severity}): {f.message}")
            out.append("")
        if ai is None:
            continue
        if ai.error:
            out += [f"**Falha na IA:** `{ai.error}`", ""]
            continue
        if ai.ambiguidades:
            out += ["**Ambiguidades apontadas pela IA (com pergunta ao PO):**", ""]
            for a in ai.ambiguidades:
                out.append(f"- “{a['trecho']}” — {a['motivo']}  \n  ❓ {a['pergunta']}")
            out.append("")
        if ai.historia_reescrita:
            out += [f"**Proposta de reescrita (a validar):** {ai.historia_reescrita}", ""]
        if ai.riscos_assumidos:
            out += ["**Premissas assumidas pela IA:**", ""] + [f"- {r}" for r in ai.riscos_assumidos] + [""]
        if ai.warnings:
            out += ["**Alertas dos guardrails:**", ""] + [f"- ⚠️ {w}" for w in ai.warnings] + [""]
        if ai.agreement is not None:
            out += [f"**Concordância IA × linter (termos vagos):** {ai.agreement:.0%}", ""]
        out += ["**Revisão humana:** [ ] aprovada  [ ] ajustar  [ ] rejeitada — revisor: ________", ""]

    out += ["## Matriz de rastreabilidade", "", "| História | Cenário | Tipo | Título |", "|---|---|---|---|"]
    for sid, _, ai in items:
        for i, c in enumerate(ai.cenarios if ai else [], 1):
            out.append(f"| {sid} | {sid}-C{i:02d} | {c['tipo']} | {c['titulo']} |")
    out.append("")
    return "\n".join(out)


def write_outputs(outdir: Path, items, ai_enabled: bool) -> None:
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / "relatorio.md").write_text(build_report(items, ai_enabled), encoding="utf-8")
    if ai_enabled:
        fdir = outdir / "features"
        fdir.mkdir(exist_ok=True)
        for sid, lint, ai in items:
            if ai and ai.cenarios:
                (fdir / f"{sid}.feature").write_text(to_gherkin(sid, lint, ai), encoding="utf-8")
