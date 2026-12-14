"""Analisa o CSV gerado por `monitor.py --csv`: taxa de alarmes por hora, episódios e causas.

Uso típico na coleta de baseline (CLP em operação NORMAL, sem injetar nada):
    python analisar_log.py coleta.csv
Todo alarme nesse cenário é, por definição, falso positivo.
"""
from __future__ import annotations

import csv
import sys
from collections import Counter


def analisar(caminho: str) -> dict:
    with open(caminho, newline="", encoding="utf-8") as f:
        linhas = list(csv.DictReader(f))
    if not linhas:
        raise SystemExit("CSV vazio: o monitor ainda não saiu da fase de aprendizado?")
    ts = [float(l["timestamp"]) for l in linhas]
    alarmes = [int(l["alarme"]) for l in linhas]
    horas = max((ts[-1] - ts[0]) / 3600, 1e-9)

    episodios, atual = 0, False
    for a in alarmes:
        if a and not atual:
            episodios += 1
        atual = bool(a)

    causas = Counter()
    for l in linhas:
        if int(l["alarme"]):
            for parte in l["violacoes"].split("; "):
                if "=" in parte:
                    causas[parte.split("=")[0]] += 1
    return {"amostras": len(linhas), "horas": horas, "alarmes": sum(alarmes),
            "alarmes_por_hora": sum(alarmes) / horas, "episodios": episodios,
            "episodios_por_hora": episodios / horas, "causas": dict(causas.most_common())}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Uso: python analisar_log.py arquivo.csv")
    r = analisar(sys.argv[1])
    print(f"Amostras monitoradas : {r['amostras']} em {r['horas']:.2f} h")
    print(f"Amostras em alarme   : {r['alarmes']} ({r['alarmes_por_hora']:.1f}/h)")
    print(f"Episódios de alarme  : {r['episodios']} ({r['episodios_por_hora']:.2f}/h)  <- compare com o que a equipe tolera")
    print("Variáveis que mais alarmaram:", r["causas"] or "nenhuma")
