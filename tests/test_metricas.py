import pytest

from metricas import Avaliador


def test_matriz_de_confusao_e_taxas():
    a = Avaliador()
    #            t  rotulo alarme
    a.registrar(0, 0, False)   # VN
    a.registrar(1, 0, True)    # FP
    a.registrar(2, 0, False)   # VN
    a.registrar(3, 0, False)   # VN
    a.registrar(4, 2, True)    # VP
    a.registrar(5, 2, False)   # FN
    r = a.resumo()
    assert (r["vp"], r["fp"], r["vn"], r["fn"]) == (1, 1, 3, 1)
    assert r["taxa_fp"] == pytest.approx(1 / 4)       # FP / (FP+VN), não FP/total
    assert r["taxa_deteccao"] == pytest.approx(1 / 2)
    assert r["precisao"] == pytest.approx(1 / 2)


def test_latencia_de_deteccao_por_episodio():
    a = Avaliador()
    a.registrar(0.0, 0, False)
    a.registrar(1.0, 3, False)   # início do episódio
    a.registrar(1.5, 3, False)
    a.registrar(2.0, 3, True)    # 1º alarme: 1,0 s e 2 amostras depois
    a.registrar(2.5, 3, True)
    a.registrar(3.0, 0, False)
    t = a.resumo()["por_tipo"][3]
    assert t["latencia_mediana_s"] == pytest.approx(1.0)
    assert t["latencia_mediana_amostras"] == 2
    assert (t["episodios"], t["episodios_detectados"]) == (1, 1)


def test_episodio_nao_detectado():
    a = Avaliador()
    a.registrar(0, 5, False)
    a.registrar(1, 5, False)
    t = a.resumo()["por_tipo"][5]
    assert t["episodios_detectados"] == 0 and t["latencia_mediana_s"] is None


def test_sem_rotulo_conta_apenas_alarmes():
    a = Avaliador()
    a.registrar(0, None, True, rtt_ms=0.4)
    a.registrar(1, None, False, rtt_ms=0.6)
    r = a.resumo()
    assert (r["total"], r["alarmes"], r["rotulados"]) == (2, 1, 0)
    assert r["taxa_fp"] is None and r["rtt_ms"]["media"] == pytest.approx(0.5)
