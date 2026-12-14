"""Testes ponta a ponta: servidor Modbus real em loopback + monitor + injetor."""
import asyncio

from detector import DetectorAnomalia
from injetor_anomalia import ativar, remover
from metricas import Avaliador
from monitor import Monitor
from simulador_clp import CLPSimulado, iniciar_servidor, ler_tipo_do_arquivo


async def executar_cenario(clp, n_total, ao_amostrar=None, **kw):
    servidor = await iniciar_servidor(clp, "127.0.0.1", 0)
    porta = servidor.sockets[0].getsockname()[1]
    tarefa = asyncio.create_task(clp.loop(0.002, verbose=False))
    av = Avaliador()
    mon = Monitor(DetectorAnomalia(**kw), av, host="127.0.0.1", porta=porta, intervalo=0.005,
                  n_aprendizado=40, avaliar=True, max_amostras=n_total,
                  silencioso=True, ao_amostrar=ao_amostrar)
    try:
        await asyncio.wait_for(mon.executar(), 30)
    finally:
        tarefa.cancel()
        servidor.close()
        await servidor.wait_closed()
    return av.resumo()


def test_ponta_a_ponta_detecta_falha_critica_e_rotulo_bate():
    clp = CLPSimulado(ruido="gaussiano", seed=1, arquivo=None)

    def agenda(n):  # amostras 40..79 normais, 80..109 com status=0, depois normal
        clp.tipo_forcado = 4 if 80 <= n < 110 else 0

    r = asyncio.run(executar_cenario(clp, 140, agenda))
    assert r["rotulados"] == 100
    assert r["por_tipo"][4]["episodios_detectados"] == 1
    assert r["por_tipo"][4]["taxa_deteccao"] > 0.8    # ~1 atualização de atraso no início
    assert r["taxa_fp"] < 0.1


def test_monitor_se_recupera_de_servidor_ausente_e_respeita_max_amostras():
    async def cenario():
        clp = CLPSimulado(seed=2, arquivo=None)
        servidor = await iniciar_servidor(clp, "127.0.0.1", 0)
        porta = servidor.sockets[0].getsockname()[1]
        tarefa = asyncio.create_task(clp.loop(0.002, verbose=False))
        mon = Monitor(DetectorAnomalia(), Avaliador(), host="127.0.0.1", porta=porta,
                      intervalo=0.002, n_aprendizado=10, max_amostras=25, silencioso=True)
        await asyncio.wait_for(mon.executar(), 15)
        tarefa.cancel()
        servidor.close()
        return mon.n

    assert asyncio.run(cenario()) == 25


def test_injetor_atomico_e_simulador_tolerante_a_arquivo_invalido(tmp_path):
    caminho = str(tmp_path / "anomalia.txt")
    assert ler_tipo_do_arquivo(caminho) == 0           # ausente
    ativar(3, caminho)
    assert ler_tipo_do_arquivo(caminho) == 3
    (tmp_path / "anomalia.txt").write_text("")          # arquivo "pela metade"
    assert ler_tipo_do_arquivo(caminho) == 0            # antes derrubava o simulador
    (tmp_path / "anomalia.txt").write_text("99")        # tipo inexistente
    assert ler_tipo_do_arquivo(caminho) == 0
    ativar(1, caminho)
    remover(caminho)
    remover(caminho)                                    # idempotente
    assert ler_tipo_do_arquivo(caminho) == 0


def test_simulador_aplica_anomalia_e_rotulo():
    clp = CLPSimulado(seed=3, arquivo=None)
    clp.tipo_forcado = 2
    clp.atualizar()
    assert clp.registradores[1] == 120 and clp.registradores[4] == 2
    clp.tipo_forcado = 0
    clp.atualizar()
    assert clp.registradores[4] == 0 and clp.registradores[3] == 1
