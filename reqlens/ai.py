"""Camada de IA do ReqLens: prompt, chamada ao LLM e *guardrails* sobre a resposta.

A IA nunca é aceita às cegas. Toda resposta passa por validação estrutural,
por verificação de "ancoragem" (o trecho citado existe na história?) e por
comparação com o linter determinístico. Nada é considerado aprovado sem revisão humana.
"""
from __future__ import annotations

import json
import os
import re
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol

from .lint import LintResult

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = os.environ.get("REQLENS_MODEL", "claude-sonnet-5-5")

SYSTEM_PROMPT = """Você é um analista de requisitos sênior revisando histórias de usuário em português.
Responda SOMENTE com um objeto JSON válido (sem texto fora do JSON), com este formato:
{
  "ambiguidades": [{"trecho": "<cópia EXATA de um trecho da história>", "motivo": "...", "pergunta": "pergunta de esclarecimento ao Product Owner"}],
  "historia_reescrita": "Como ..., quero ..., para ...",
  "cenarios": [{"titulo": "...", "tipo": "positivo|negativo|limite", "dado": ["..."], "quando": ["..."], "entao": ["..."]}],
  "riscos_assumidos": ["premissas que você precisou assumir"]
}
Regras: (1) cite em "trecho" apenas texto que realmente aparece na história; (2) gere de 3 a 6 cenários,
incluindo ao menos um negativo e um de limite; (3) não invente regras de negócio: se algo não está na história,
registre como pergunta ou em riscos_assumidos; (4) cenários devem ser verificáveis (valores concretos quando possível)."""


class LLMClient(Protocol):
    def complete(self, system: str, user: str) -> str: ...


class AnthropicClient:
    """Cliente mínimo da API Messages da Anthropic (apenas biblioteca padrão)."""

    def __init__(self, api_key: str | None = None, model: str = DEFAULT_MODEL):
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY", "")
        self.model = model
        if not self.api_key:
            raise RuntimeError("Defina ANTHROPIC_API_KEY ou use --offline.")

    def complete(self, system: str, user: str) -> str:
        body = json.dumps({
            "model": self.model, "max_tokens": 2000, "temperature": 0,
            "system": system, "messages": [{"role": "user", "content": user}],
        }).encode()
        req = urllib.request.Request(API_URL, data=body, method="POST", headers={
            "x-api-key": self.api_key, "anthropic-version": "2023-06-01",
            "content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=90) as r:
            data = json.load(r)
        return "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")


@dataclass
class AIAnalysis:
    ambiguidades: list[dict] = field(default_factory=list)
    historia_reescrita: str = ""
    cenarios: list[dict] = field(default_factory=list)
    riscos_assumidos: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)  # problemas detectados pelos guardrails
    agreement: float | None = None  # % dos termos vagos do linter que a IA também apontou
    error: str | None = None


def build_user_prompt(lint: LintResult) -> str:
    hints = "\n".join(f"- [{f.code}] {f.message}" for f in lint.findings) or "- (nenhum)"
    return (f"História:\n{lint.story}\n\nAlertas do linter determinístico (podem conter falsos positivos):\n{hints}\n\n"
            "Analise a história e devolva o JSON.")


def extract_json(text: str) -> dict:
    """Aceita JSON puro ou dentro de cercas ```json ... ```."""
    text = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence:
        text = fence.group(1)
    else:
        start, end = text.find("{"), text.rfind("}")
        if start != -1 and end > start:
            text = text[start:end + 1]
    return json.loads(text)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip(" .,;:")


def validate(lint: LintResult, raw: dict) -> AIAnalysis:
    """Guardrails: estrutura, ancoragem dos trechos, forma dos cenários e concordância com o linter."""
    out = AIAnalysis()
    story_n = _norm(lint.story)

    for a in raw.get("ambiguidades", []):
        trecho = str(a.get("trecho", ""))
        if trecho and _norm(trecho) in story_n:
            out.ambiguidades.append({"trecho": trecho, "motivo": str(a.get("motivo", "")),
                                     "pergunta": str(a.get("pergunta", ""))})
        else:
            out.warnings.append(f"Ambiguidade descartada: trecho '{trecho}' não existe na história (possível alucinação).")

    for c in raw.get("cenarios", []):
        ok = all(isinstance(c.get(k), list) and c.get(k) for k in ("dado", "quando", "entao")) and c.get("titulo")
        if ok:
            out.cenarios.append({
                "titulo": str(c["titulo"]), "tipo": str(c.get("tipo", "positivo")),
                "dado": [str(x) for x in c["dado"]], "quando": [str(x) for x in c["quando"]],
                "entao": [str(x) for x in c["entao"]]})
        else:
            out.warnings.append(f"Cenário descartado por estar incompleto: {c.get('titulo', '(sem título)')}.")

    tipos = {c["tipo"] for c in out.cenarios}
    if out.cenarios and "negativo" not in tipos:
        out.warnings.append("Nenhum cenário negativo foi gerado: cobertura de testes possivelmente incompleta.")
    if not out.cenarios:
        out.warnings.append("A IA não produziu cenários válidos.")

    out.historia_reescrita = str(raw.get("historia_reescrita", ""))
    out.riscos_assumidos = [str(x) for x in raw.get("riscos_assumidos", [])]

    lint_terms = [t.lower() for t in lint.vague_excerpts]
    if lint_terms:
        flagged = " ".join(_norm(a["trecho"]) for a in out.ambiguidades)
        hit = sum(1 for t in lint_terms if t in flagged)
        out.agreement = hit / len(lint_terms)
        if out.agreement < 0.5:
            out.warnings.append(
                f"Baixa concordância IA x linter ({out.agreement:.0%}): revise manualmente os termos vagos.")
    return out


def analyze(lint: LintResult, client: LLMClient) -> AIAnalysis:
    try:
        raw = extract_json(client.complete(SYSTEM_PROMPT, build_user_prompt(lint)))
        return validate(lint, raw)
    except Exception as exc:  # rede, JSON inválido, etc.: degrade sem derrubar o lote
        return AIAnalysis(error=f"{type(exc).__name__}: {exc}")
