"""Gera resultados/grafico.png a partir das linhas do experimento (requer matplotlib)."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

AZUL, LARANJA = "#257de0", "#f47230"   # slots 1 e 2 da paleta categórica de referência
TEXTO, GRADE = "#191919", "#e3e3e3"
RUIDOS = ("uniforme", "gaussiano", "realista")


def gerar(linhas: list[dict], caminho: str) -> None:
    metricas = (("taxa_fp", "Falsos positivos (% das amostras normais)"),
                ("recall_sutis", "Detecção de desvios sutis (% das amostras)"))
    fig, eixos = plt.subplots(2, 2, figsize=(10, 6.4), dpi=160, sharex=True)
    largura = 0.34
    for r, pers in enumerate((1, 2)):
        for c, (chave, titulo) in enumerate(metricas):
            ax = eixos[r][c]
            for j, (metodo, cor, rot) in enumerate((("classico", AZUL, "μ ± 3σ (clássico)"),
                                                    ("robusto", LARANJA, "mediana ± 3·MAD (robusto)"))):
                vals = []
                for ruido in RUIDOS:
                    l = next(x for x in linhas if (x["ruido"], x["metodo"], x["persistencia"]) == (ruido, metodo, pers))
                    vals.append((l[chave] or 0) * 100)
                xs = [i + (j - 0.5) * (largura + 0.03) for i in range(len(RUIDOS))]
                barras = ax.bar(xs, vals, largura, color=cor, label=rot if (r, c) == (0, 0) else None)
                for b, v in zip(barras, vals):
                    ax.text(b.get_x() + b.get_width() / 2, v + 1.2, f"{v:.0f}%", ha="center",
                            va="bottom", fontsize=8, color=TEXTO)
            ax.set_ylim(0, 112)
            ax.set_xticks(range(len(RUIDOS)), [f"ruído {n}" for n in RUIDOS])
            ax.yaxis.grid(True, color=GRADE, linewidth=0.8)
            ax.set_axisbelow(True)
            for s in ("top", "right", "left"):
                ax.spines[s].set_visible(False)
            ax.tick_params(length=0, labelsize=9)
            ax.set_title(f"{titulo}\npersistência = {pers} amostra(s)", fontsize=9.5, loc="left", color=TEXTO)
    eixos[0][0].legend(loc="upper left", frameon=False, fontsize=8.5)
    fig.suptitle("Detector de anomalias Modbus: efeito do tipo de ruído, do método e da persistência",
                 fontsize=11, x=0.01, ha="left", color=TEXTO)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(caminho)
    plt.close(fig)


if __name__ == "__main__":
    # Regenera o gráfico a partir de resultados/resultados.csv, sem rodar o experimento.
    import csv
    import sys

    pasta = sys.argv[1] if len(sys.argv) > 1 else "resultados"
    with open(f"{pasta}/resultados.csv", encoding="utf-8") as f:
        linhas = []
        for row in csv.DictReader(f):
            row["persistencia"] = int(row["persistencia"])
            for chave in ("taxa_fp", "recall_sutis"):
                row[chave] = float(row[chave]) if row[chave] else None
            linhas.append(row)
    gerar(linhas, f"{pasta}/grafico.png")
    print(f"Gráfico salvo em {pasta}/grafico.png")
