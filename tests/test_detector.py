import numpy as np
import pytest

from detector import DetectorAnomalia


def normais(n=200, seed=0):
    r = np.random.default_rng(seed)
    return [[r.normal(50, 1), r.normal(65, 3), r.normal(100, 4), 1] for _ in range(n)]


def treinado(**kw):
    d = DetectorAnomalia(**kw)
    d.aprender(normais())
    return d


def test_exige_treino():
    with pytest.raises(RuntimeError):
        DetectorAnomalia().verificar([50, 65, 100, 1])


def test_amostra_normal_nao_alarma():
    assert treinado().verificar([50, 65, 100, 1]) == []


@pytest.mark.parametrize("amostra,nome", [
    ([80, 65, 100, 1], "frequencia"),
    ([50, 120, 100, 1], "temperatura"),
    ([50, 65, 300, 1], "tempo_ciclo"),
    ([50, 65, 100, 0], "status"),
])
def test_anomalias_grosseiras_sao_detectadas(amostra, nome):
    v = treinado().verificar(amostra)
    assert [x.nome for x in v] == [nome]


def test_status_constante_nao_gera_limites_degenerados():
    # status sempre 1 no aprendizado -> σ=0; só o valor 0 (nunca visto) deve alarmar
    d = treinado()
    assert d.verificar([50, 65, 100, 1]) == []
    assert d.verificar([50, 65, 100, 0])


def test_piso_de_sigma_em_variavel_constante():
    d = DetectorAnomalia(k=3, sigma_min=0.5)
    d.aprender([[50, 65, 100, 1]] * 10)
    assert d.limites["frequencia"]["escala"] == 0.5
    assert d.verificar([51, 65, 100, 1]) == []       # 1 unidade de quantização não alarma
    assert d.verificar([55, 65, 100, 1]) != []


def test_persistencia_exige_amostras_consecutivas():
    d = treinado(min_consecutivas=3)
    ruim, bom = [80, 65, 100, 1], [50, 65, 100, 1]
    assert d.decidir(ruim) == [] and d.decidir(ruim) == []
    assert d.decidir(ruim) != []                      # terceira consecutiva
    d.decidir(bom)
    assert d.decidir(ruim) == []                      # contador zerou


def test_metodo_robusto_resiste_a_outlier_no_aprendizado():
    dados = normais()
    dados[0][1] = 2000.0                              # contaminação no aprendizado (leitura corrompida)
    c, r = DetectorAnomalia(metodo="classico"), DetectorAnomalia(metodo="robusto")
    c.aprender(dados)
    r.aprender(dados)
    assert r.limites["temperatura"]["escala"] < c.limites["temperatura"]["escala"]
    assert r.verificar([50, 120, 100, 1])             # robusto ainda detecta 120 °C
    assert not c.verificar([50, 120, 100, 1])         # clássico foi "cegado"


def test_parametros_invalidos():
    with pytest.raises(ValueError):
        DetectorAnomalia(metodo="xyz")
    with pytest.raises(ValueError):
        DetectorAnomalia(k=0)
    with pytest.raises(ValueError):
        DetectorAnomalia().aprender([[1, 2, 3, 4]])
