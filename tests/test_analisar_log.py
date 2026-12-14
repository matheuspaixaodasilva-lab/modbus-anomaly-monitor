from analisar_log import analisar


def test_taxa_de_alarmes_e_episodios(tmp_path):
    arq = tmp_path / "log.csv"
    linhas = ["timestamp,temperatura,estado,rotulo_real,alarme,violacoes,rtt_ms"]
    alarmes = [0, 1, 1, 0, 0, 1, 0, 0]     # 3 amostras em alarme, 2 episódios
    for i, a in enumerate(alarmes):
        viol = "temperatura=90 (esperado 1 a 2)" if a else ""
        linhas.append(f"{1000 + i * 450},20,1,,{a},{viol},0.2")   # 450 s entre amostras
    arq.write_text("\n".join(linhas))
    r = analisar(str(arq))
    assert (r["alarmes"], r["episodios"]) == (3, 2)
    assert r["causas"] == {"temperatura": 3}
    assert r["horas"] == 7 * 450 / 3600
