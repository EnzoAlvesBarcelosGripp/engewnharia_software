Nome: Enzo ALves B. Gripp   
Matricula: 903635

# ReqLens

Auditor de histórias de usuário que combina **linter determinístico (INVEST)** + **IA (LLM)** + **guardrails** + **revisão humana**.
Gera: relatório com nota e ambiguidades, cenários **Gherkin** (`.feature`) e **matriz de rastreabilidade** história → cenário.

Trabalho Prático Integrador — Fundamentos de Engenharia de Software.

## Como verificar o funcionamento

Requisitos: Python 3.10+ (sem dependências externas; `pytest` só para os testes).

```bash
# 1) Testes automatizados (a IA é simulada por um dublê, só para testar os guardrails)
pip install pytest && python -m pytest -q

# 2) Modo offline: roda só o linter, sem IA e sem chave
python -m reqlens examples/historias.txt --out saida_offline --offline

# 3) Modo completo, com IA real (precisa de chave da API da Anthropic)
export ANTHROPIC_API_KEY="sua-chave"        # Windows PowerShell: $env:ANTHROPIC_API_KEY="sua-chave"
python -m reqlens examples/historias.txt --out saida
# opcional: export REQLENS_MODEL="outro-modelo"
```

Saídas em `saida/`: `relatorio.md` e `features/US-XX.feature`.

## Arquitetura

| Módulo | Papel |
|---|---|
| `lint.py` | Regras determinísticas: formato "Como/quero/para", termos vagos, tecnologia prescrita, dependências, história composta → nota 0-100 e violações INVEST |
| `ai.py` | Prompt, chamada ao LLM e **guardrails**: valida JSON, descarta trechos citados que não existem na história, descarta cenários incompletos, exige cenário negativo, mede concordância IA × linter |
| `report.py` | Relatório Markdown, Gherkin e matriz de rastreabilidade, com campo de aprovação humana |
| `cli.py` | Linha de comando |

## Escopo da PoC

Implementado: tudo acima. **Apenas planejado** (não implementado): integração com Jira/GitHub Issues, geração de código de teste executável a partir do Gherkin, calibração dos pesos da nota com dados reais, detecção de conflito entre histórias distintas.

## Limitações

O linter usa heurísticas lexicais (pode gerar falsos positivos/negativos). A IA pode gerar regras de negócio plausíveis, porém inventadas; por isso toda saída fica marcada como pendente de revisão humana.
