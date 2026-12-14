"""Métricas de avaliação do detector, calculadas contra o rótulo real (ground truth).

Definições (padrão em detecção de anomalias):
  * taxa de detecção (recall)   = VP / (VP + FN)
  * taxa de falsos positivos    = FP / (FP + VN)   -> só sobre amostras NORMAIS
  * precisão                    = VP / (VP + FP)
  * latência de detecção        = tempo entre a 1ª amostra anômala de um episódio
                                  e o 1º alarme nesse episódio
  * latência de rede (RTT)      = requisição -> resposta Modbus (não inclui o
                                  intervalo de polling)
"""
from __future__ import annotations

import numpy as np

from config import ANOMALIAS


def _estatisticas(valores: list[float]) -> dict | None:
    if not valores:
        return None
    a = np.asarray(valores, dtype=float)
    return {
        "n": int(a.size),
        "media": float(a.mean()),
        "p50": float(np.percentile(a, 50)),
        "p95": float(np.percentile(a, 95)),
        "p99": float(np.percentile(a, 99)),
        "max": float(a.max()),
    }


def _div(a: float, b: float) -> float | None:
    return a / b if b else None


class Avaliador:
    def __init__(self) -> None:
        self.total = 0
        self.alarmes = 0
        self.rotulados = 0
        self.vp = self.fp = self.vn = self.fn = 0
        self.rtt_ms: list[float] = []
        self.deteccao_us: list[float] = []
        self._por_tipo: dict[int, dict[str, int]] = {}
        self._episodios: list[dict] = []
        self._atual: dict | None = None

    def registrar(self, t: float, rotulo: int | None, alarme: bool,
                  rtt_ms: float | None = None, deteccao_us: float | None = None) -> None:
        """`rotulo` = tipo real da anomalia ativa (0 = normal) ou None se desconhecido."""
        self.total += 1
        self.alarmes += int(alarme)
        if rtt_ms is not None:
            self.rtt_ms.append(rtt_ms)
        if deteccao_us is not None:
            self.deteccao_us.append(deteccao_us)
        if rotulo is None:
            return

        self.rotulados += 1
        real = rotulo != 0
        if real and alarme:
            self.vp += 1
        elif real:
            self.fn += 1
        elif alarme:
            self.fp += 1
        else:
            self.vn += 1

        if not real:
            self._atual = None
            return

        d = self._por_tipo.setdefault(rotulo, {"amostras": 0, "detectadas": 0})
        d["amostras"] += 1
        d["detectadas"] += int(alarme)

        if self._atual is None or self._atual["tipo"] != rotulo:
            self._atual = {"tipo": rotulo, "t0": t, "n0": self.rotulados,
                           "lat_s": None, "lat_n": None}
            self._episodios.append(self._atual)
        if alarme and self._atual["lat_s"] is None:
            self._atual["lat_s"] = t - self._atual["t0"]
            self._atual["lat_n"] = self.rotulados - self._atual["n0"]

    def resumo(self) -> dict:
        positivos, negativos = self.vp + self.fn, self.fp + self.vn
        precisao = _div(self.vp, self.vp + self.fp)
        recall = _div(self.vp, positivos)
        f1 = (2 * precisao * recall / (precisao + recall)
              if precisao and recall else (0.0 if precisao is not None and recall is not None else None))

        por_tipo = {}
        for tipo, d in sorted(self._por_tipo.items()):
            eps = [e for e in self._episodios if e["tipo"] == tipo]
            det = [e for e in eps if e["lat_s"] is not None]
            por_tipo[tipo] = {
                "descricao": ANOMALIAS.get(tipo, ("desconhecida",))[0],
                "amostras": d["amostras"],
                "taxa_deteccao": d["detectadas"] / d["amostras"],
                "episodios": len(eps),
                "episodios_detectados": len(det),
                "latencia_mediana_s": float(np.median([e["lat_s"] for e in det])) if det else None,
                "latencia_mediana_amostras": float(np.median([e["lat_n"] for e in det])) if det else None,
            }

        return {
            "total": self.total, "alarmes": self.alarmes, "rotulados": self.rotulados,
            "vp": self.vp, "fp": self.fp, "vn": self.vn, "fn": self.fn,
            "taxa_deteccao": recall, "taxa_fp": _div(self.fp, negativos),
            "precisao": precisao, "f1": f1,
            "por_tipo": por_tipo,
            "rtt_ms": _estatisticas(self.rtt_ms),
            "deteccao_us": _estatisticas(self.deteccao_us),
        }


def _pct(x: float | None) -> str:
    return "n/d" if x is None else f"{x * 100:.1f}%"


def imprimir_relatorio(r: dict) -> None:
    print("\n" + "=" * 64)
    print("                 RELATÓRIO DE MÉTRICAS — MONITOR MODBUS")
    print("=" * 64)
    print(f" Leituras em monitoramento ativo : {r['total']}")
    print(f" Alarmes emitidos                : {r['alarmes']}")

    if r["rotulados"]:
        print(f"\n Matriz de confusão (por amostra, vs. rótulo real)")
        print(f"   VP={r['vp']}  FN={r['fn']}  FP={r['fp']}  VN={r['vn']}")
        print(f" Taxa de detecção (recall)       : {_pct(r['taxa_deteccao'])}")
        print(f" Taxa de falsos positivos        : {_pct(r['taxa_fp'])}   (FP / amostras normais)")
        print(f" Precisão                        : {_pct(r['precisao'])}")
        if r["por_tipo"]:
            print("\n Por tipo de anomalia:")
            for tipo, d in r["por_tipo"].items():
                lat = d["latencia_mediana_s"]
                lat_txt = "não detectada" if lat is None else \
                    f"{lat * 1000:.0f} ms ({d['latencia_mediana_amostras']:.0f} amostras)"
                print(f"   [{tipo}] {d['descricao']:<40} recall={_pct(d['taxa_deteccao']):>6} "
                      f"| eps {d['episodios_detectados']}/{d['episodios']} | latência mediana: {lat_txt}")
    else:
        print("\n (sem rótulo real: execute com --avaliar para ver recall/falsos positivos)")

    for chave, titulo, un in (("rtt_ms", "Latência de rede (RTT Modbus)", "ms"),
                              ("deteccao_us", "Tempo de processamento do detector", "µs")):
        s = r[chave]
        if s:
            print(f"\n {titulo}: média={s['media']:.3f}{un} p50={s['p50']:.3f}{un} "
                  f"p95={s['p95']:.3f}{un} p99={s['p99']:.3f}{un} máx={s['max']:.3f}{un}")
    print("\n" + "=" * 64)
