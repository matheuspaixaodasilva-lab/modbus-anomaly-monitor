import json

import pytest

from mapa import Mapa, MapaInvalido, Variavel, carregar_mapa
from monitor import criar_detector


def test_mapa_padrao_tem_bloco_unico_e_decodifica():
    m = Mapa.padrao()
    assert m.blocos(incluir_rotulo=False) == [(0, 4, m.variaveis[:4])]
    assert m.blocos(incluir_rotulo=True)[0][:2] == (0, 5)
    d = m.decodificar(0, [50, 65, 100, 1, 3], m.blocos(True)[0][2])
    assert d == {"frequencia": 50, "temperatura": 65, "tempo_ciclo": 100, "status": 1, "rotulo_real": 3}


@pytest.mark.parametrize("ordem", ["alta_primeiro", "baixa_primeiro"])
@pytest.mark.parametrize("tipo,valor", [("float32", 12.5), ("uint32", 70000), ("int32", -123456)])
def test_codificar_decodificar_32_bits(tipo, valor, ordem):
    m = Mapa([Variavel("x", 10, tipo)], ordem_palavras=ordem)
    regs = m.codificar({"x": valor})
    lista = [regs[10], regs[11]]
    assert m.decodificar(10, lista, m.variaveis)["x"] == pytest.approx(valor)


def test_ordem_de_palavras_realmente_difere():
    a = Mapa([Variavel("x", 0, "uint32")]).codificar({"x": 0x00010002})
    b = Mapa([Variavel("x", 0, "uint32")], ordem_palavras="baixa_primeiro").codificar({"x": 0x00010002})
    assert (a[0], a[1]) == (1, 2) and (b[0], b[1]) == (2, 1)


def test_int16_negativo_e_escala():
    m = Mapa([Variavel("t", 0, "int16", escala=0.1, offset=5.0)])
    regs = m.codificar({"t": -10.0})
    assert m.decodificar(0, [regs[0]], m.variaveis)["t"] == pytest.approx(-10.0)


def test_blocos_agrupam_proximos_e_separam_distantes():
    m = Mapa([Variavel("a", 0), Variavel("b", 3), Variavel("c", 200)])
    assert [(i, q) for i, q, _ in m.blocos()] == [(0, 4), (200, 1)]


def test_blocos_respeitam_limite_de_125():
    m = Mapa([Variavel(f"v{i}", i * 9) for i in range(20)])  # 20 variáveis em 0..171
    assert all(q <= 125 for _, q, _ in m.blocos())


@pytest.mark.parametrize("variaveis,kw", [
    ([Variavel("a", 0), Variavel("a", 1)], {}),                            # nome repetido
    ([Variavel("a", 0, "uint32"), Variavel("b", 1)], {}),                  # sobreposição
    ([Variavel("a", 0, "complexo")], {}),                                   # tipo inválido
    ([Variavel("a", 0, categoria="xyz")], {}),                              # categoria inválida
    ([Variavel("a", 0, "float32", categoria="discreta")], {}),              # discreta float
    ([Variavel("a", 0)], {"funcao": "coil"}),                               # função inválida
    ([Variavel("a", 0, categoria="rotulo")], {}),                           # nada a monitorar
    ([Variavel("a", 65535, "uint32")], {}),                                 # estoura 65535
])
def test_validacoes(variaveis, kw):
    with pytest.raises(MapaInvalido):
        Mapa(variaveis, **kw)


def test_carregar_json_e_erros(tmp_path):
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps({"funcao": "input", "variaveis": [{"nome": "t", "endereco": 7}]}))
    assert carregar_mapa(str(ok)).funcao == "input"
    ruim = tmp_path / "ruim.json"
    ruim.write_text(json.dumps({"variaveis": [{"nome": "t", "endereco": 7, "escalaa": 2}]}))
    with pytest.raises(MapaInvalido, match="desconhecidas"):
        carregar_mapa(str(ruim))
    ruim.write_text("{ nao e json")
    with pytest.raises(MapaInvalido, match="JSON"):
        carregar_mapa(str(ruim))


def test_mapas_de_exemplo_do_repositorio_sao_validos():
    for arq in ("mapas/padrao.json", "mapas/exemplo_float32_input.json"):
        m = carregar_mapa(arq)
        criar_detector(m)  # consistência mapa -> detector
