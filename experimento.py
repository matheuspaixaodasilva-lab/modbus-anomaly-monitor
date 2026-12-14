"""Experimento reprodutível: avalia o detector contra rótulos reais, em vários cenários.

Para cada combinação (modelo de ruído x método x persistência):
  1. sobe um servidor Modbus TCP em loopback com o CLP simulado;
  2. aprende os limites com amostras normais;
  3. injeta, em ordem embaralhada, episódios das 7 anomalias (4 grosseiras + 3 sutis)
     separados por trechos normais;
  4. compara cada alarme com o rótulo real (registrador 4) e grava as métricas.

Saída: resultados/resultados.csv, resultados/resultados.md e (opcional) resultados/grafico.png

    python experimento.py                 # ~2-3 min
    python experimento.py --rapido        # ~30 s, menos amostras
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import itertools
import os

import numpy as np

from config import ANOMALIAS, TIPOS_GROSSEIROS, TIPOS_SUTIS
from detector import DetectorAnomalia
from metricas import Avaliador
from monitor import Monitor
from simulador_clp import RUIDOS, CLPSimulado, iniciar_servidor

APRENDIZADO = 100
NORMAIS_POR_BLOCO = 25
ANOMALAS_POR_BLOCO = 15


def montar_cronograma(ciclos: int, seed: int) -> list[int]:
    """Lista de tipos (0 = normal) para cada amostra após o aprendizado."""
    rng = np.random.default_rng(seed)
    cron: list[int] = []
    for _ in range(ciclos):
        for tipo in rng.permutation(list(ANOMALIAS)):
            cron += [0] * NORMAIS_POR_BLOCO + [int(tipo)] * ANOMALAS_POR_BLOCO
    return cron + [0] * NORMAIS_POR_BLOCO


async def rodar(ruido: str, metodo: str, persistencia: int, k: float, ciclos: int,
                seed: int, intervalo_clp: float, intervalo_poll: float) -> dict:
    clp = CLPSimulado(ruido=ruido, seed=seed, arquivo=None)
    cron = montar_cronograma(ciclos, seed)
    clp.tipo_forcado = 0

    def agenda(n: int) -> None:
        i = n - APRENDIZADO
        clp.tipo_forcado = cron[i] if 0 <= i < len(cron) else 0

    servidor = await iniciar_servidor(clp, "127.0.0.1", 0)
    porta = servidor.sockets[0].getsockname()[1]
    tarefa_clp = asyncio.create_task(clp.loop(intervalo_clp, verbose=False))
    av = Avaliador()
    monitor = Monitor(DetectorAnomalia(k, metodo, persistencia), av, host="127.0.0.1",
                      porta=porta, intervalo=intervalo_poll, n_aprendizado=APRENDIZADO,
                      avaliar=True, max_amostras=APRENDIZADO + len(cron),
                      silencioso=True, ao_amostrar=agenda)
    try:
        await monitor.executar()
    finally:
        tarefa_clp.cancel()
        servidor.close()
        await servidor.wait_closed()
    return av.resumo()


def agregar(r: dict, tipos: tuple[int, ...]) -> float | None:
    dets = sum(r["por_tipo"][t]["taxa_deteccao"] * r["por_tipo"][t]["amostras"]
               for t in tipos if t in r["por_tipo"])
    n = sum(r["por_tipo"][t]["amostras"] for t in tipos if t in r["por_tipo"])
    return dets / n if n else None


def mediana_latencia(r: dict, tipos: tuple[int, ...]) -> float | None:
    v = [r["por_tipo"][t]["latencia_mediana_s"] for t in tipos
         if t in r["por_tipo"] and r["por_tipo"][t]["latencia_mediana_s"] is not None]
    return float(np.median(v)) if v else None


def linha(ruido, metodo, pers, r) -> dict:
    rtt, det = r["rtt_ms"], r["deteccao_us"]
    return {
        "ruido": ruido, "metodo": metodo, "persistencia": pers,
        "amostras_normais": r["vn"] + r["fp"], "amostras_anomalas": r["vp"] + r["fn"],
        "taxa_fp": r["taxa_fp"], "recall_grosseiras": agregar(r, TIPOS_GROSSEIROS),
        "recall_sutis": agregar(r, TIPOS_SUTIS), "precisao": r["precisao"],
        "lat_deteccao_mediana_s": mediana_latencia(r, TIPOS_GROSSEIROS),
        "rtt_p50_ms": rtt["p50"], "rtt_p95_ms": rtt["p95"], "rtt_p99_ms": rtt["p99"],
        "proc_detector_p50_us": det["p50"],
        "por_tipo": {t: d["taxa_deteccao"] for t, d in r["por_tipo"].items()},
    }


def fmt(x, pct=False, nd=2):
    if x is None:
        return "n/d"
    return f"{x * 100:.1f}%" if pct else f"{x:.{nd}f}"


def escrever_saidas(linhas: list[dict], pasta: str, args) -> None:
    os.makedirs(pasta, exist_ok=True)
    colunas = [c for c in linhas[0] if c != "por_tipo"] + [f"recall_tipo_{t}" for t in ANOMALIAS]
    with open(os.path.join(pasta, "resultados.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(colunas)
        for l in linhas:
            w.writerow([l[c] for c in colunas[:-len(ANOMALIAS)]] +
                       [l["por_tipo"].get(t) for t in ANOMALIAS])

    md = ["| Ruído | Método | Persist. | Falsos pos. | Recall grosseiras | Recall sutis | Precisão | Latência detecção (mediana) | RTT p50 / p99 |",
          "|---|---|---|---|---|---|---|---|---|"]
    for l in linhas:
        md.append(f"| {l['ruido']} | {l['metodo']} | {l['persistencia']} | {fmt(l['taxa_fp'], True)} "
                  f"| {fmt(l['recall_grosseiras'], True)} | {fmt(l['recall_sutis'], True)} "
                  f"| {fmt(l['precisao'], True)} | {fmt(l['lat_deteccao_mediana_s'], nd=3)} s "
                  f"| {fmt(l['rtt_p50_ms'], nd=3)} / {fmt(l['rtt_p99_ms'], nd=3)} ms |")
    md += ["", "Recall por tipo de anomalia (persistência 1):", "",
           "| Ruído | Método | " + " | ".join(f"[{t}]" for t in ANOMALIAS) + " |",
           "|---|---|" + "---|" * len(ANOMALIAS)]
    for l in linhas:
        if l["persistencia"] == 1:
            md.append(f"| {l['ruido']} | {l['metodo']} | " +
                      " | ".join(fmt(l["por_tipo"].get(t), True) for t in ANOMALIAS) + " |")
    md += ["", f"Parâmetros: k={args.k}, aprendizado={APRENDIZADO} amostras, {args.ciclos} ciclos x "
               f"{len(ANOMALIAS)} anomalias x {ANOMALAS_POR_BLOCO} amostras, seed={args.seed}, "
               f"atualização do CLP={args.intervalo_clp * 1000:.0f} ms, polling={args.intervalo_poll * 1000:.0f} ms."]
    with open(os.path.join(pasta, "resultados.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")


async def main(args: argparse.Namespace) -> None:
    grade = list(itertools.product(RUIDOS, ("classico", "robusto"), (1, 2)))
    linhas = []
    for i, (ruido, metodo, pers) in enumerate(grade, 1):
        print(f"[{i}/{len(grade)}] ruído={ruido} método={metodo} persistência={pers} ...", flush=True)
        r = await rodar(ruido, metodo, pers, args.k, args.ciclos, args.seed,
                        args.intervalo_clp, args.intervalo_poll)
        linhas.append(linha(ruido, metodo, pers, r))
    escrever_saidas(linhas, args.saida, args)
    print(open(os.path.join(args.saida, "resultados.md"), encoding="utf-8").read())
    if args.grafico:
        from grafico import gerar
        gerar(linhas, os.path.join(args.saida, "grafico.png"))
        print(f"Gráfico salvo em {args.saida}/grafico.png")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--k", type=float, default=3.0)
    p.add_argument("--ciclos", type=int, default=3, help="repetições do ciclo de anomalias")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--intervalo-clp", type=float, default=0.005)
    p.add_argument("--intervalo-poll", type=float, default=0.010)
    p.add_argument("--saida", default="resultados")
    p.add_argument("--grafico", action="store_true", help="gera grafico.png (requer matplotlib)")
    p.add_argument("--rapido", action="store_true", help="1 ciclo, para teste rápido")
    a = p.parse_args()
    if a.rapido:
        a.ciclos = 1
    asyncio.run(main(a))
