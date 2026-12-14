"""Detector estatístico de anomalias por limiares adaptativos (μ ± kσ).

Diferenças em relação à versão original:
  * variáveis discretas (ex.: status): qualquer valor nunca visto no aprendizado é
    anomalia (antes dependia de desvio padrão zero, o que era frágil);
  * piso mínimo para σ (registradores inteiros: σ=0 geraria limites degenerados);
  * método "robusto" opcional (mediana ± k·1,4826·MAD);
  * persistência opcional: só alarma após N amostras consecutivas violando;
  * nomes das variáveis configuráveis (mapa de registradores).

Convenção do vetor de amostra: primeiro as variáveis contínuas, depois as discretas.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from config import NOMES, UNIDADES

CONTINUAS_PADRAO = NOMES[:3]
DISCRETAS_PADRAO = NOMES[3:]
FATOR_MAD = 1.4826  # converte MAD em estimativa de σ para dados gaussianos


@dataclass(frozen=True)
class Violacao:
    nome: str
    valor: float
    esperado: str

    def __str__(self) -> str:
        return f"{self.nome}={self.valor:g} (esperado {self.esperado})"


class DetectorAnomalia:
    METODOS = ("classico", "robusto")

    def __init__(self, k: float = 3.0, metodo: str = "classico", min_consecutivas: int = 1,
                 sigma_min: float | dict[str, float] = 0.5,
                 continuas: tuple[str, ...] | list[str] = CONTINUAS_PADRAO,
                 discretas: tuple[str, ...] | list[str] = DISCRETAS_PADRAO,
                 unidades: dict[str, str] | None = None):
        if metodo not in self.METODOS:
            raise ValueError(f"metodo deve ser um de {self.METODOS}")
        if k <= 0 or min_consecutivas < 1:
            raise ValueError("k > 0 e min_consecutivas >= 1")
        piso = list(sigma_min.values()) if isinstance(sigma_min, dict) else [sigma_min]
        if any(p <= 0 for p in piso):
            raise ValueError("sigma_min deve ser > 0")
        self.k, self.metodo, self.min_consecutivas = k, metodo, min_consecutivas
        self.sigma_min = sigma_min
        self.continuas, self.discretas = tuple(continuas), tuple(discretas)
        self.unidades = unidades if unidades is not None else UNIDADES
        self.limites: dict[str, dict[str, float]] = {}
        self.validos: dict[str, frozenset[int]] = {}
        self._consecutivas = 0

    @property
    def nomes(self) -> tuple[str, ...]:
        return self.continuas + self.discretas

    @property
    def treinado(self) -> bool:
        return bool(self.limites) or bool(self.validos)

    def _piso(self, nome: str) -> float:
        if isinstance(self.sigma_min, dict):
            return self.sigma_min.get(nome, 0.5)
        return self.sigma_min

    def aprender(self, amostras) -> None:
        arr = np.asarray(amostras, dtype=float)
        n_col = len(self.nomes)
        if arr.ndim != 2 or arr.shape[1] < n_col or arr.shape[0] < 2:
            raise ValueError(f"são necessárias >= 2 amostras com {n_col} variáveis")
        for i, nome in enumerate(self.continuas):
            x = arr[:, i]
            if self.metodo == "classico":
                centro, escala = float(np.mean(x)), float(np.std(x))
            else:
                centro = float(np.median(x))
                escala = FATOR_MAD * float(np.median(np.abs(x - centro)))
            escala = max(escala, self._piso(nome))
            self.limites[nome] = {"centro": centro, "escala": escala,
                                  "min": centro - self.k * escala, "max": centro + self.k * escala}
        for j, nome in enumerate(self.discretas):
            self.validos[nome] = frozenset(int(v) for v in arr[:, len(self.continuas) + j])
        self._consecutivas = 0

    def verificar(self, valores) -> list[Violacao]:
        """Violações de UMA amostra, sem estado (sem persistência)."""
        if not self.treinado:
            raise RuntimeError("detector não treinado: chame aprender() primeiro")
        violacoes = []
        for i, nome in enumerate(self.continuas):
            lim, v = self.limites[nome], valores[i]
            if v < lim["min"] or v > lim["max"]:
                violacoes.append(Violacao(nome, v, f"{lim['min']:.4g} a {lim['max']:.4g}"))
        for j, nome in enumerate(self.discretas):
            v = valores[len(self.continuas) + j]
            if int(v) not in self.validos[nome]:
                lista = ",".join(str(s) for s in sorted(self.validos[nome]))
                violacoes.append(Violacao(nome, v, f"{{{lista}}}"))
        return violacoes

    def decidir(self, valores) -> list[Violacao]:
        """Aplica a regra de persistência; devolve violações só se houver alarme."""
        violacoes = self.verificar(valores)
        self._consecutivas = self._consecutivas + 1 if violacoes else 0
        return violacoes if self._consecutivas >= self.min_consecutivas else []

    def descricao_limites(self) -> list[str]:
        linhas = []
        for nome in self.continuas:
            lim, un = self.limites[nome], self.unidades.get(nome, "")
            linhas.append(f"{nome}: centro={lim['centro']:.4g}{un} σ={lim['escala']:.3g} "
                          f"| faixa {lim['min']:.4g} a {lim['max']:.4g}")
        for nome in self.discretas:
            linhas.append(f"{nome}: valores válidos {sorted(self.validos[nome])}")
        return linhas
