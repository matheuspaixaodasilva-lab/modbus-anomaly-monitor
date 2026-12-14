"""Simulador de CLP com servidor Modbus TCP.

Modelos de ruído (--ruido):
  uniforme  : o da versão original (inteiros uniformes) - ruído "bem comportado";
  gaussiano : amostras i.i.d. normais;
  realista  : frequência e temperatura autocorrelacionadas (AR(1), temperatura com
              deriva lenta) e tempo de ciclo com cauda pesada (lognormal + picos
              raros de jitter), ou seja, NÃO gaussiano.

Anomalias vêm do arquivo `anomalia.txt` (escrito pelo injetor) ou, em testes e
no experimento, do atributo `tipo_forcado`.
"""
from __future__ import annotations

import argparse
import asyncio
import os

import numpy as np

from config import (ANOMALIAS, ARQUIVO_ANOMALIA, HOST, N_REGISTRADORES, PORT, REG_ROTULO)
from modbus_tcp import ProtocolError, ler_quadro, responder

RUIDOS = ("uniforme", "gaussiano", "realista")


def ler_tipo_do_arquivo(caminho: str | None) -> int:
    """Lê o tipo de anomalia; qualquer problema (ausente, vazio, inválido) = normal."""
    if not caminho:
        return 0
    try:
        with open(caminho, encoding="utf-8") as f:
            tipo = int(f.read().strip())
    except (OSError, ValueError):
        return 0
    return tipo if tipo in ANOMALIAS else 0


class CLPSimulado:
    def __init__(self, ruido: str = "gaussiano", seed: int | None = None,
                 arquivo: str | None = ARQUIVO_ANOMALIA):
        if ruido not in RUIDOS:
            raise ValueError(f"ruido deve ser um de {RUIDOS}")
        self.ruido = ruido
        self.arquivo = arquivo
        self.rng = np.random.default_rng(seed)
        self.tipo_forcado: int | None = None
        self.registradores = [50, 65, 100, 1, 0]  # freq, temp, ciclo, status, rótulo
        self._ar_freq = 0.0
        self._ar_temp = 0.0

    def tipo_atual(self) -> int:
        if self.tipo_forcado is not None:
            return self.tipo_forcado
        return ler_tipo_do_arquivo(self.arquivo)

    def _amostra_normal(self) -> tuple[float, float, float]:
        r = self.rng
        if self.ruido == "uniforme":
            return (int(r.integers(48, 53)), int(r.integers(60, 71)), int(r.integers(95, 106)))
        if self.ruido == "gaussiano":
            return (r.normal(50, 1.0), r.normal(65, 3.0), r.normal(100, 4.0))
        # realista
        phi_f, phi_t = 0.90, 0.98
        self._ar_freq = phi_f * self._ar_freq + np.sqrt(1 - phi_f**2) * 1.0 * r.normal()
        self._ar_temp = phi_t * self._ar_temp + np.sqrt(1 - phi_t**2) * 3.0 * r.normal()
        ciclo = 95 + r.lognormal(mean=np.log(5.0), sigma=0.6)
        if r.random() < 0.01:  # pico raro de jitter de scan
            ciclo += r.uniform(20, 60)
        return (50 + self._ar_freq, 65 + self._ar_temp + r.normal(0, 0.5), ciclo)

    def atualizar(self) -> int:
        """Gera um novo conjunto de registradores. Devolve o tipo de anomalia ativo."""
        tipo = self.tipo_atual()
        regs = [int(np.clip(round(v), 0, 65535)) for v in self._amostra_normal()] + [1]
        if tipo in ANOMALIAS:
            for indice, valor in ANOMALIAS[tipo][1].items():
                regs[indice] = valor
        regs.append(tipo)
        self.registradores[:] = regs  # troca atômica no loop de eventos
        return tipo

    async def loop(self, intervalo: float = 1.0, verbose: bool = True) -> None:
        while True:
            tipo = self.atualizar()
            if verbose:
                f, t, c, s, _ = self.registradores
                marca = f" [anomalia {tipo}]" if tipo else ""
                print(f"[CLP] Freq={f} Temp={t} Ciclo={c} Status={s}{marca}")
            await asyncio.sleep(intervalo)


async def atender_cliente(reader: asyncio.StreamReader, writer: asyncio.StreamWriter,
                          clp: CLPSimulado) -> None:
    try:
        while True:
            transaction_id, unit_id, pdu = await ler_quadro(reader)
            writer.write(responder(transaction_id, unit_id, pdu, clp.registradores))
            await writer.drain()
    except (asyncio.IncompleteReadError, ConnectionError):
        pass  # cliente desconectou
    except ProtocolError as e:
        print(f"[CLP] Quadro inválido, encerrando conexão: {e}")
    finally:
        writer.close()


async def iniciar_servidor(clp: CLPSimulado, host: str = HOST, porta: int = PORT):
    return await asyncio.start_server(lambda r, w: atender_cliente(r, w, clp), host, porta)


async def main(args: argparse.Namespace) -> None:
    clp = CLPSimulado(ruido=args.ruido, seed=args.seed, arquivo=args.arquivo)
    servidor = await iniciar_servidor(clp, args.host, args.porta)
    print(f"[CLP] Simulador Modbus TCP em {args.host}:{args.porta} "
          f"(ruído={args.ruido}, {N_REGISTRADORES} registradores; reg {REG_ROTULO} = rótulo real)")
    async with servidor:
        await asyncio.gather(servidor.serve_forever(),
                             clp.loop(args.intervalo, not args.silencioso))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default=HOST)
    p.add_argument("--porta", type=int, default=PORT)
    p.add_argument("--intervalo", type=float, default=1.0, help="segundos entre atualizações (padrão 1)")
    p.add_argument("--ruido", choices=RUIDOS, default="uniforme")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--arquivo", default=ARQUIVO_ANOMALIA, help="arquivo de anomalia (padrão anomalia.txt)")
    p.add_argument("--silencioso", action="store_true")
    try:
        asyncio.run(main(p.parse_args()))
    except KeyboardInterrupt:
        print("\n[CLP] Encerrado.")
