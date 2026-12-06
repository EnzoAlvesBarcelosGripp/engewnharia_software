"""Linter determinístico de histórias de usuário (sem IA).

Ele cumpre dois papéis no ReqLens:
1. Dá uma linha de base mensurável (nota 0-100 e violações de INVEST).
2. Serve de "segunda opinião" para auditar a resposta da IA (ver ai.py).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# Padrão canônico: "Como <papel>, quero <ação>, para <benefício>"
STORY_RE = re.compile(
    r"^\s*como\s+(?:um|uma|o|a)?\s*(?P<papel>.+?)\s*,?\s+quero\s+(?P<acao>.+?)"
    r"(?:\s*,?\s+(?:para que|para|a fim de|de modo que)\s+(?P<beneficio>.+?))?\s*[.]?\s*$",
    re.IGNORECASE | re.DOTALL,
)

# termo vago (regex) -> dica de como tornar verificável
VAGUE_TERMS = {
    r"r[áa]pid\w*": "defina um limite (ex.: resposta em até 2 s para 95% das requisições)",
    r"f[áa]cil\w*|facilmente": "defina como medir facilidade (ex.: concluir em até 3 cliques)",
    r"intuitiv\w*|amig[áa]vel": "defina um teste de usabilidade (ex.: 9 em 10 usuários concluem sem ajuda)",
    r"eficien\w*": "defina a métrica de eficiência (tempo, memória, custo)",
    r"flex[íi]ve\w*": "liste quais variações precisam ser suportadas",
    r"adequad\w*|apropriad\w*": "descreva o critério de adequação",
    r"melhor\w*": "defina a base de comparação e o ganho esperado",
    r"moderno\w*|robust\w*|escal[áa]ve\w*": "troque por requisito mensurável (carga, disponibilidade)",
    r"seguro\w*|segura\w*": "cite a ameaça ou norma (ex.: OWASP ASVS nível 2, LGPD)",
    r"simples\w*": "defina o que é simples (número de campos/passos)",
    r"etc\.?|e/ou|ou similar\w*|entre outros": "enumere a lista completa",
    r"suficiente\w*|algum\w*|alguns|v[áa]ri[oa]s|muit\w*|pouc\w*": "troque por quantidade concreta",
    r"qualquer|sempre|nunca": "quantificador absoluto: verifique se é realmente verdade",
}

TECH_RE = re.compile(
    r"\b(mysql|postgres\w*|mongodb|oracle|react|angular|vue|java|python|aws|azure|"
    r"docker|kubernetes|api rest|bot[ãa]o\s+(?:azul|verde|vermelho)|em um modal)\b",
    re.IGNORECASE,
)
DEPENDENCY_RE = re.compile(
    r"\b(depois d[aeo]s?|ap[óo]s\s+(?:a|o)s?\s+(?:hist[óo]ria|tela|m[óo]dulo)|"
    r"depende d[aeo]s?|pr[ée]-requisito)\b",
    re.IGNORECASE,
)
MEASURABLE_RE = re.compile(r"\d")
NOT_VERBS = {"celular", "lugar", "mulher", "colher", "mar", "bar", "ar", "ler"}


@dataclass
class Finding:
    code: str  # ex.: FORMATO, VAGO, TECNOLOGIA
    invest: str  # I, N, V, E, S ou T
    severity: str  # alta | media | baixa
    message: str
    excerpt: str = ""


@dataclass
class LintResult:
    story: str
    papel: str | None = None
    acao: str | None = None
    beneficio: str | None = None
    findings: list[Finding] = field(default_factory=list)
    score: int = 100

    @property
    def vague_excerpts(self) -> list[str]:
        return [f.excerpt for f in self.findings if f.code == "VAGO"]

    @property
    def invest_violations(self) -> list[str]:
        return sorted({f.invest for f in self.findings})


def _looks_like_infinitive(word: str) -> bool:
    w = word.lower()
    return len(w) >= 4 and w.endswith(("ar", "er", "ir")) and w not in NOT_VERBS


def count_actions(acao: str) -> int:
    """Conta quantas ações distintas a frase pede (heurística: verbos no infinitivo)."""
    parts = re.split(r",|\s+e\s+|\s+além de\s+|\s+também\s+", acao.strip())
    return sum(1 for p in parts if p.strip() and _looks_like_infinitive(p.strip().split()[0]))


def lint_story(story: str) -> LintResult:
    story = " ".join(story.split())
    res = LintResult(story=story)
    m = STORY_RE.match(story)

    if not m:
        res.findings.append(Finding(
            "FORMATO", "V", "alta",
            "Não segue 'Como <papel>, quero <ação>, para <benefício>'."))
        acao_text = story
    else:
        res.papel, res.acao, res.beneficio = m["papel"], m["acao"], m["beneficio"]
        acao_text = m["acao"]
        if not res.beneficio:
            res.findings.append(Finding(
                "SEM_BENEFICIO", "V", "alta",
                "Sem benefício ('para ...'): o valor para o negócio não está explícito."))

    # Termos vagos sem número que os torne verificáveis (Estimable / Testable)
    has_number = bool(MEASURABLE_RE.search(story))
    seen: set[str] = set()
    for pattern, hint in VAGUE_TERMS.items():
        for hit in re.finditer(rf"\b(?:{pattern})(?!\w)", story, re.IGNORECASE):
            term = hit.group(0)
            if term.lower() in seen:
                continue
            seen.add(term.lower())
            res.findings.append(Finding(
                "VAGO", "T", "media" if has_number else "alta",
                f"Termo vago '{term}': {hint}.", term))

    if TECH_RE.search(story):
        t = TECH_RE.search(story).group(0)
        res.findings.append(Finding(
            "TECNOLOGIA", "N", "media",
            "Prescreve solução em vez de necessidade (reduz negociabilidade).", t))

    if DEPENDENCY_RE.search(story):
        d = DEPENDENCY_RE.search(story).group(0)
        res.findings.append(Finding(
            "DEPENDENCIA", "I", "media",
            "Dependência explícita de outra história: dificulta priorização independente.", d))

    n_actions = count_actions(acao_text)
    if n_actions >= 2:
        res.findings.append(Finding(
            "COMPOSTA", "S", "alta",
            f"Parece pedir {n_actions} ações em uma só história; considere dividir (Small)."))

    penalty = {"FORMATO": 25, "SEM_BENEFICIO": 15, "TECNOLOGIA": 10, "DEPENDENCIA": 10, "COMPOSTA": 15}
    score = 100
    vague_pen = 0
    for f in res.findings:
        if f.code == "VAGO":
            vague_pen += 10
        else:
            score -= penalty.get(f.code, 5)
    res.score = max(0, score - min(vague_pen, 30))
    return res
