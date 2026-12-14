"""Mapa usado no teste com o OpenPLC Runtime v4 (mapas/openplc.json).

Não precisa do OpenPLC rodando: confere que o mapa é válido, que os endereços e escalas
batem com o que está documentado em docs/OPENPLC.md e que o sinal do programa ST
(reproduzido aqui em Python, com a mesma aritmética inteira) cai nas faixas documentadas.
"""
from pathlib import Path

import pytest

from mapa import carregar_mapa

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def mapa():
    return carregar_mapa(str(RAIZ / "mapas" / "openplc.json"))


def test_enderecos_funcao_e_unit_id(mapa):
    assert mapa.funcao == "holding" and mapa.codigo_funcao == 0x03
    assert mapa.unit_id == 1
    assert [(v.nome, v.endereco, v.tipo) for v in mapa.variaveis] == [
        ("temperatura", 0, "int16"), ("vibracao", 1, "int16"), ("estado", 2, "uint16")]
    assert [v.nome for v in mapa.continuas] == ["temperatura", "vibracao"]
    assert [v.nome for v in mapa.discretas] == ["estado"]


def test_uma_unica_leitura_cobre_os_tres_registradores(mapa):
    blocos = mapa.blocos()
    assert len(blocos) == 1
    inicio, quantidade, _ = blocos[0]
    assert (inicio, quantidade) == (0, 3)


def test_decodificacao_aplica_escala(mapa):
    valores = mapa.decodificar(0, [612, 208, 1], mapa.variaveis)
    assert valores["temperatura"] == pytest.approx(61.2)
    assert valores["vibracao"] == pytest.approx(2.08)
    assert valores["estado"] == 1


def test_sinal_do_programa_st_fica_na_faixa_documentada(mapa):
    """Replica as linhas do programa ST (aritmética inteira) por 5 períodos completos."""
    cnt, semente = 0, 1
    temperaturas, vibracoes = [], []
    for _ in range(5 * 6000):
        cnt = (cnt + 1) % 6000
        semente = (semente * 75 + 74) % 65537
        ruido = (semente % 21) - 10
        base = 600 + abs(cnt - 3000) // 100
        valores = mapa.decodificar(0, [base + ruido, 200 + ruido, 1], mapa.variaveis)
        temperaturas.append(valores["temperatura"])
        vibracoes.append(valores["vibracao"])
    assert min(temperaturas) == pytest.approx(59.0) and max(temperaturas) == pytest.approx(63.9)
    assert min(vibracoes) == pytest.approx(1.90) and max(vibracoes) == pytest.approx(2.10)
