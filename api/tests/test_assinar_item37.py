"""PLAN-015 C5 (A5, item 37): assinar sem assinatura órfã. Banco real em arquivo temporário e o duplo do Asaas (sem rede)."""
from __future__ import annotations

import pytest

from app.asaas.client import AsaasError
from app import migracoes
from app.db import Banco
from app.servicos import assinaturas as servico
from app.servicos.base import Ator, ErroDeNegocio
from tests.duplo_asaas import DuploAsaas

CPF = "52998224725"  # válido, fictício


@pytest.fixture
def ambiente(tmp_path):
    banco = Banco(str(tmp_path / "a5.db"))
    migracoes.aplicar(banco.con)
    duplo = DuploAsaas()
    return banco, duplo, duplo.cliente()


def assinar(banco, asaas, uid="u1", plano="bronze", forma="pix", **extra):
    return servico.assinar(banco, asaas, Ator.cliente(uid), uid, f"{uid}@exemplo.com", nome="Fulana de Teste", cpf_cnpj=CPF,
                           plano=plano, forma=forma, **extra)


def intencoes(banco, uid="u1"):
    return banco.todos("SELECT * FROM cobranca_intencoes WHERE usuario_id = ? ORDER BY criada_em, id", uid)


def ativas(duplo):
    return [s for s in duplo.assinaturas.values() if not s["deleted"]]


def test_a5_1_nova_assinatura_depois_de_cancelado_atualiza_a_linha_e_guarda_a_anterior(ambiente):
    banco, duplo, asaas = ambiente
    r1 = assinar(banco, asaas)
    primeira = r1["assinatura_id"]
    servico.cancelar(banco, asaas, Ator.cliente("u1"), "u1")  # nunca paga: encerra na hora
    assert banco.um("SELECT status_acesso FROM assinaturas WHERE usuario_id = 'u1'")["status_acesso"] == "cancelado"
    r2 = assinar(banco, asaas, plano="prata")
    assert r2["assinatura_id"] != primeira and r2["plano"] == "prata" and r2["status_acesso"] == "pendente"
    assert [a["subscription_id"] for a in banco.todos("SELECT subscription_id FROM assinaturas_anteriores WHERE usuario_id = 'u1'")] == [primeira]
    assert [i["estado"] for i in intencoes(banco)] == ["concluida", "concluida"]
    assert len(ativas(duplo)) == 1


def test_a5_1_depois_de_reembolsado_atualiza_a_linha(ambiente):
    banco, duplo, asaas = ambiente
    primeira = assinar(banco, asaas)["assinatura_id"]
    banco.executar("UPDATE assinaturas SET status_acesso = 'reembolsado' WHERE usuario_id = 'u1'")
    r2 = assinar(banco, asaas)
    assert r2["assinatura_id"] != primeira
    anteriores = banco.todos("SELECT subscription_id, status_acesso FROM assinaturas_anteriores WHERE usuario_id = 'u1'")
    assert anteriores == [{"subscription_id": primeira, "status_acesso": "reembolsado"}]


def test_a5_1_linha_viva_nunca_e_substituida(ambiente):
    banco, duplo, asaas = ambiente
    viva = assinar(banco, asaas)["assinatura_id"]
    with pytest.raises(ErroDeNegocio) as e:
        assinar(banco, asaas)
    assert e.value.status == 409 and e.value.codigo == "ja_assinante"
    assert banco.um("SELECT subscription_id FROM assinaturas WHERE usuario_id = 'u1'")["subscription_id"] == viva
    assert len(duplo.assinaturas) == 1
    # a gravação em si também recusa substituir uma linha não final (defesa em profundidade)
    from app.servicos import intencoes_cobranca as ic

    iid = ic.criar(banco, "u1", "bronze", "pix")
    with pytest.raises(ErroDeNegocio) as e2:
        servico._gravar_nova(banco, "u1", iid, {"id": "sub_x"}, "bronze", "pix", None)
    assert e2.value.status == 409
    assert banco.um("SELECT subscription_id FROM assinaturas WHERE usuario_id = 'u1'")["subscription_id"] == viva


def test_a5_1_campos_extras_do_corpo_sao_ignorados():
    from app.billing import NovaAssinatura

    m = NovaAssinatura(nome="Fulana", cpf_cnpj=CPF, plano="bronze", forma="pix", valor=0.01, customer="cus_x", externalReference="x")
    assert not hasattr(m, "valor") and not hasattr(m, "customer") and not hasattr(m, "externalReference")


def test_a5_2_erro_certo_no_asaas_marca_sem_efeito_e_libera_a_reserva(ambiente):
    banco, duplo, asaas = ambiente
    duplo.programar("POST", r"/subscriptions", "http", status=400, erro="acao_invalida")
    with pytest.raises(ErroDeNegocio) as e:
        assinar(banco, asaas)
    assert e.value.status == 400
    assert [i["estado"] for i in intencoes(banco)] == ["sem_efeito"]
    assert banco.um("SELECT * FROM operacoes_cobranca WHERE usuario_id = 'u1'") is None
    assinar(banco, asaas)  # segundo pedido passa
    assert [i["estado"] for i in intencoes(banco)] == ["sem_efeito", "concluida"] and len(ativas(duplo)) == 1


def test_a5_3_tempo_esgotado_depois_de_enviar_fica_incerta_e_o_proximo_pedido_adota(ambiente):
    banco, duplo, asaas = ambiente
    duplo.programar("POST", r"/subscriptions", "timeout_depois")
    with pytest.raises(ErroDeNegocio) as e:
        assinar(banco, asaas)
    assert e.value.status == 502
    assert [i["estado"] for i in intencoes(banco)] == ["incerta"]
    assert banco.um("SELECT * FROM assinaturas WHERE usuario_id = 'u1'") is None
    (criada,) = ativas(duplo)
    assert criada["externalReference"] == f"orbita:v1:u1:{intencoes(banco)[0]['id']}"

    r = assinar(banco, asaas)  # reconcilia pela externalReference e adota; não cria outra
    assert r["assinatura_id"] == criada["id"]
    assert len(duplo.assinaturas) == 1
    assert [i["estado"] for i in intencoes(banco)] == ["concluida"]
    assert intencoes(banco)[0]["subscription_id"] == criada["id"]


def test_a5_3_incerta_sem_nada_no_asaas_vira_sem_efeito_e_cria_normalmente(ambiente):
    banco, duplo, asaas = ambiente
    duplo.programar("POST", r"/subscriptions", "timeout_antes")  # nem chegou: o cliente já sabe que não houve efeito
    with pytest.raises(ErroDeNegocio):
        assinar(banco, asaas)
    # simula um tempo esgotado que de fato não criou nada
    banco.executar("UPDATE cobranca_intencoes SET estado = 'incerta' WHERE usuario_id = 'u1'")
    assinar(banco, asaas)
    assert [i["estado"] for i in intencoes(banco)] == ["sem_efeito", "concluida"] and len(duplo.assinaturas) == 1


def test_a5_4_assinatura_ativa_sem_intencao_nossa_nao_cria_outra_e_nao_adota(ambiente):
    banco, duplo, asaas = ambiente
    cli = asaas.criar_cliente(name="Fulana de Teste", email="u1@exemplo.com", cpfCnpj=CPF, externalReference="u1")
    banco.executar("INSERT INTO assinantes (usuario_id, email, nome, cpf_cnpj, customer_id) VALUES ('u1', 'u1@exemplo.com', 'Fulana de Teste', ?, ?)", CPF, cli["id"])
    asaas.criar_assinatura(customer=cli["id"], billingType="PIX", value=19.9, nextDueDate="2030-01-01", cycle="MONTHLY", externalReference="manual")
    with pytest.raises(ErroDeNegocio) as e:
        assinar(banco, asaas)
    assert e.value.status == 409 and e.value.codigo == "conferir_assinatura"
    assert "Já existe uma assinatura em processamento. Confira em Plano e pagamento." in e.value.mensagem
    assert len(duplo.assinaturas) == 1  # nada criado
    assert banco.um("SELECT * FROM assinaturas WHERE usuario_id = 'u1'") is None  # nunca adota sozinha
    assert [i["estado"] for i in intencoes(banco)] == ["incerta"]


def test_a5_5_anterior_ainda_ativa_no_asaas_e_cancelada_antes_da_nova(ambiente):
    banco, duplo, asaas = ambiente
    primeira = assinar(banco, asaas)["assinatura_id"]
    banco.executar("UPDATE assinaturas SET status_acesso = 'cancelado' WHERE usuario_id = 'u1'")  # só local: no Asaas segue ativa
    assert duplo.assinaturas[primeira]["status"] == "ACTIVE"
    r2 = assinar(banco, asaas)
    assert duplo.assinaturas[primeira]["deleted"] is True
    assert r2["assinatura_id"] != primeira and len(ativas(duplo)) == 1
    metodos = [(q.metodo, q.caminho) for q in duplo.requisicoes]
    assert metodos.index(("DELETE", f"/subscriptions/{primeira}")) < len(metodos) - 1 - metodos[::-1].index(("POST", "/subscriptions"))


def test_a5_5_falha_ao_cancelar_a_anterior_da_502_e_nada_novo(ambiente):
    banco, duplo, asaas = ambiente
    primeira = assinar(banco, asaas)["assinatura_id"]
    banco.executar("UPDATE assinaturas SET status_acesso = 'cancelado' WHERE usuario_id = 'u1'")
    duplo.programar("DELETE", r"/subscriptions/[^/]+", "http", status=500)
    with pytest.raises(ErroDeNegocio) as e:
        assinar(banco, asaas)
    assert e.value.status == 502
    assert len(duplo.assinaturas) == 1 and not duplo.assinaturas[primeira]["deleted"]
    assert banco.um("SELECT subscription_id FROM assinaturas WHERE usuario_id = 'u1'")["subscription_id"] == primeira
    assert len(intencoes(banco)) == 1  # só a da primeira assinatura


def test_a5_5_anterior_ja_apagada_no_asaas_nao_atrapalha(ambiente):
    banco, duplo, asaas = ambiente
    primeira = assinar(banco, asaas)["assinatura_id"]
    servico.cancelar(banco, asaas, Ator.cliente("u1"), "u1")
    assinar(banco, asaas)
    assert duplo.assinaturas[primeira]["deleted"] is True and len(ativas(duplo)) == 1


def test_intencao_nao_guarda_dado_pessoal(ambiente):
    banco, _, asaas = ambiente
    assinar(banco, asaas)
    colunas = {c["name"] for c in banco.todos("PRAGMA table_info(cobranca_intencoes)")}
    assert colunas == {"id", "usuario_id", "tipo", "estado", "plano", "forma", "subscription_id", "criada_em", "atualizada_em"}
