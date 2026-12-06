"""Testes. O cliente de LLM aqui é um DUBLÊ de teste (FakeClient) para verificar os guardrails;
ele não representa a qualidade da IA real."""
import json

from reqlens import ai as ai_mod
from reqlens.cli import main
from reqlens.lint import count_actions, lint_story
from reqlens.report import build_report, to_gherkin

BOA = "Como cliente, quero pagar meu pedido com cartão de crédito, para concluir a compra sem sair do site."
VAGA = "Como cliente, quero uma tela de busca rápida e fácil de usar, para encontrar produtos."


class FakeClient:
    def __init__(self, payload):
        self.payload = payload

    def complete(self, system, user):
        return self.payload if isinstance(self.payload, str) else "```json\n" + json.dumps(self.payload) + "\n```"


def codes(story):
    return {f.code for f in lint_story(story).findings}


def test_historia_boa_nota_alta():
    r = lint_story(BOA)
    assert r.score == 100 and r.papel == "cliente" and r.beneficio


def test_termos_vagos_detectados():
    r = lint_story(VAGA)
    assert {"rápida", "fácil"} <= set(r.vague_excerpts)
    assert r.score < 100 and "T" in r.invest_violations


def test_formato_e_beneficio():
    assert "FORMATO" in codes("Quero que o sistema envie e-mails.")
    assert "SEM_BENEFICIO" in codes("Como cliente, quero ver meu pedido.")


def test_tecnologia_dependencia_composta():
    assert "TECNOLOGIA" in codes("Como admin, quero guardar pedidos em MySQL, para consultar.")
    assert "DEPENDENCIA" in codes("Como cliente, quero rastrear depois da história de pagamento, para saber.")
    assert "COMPOSTA" in codes("Como gerente, quero cadastrar produtos e gerar relatórios, para decidir.")


def test_sem_falso_positivo_em_substantivos():
    assert count_actions("filtrar produtos por cor e tamanho") == 1


def test_guardrail_descarta_trecho_alucinado_e_cenario_incompleto():
    lint = lint_story(VAGA)
    payload = {
        "ambiguidades": [
            {"trecho": "rápida", "motivo": "sem limite", "pergunta": "Qual tempo máximo?"},
            {"trecho": "integração com ERP", "motivo": "inventado", "pergunta": "?"},
        ],
        "cenarios": [
            {"titulo": "ok", "tipo": "positivo", "dado": ["a"], "quando": ["b"], "entao": ["c"]},
            {"titulo": "incompleto", "tipo": "negativo", "dado": ["a"], "quando": [], "entao": ["c"]},
        ],
    }
    a = ai_mod.analyze(lint, FakeClient(payload))
    assert [x["trecho"] for x in a.ambiguidades] == ["rápida"]
    assert len(a.cenarios) == 1
    assert any("alucinação" in w for w in a.warnings)
    assert any("incompleto" in w for w in a.warnings)
    assert any("negativo" in w for w in a.warnings)
    assert a.agreement == 0.5  # linter achou 'rápida' e 'fácil'; IA só 'rápida'


def test_json_invalido_nao_derruba():
    a = ai_mod.analyze(lint_story(BOA), FakeClient("isto não é json"))
    assert a.error


def test_gherkin_e_relatorio():
    lint = lint_story(VAGA)
    a = ai_mod.analyze(lint, FakeClient({"cenarios": [
        {"titulo": "Busca com resultado", "tipo": "positivo", "dado": ["x", "y"], "quando": ["z"], "entao": ["w"]}]}))
    g = to_gherkin("US-02", lint, a)
    assert "Cenário: Busca com resultado" in g and "    E y" in g
    rep = build_report([("US-02", lint, a)], ai_enabled=True)
    assert "US-02-C01" in rep and "Revisão humana" in rep


def test_cli_offline(tmp_path):
    f = tmp_path / "h.txt"
    f.write_text(BOA + "\n" + VAGA + "\n", encoding="utf-8")
    assert main([str(f), "--out", str(tmp_path / "o"), "--offline"]) == 0
    rep = (tmp_path / "o" / "relatorio.md").read_text(encoding="utf-8")
    assert "A IA não participou" in rep


def test_cli_com_cliente_falso(tmp_path):
    f = tmp_path / "h.txt"
    f.write_text(VAGA + "\n", encoding="utf-8")
    payload = {"cenarios": [{"titulo": "t", "tipo": "negativo", "dado": ["a"], "quando": ["b"], "entao": ["c"]}]}
    assert main([str(f), "--out", str(tmp_path / "o")], client=FakeClient(payload)) == 0
    assert (tmp_path / "o" / "features" / "US-01.feature").exists()
