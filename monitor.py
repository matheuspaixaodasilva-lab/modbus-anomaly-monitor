"""Monitor Modbus TCP com detecção de anomalias por limiares adaptativos.

Fluxo: fase de aprendizado (N amostras normais) -> cálculo dos limites -> monitoramento.
Ctrl+C encerra e imprime o relatório. Reconecta sozinho se o CLP cair.
Somente LEITURA: nunca escreve nada no CLP.

Exemplos:
    python monitor.py                                   # simulador, polling de 1 s
    python monitor.py --avaliar                         # lê o rótulo real (só simulação)
    python monitor.py --host 192.168.0.10 --porta 502 --mapa mapas/exemplo_float32_input.json \\
                      --aprendizado 600 --intervalo 1 --csv coleta.csv
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import time
from typing import Callable

from config import HOST, PORT
from detector import DetectorAnomalia
from mapa import Mapa, MapaInvalido, carregar_mapa
from metricas import Avaliador, imprimir_relatorio
from modbus_tcp import ModbusError, ProtocolError, ler_registradores

ERROS_RECUPERAVEIS = (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError,
                      ModbusError, ProtocolError)


def criar_detector(mapa: Mapa, k: float = 3.0, metodo: str = "classico",
                   persistencia: int = 1) -> DetectorAnomalia:
    """Detector com os nomes, unidades e pisos de σ vindos do mapa."""
    return DetectorAnomalia(
        k, metodo, persistencia,
        sigma_min={v.nome: v.sigma_minimo for v in mapa.continuas},
        continuas=[v.nome for v in mapa.continuas],
        discretas=[v.nome for v in mapa.discretas],
        unidades={v.nome: v.unidade for v in mapa.variaveis})


class Monitor:
    def __init__(self, detector: DetectorAnomalia, avaliador: Avaliador, *,
                 mapa: Mapa | None = None, host: str = HOST, porta: int = PORT,
                 intervalo: float = 1.0, n_aprendizado: int = 30, avaliar: bool = False,
                 max_amostras: int | None = None, silencioso: bool = False,
                 csv_path: str | None = None, reconectar_s: float = 2.0,
                 ao_amostrar: Callable[[int], None] | None = None):
        self.mapa = mapa or Mapa.padrao()
        self.detector, self.avaliador = detector, avaliador
        self.nomes = [v.nome for v in self.mapa.continuas] + [v.nome for v in self.mapa.discretas]
        if tuple(self.nomes) != detector.nomes:
            raise ValueError(f"detector {detector.nomes} não corresponde ao mapa {tuple(self.nomes)}")
        if avaliar and self.mapa.rotulo is None:
            raise ValueError("--avaliar exige uma variável de categoria 'rotulo' no mapa")
        self.unidades = {v.nome: v.unidade for v in self.mapa.variaveis}
        self.blocos = self.mapa.blocos(incluir_rotulo=avaliar)
        self.host, self.porta, self.intervalo = host, porta, intervalo
        self.n_aprendizado, self.avaliar = n_aprendizado, avaliar
        self.max_amostras, self.silencioso = max_amostras, silencioso
        self.csv_path, self.reconectar_s = csv_path, reconectar_s
        self.ao_amostrar = ao_amostrar  # hook: chamado com o índice antes de cada leitura
        self.aprendizado: list[list[float]] = []
        self.n = 0
        self.erros_comunicacao = 0
        self._tid = 0
        self._csv = None

    def _log(self, msg: str) -> None:
        if not self.silencioso:
            print(msg)

    def _continua(self) -> bool:
        return self.max_amostras is None or self.n < self.max_amostras

    async def _ler_ciclo(self, reader, writer) -> tuple[dict[str, float], float]:
        """Lê todos os blocos do mapa; devolve (valores decodificados, tempo total em ms)."""
        t0 = time.perf_counter()
        dados: dict[str, float] = {}
        for inicio, qtd, variaveis in self.blocos:
            regs = await ler_registradores(reader, writer, self._tid, inicio, qtd,
                                           self.mapa.unit_id, self.mapa.codigo_funcao)
            self._tid = (self._tid + 1) & 0xFFFF
            dados.update(self.mapa.decodificar(inicio, regs, variaveis))
        return dados, (time.perf_counter() - t0) * 1000

    async def executar(self) -> None:
        arquivo_csv = None
        if self.csv_path:
            arquivo_csv = open(self.csv_path, "w", newline="", encoding="utf-8")
            self._csv = csv.writer(arquivo_csv)
            self._csv.writerow(["timestamp", *self.nomes, "rotulo_real", "alarme", "violacoes", "rtt_ms"])
        try:
            while self._continua():
                try:
                    reader, writer = await asyncio.open_connection(self.host, self.porta)
                except OSError as e:
                    await self._falha(f"não conectou a {self.host}:{self.porta} ({e})")
                    continue
                self._log(f"[MONITOR] Conectado a {self.host}:{self.porta}. "
                          f"Aprendizado: {self.n_aprendizado} amostras. Ctrl+C encerra.\n")
                try:
                    while self._continua():
                        if self.ao_amostrar:
                            self.ao_amostrar(self.n)
                        dados, rtt_ms = await self._ler_ciclo(reader, writer)
                        self._processar(dados, rtt_ms)
                        self.n += 1
                        await asyncio.sleep(self.intervalo)
                except ERROS_RECUPERAVEIS as e:
                    await self._falha(f"falha na comunicação ({type(e).__name__}: {e})")
                finally:
                    writer.close()
                    try:
                        await writer.wait_closed()
                    except Exception:
                        pass
        finally:
            if arquivo_csv:
                arquivo_csv.close()

    async def _falha(self, msg: str) -> None:
        self.erros_comunicacao += 1
        self._log(f"[MONITOR] {msg}; nova tentativa em {self.reconectar_s:.0f}s")
        await asyncio.sleep(self.reconectar_s)

    def _texto(self, dados: dict[str, float]) -> str:
        return " ".join(f"{n}={dados[n]:.4g}{self.unidades.get(n, '')}" for n in self.nomes)

    def _processar(self, dados: dict[str, float], rtt_ms: float) -> None:
        medidas = [dados[n] for n in self.nomes]
        rotulo = dados.get(self.mapa.rotulo.nome) if (self.avaliar and self.mapa.rotulo) else None
        agora = time.perf_counter()
        hora = time.strftime("%H:%M:%S")

        if not self.detector.treinado:
            if rotulo:
                self._log("[AVISO] anomalia ativa durante o aprendizado: limites ficarão contaminados")
            self.aprendizado.append(medidas)
            self._log(f"[APRENDIZADO {len(self.aprendizado)}/{self.n_aprendizado}] {self._texto(dados)}")
            if len(self.aprendizado) >= self.n_aprendizado:
                self.detector.aprender(self.aprendizado)
                self._log("\n[MONITOR] Aprendizado concluído. Limites:")
                for linha in self.detector.descricao_limites():
                    self._log(f"  [LIMITE] {linha}")
                self._log("\n[MONITOR] Monitoramento ativo.\n")
            return

        t1 = time.perf_counter()
        violacoes = self.detector.decidir(medidas)
        deteccao_us = (time.perf_counter() - t1) * 1e6
        alarme = bool(violacoes)
        self.avaliador.registrar(agora, rotulo, alarme, rtt_ms, deteccao_us)

        if alarme:
            self._log(f"[{hora}] ⚠️  ANOMALIA DETECTADA: {', '.join(map(str, violacoes))}")
        else:
            self._log(f"[{hora}] ✅ Normal | {self._texto(dados)}")
        if self._csv:
            self._csv.writerow([f"{time.time():.3f}", *[f"{m:.6g}" for m in medidas],
                                "" if rotulo is None else rotulo, int(alarme),
                                "; ".join(map(str, violacoes)), f"{rtt_ms:.3f}"])


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--host", default=HOST)
    p.add_argument("--porta", type=int, default=PORT)
    p.add_argument("--mapa", default=None, help="JSON com o mapa de registradores (padrão: simulador)")
    p.add_argument("--intervalo", type=float, default=1.0, help="segundos entre leituras")
    p.add_argument("--aprendizado", type=int, default=30, help="amostras da fase de aprendizado")
    p.add_argument("--k", type=float, default=3.0, help="largura da faixa em desvios (padrão 3)")
    p.add_argument("--metodo", choices=DetectorAnomalia.METODOS, default="classico")
    p.add_argument("--persistencia", type=int, default=1, help="amostras consecutivas para alarmar")
    p.add_argument("--avaliar", action="store_true", help="lê o rótulo real (só existe no simulador)")
    p.add_argument("--max-amostras", type=int, default=None)
    p.add_argument("--csv", default=None, help="grava cada leitura em CSV")
    args = p.parse_args()

    try:
        mapa = carregar_mapa(args.mapa) if args.mapa else Mapa.padrao()
    except (MapaInvalido, OSError) as e:
        raise SystemExit(f"Erro no mapa de registradores: {e}")

    avaliador = Avaliador()
    monitor = Monitor(criar_detector(mapa, args.k, args.metodo, args.persistencia), avaliador,
                      mapa=mapa, host=args.host, porta=args.porta, intervalo=args.intervalo,
                      n_aprendizado=args.aprendizado, avaliar=args.avaliar,
                      max_amostras=args.max_amostras, csv_path=args.csv)
    try:
        asyncio.run(monitor.executar())
    except KeyboardInterrupt:
        pass
    finally:
        imprimir_relatorio(avaliador.resumo())
        if monitor.erros_comunicacao:
            print(f" Falhas de comunicação/reconexões: {monitor.erros_comunicacao}")


if __name__ == "__main__":
    main()
