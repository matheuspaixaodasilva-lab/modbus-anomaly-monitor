"""Compatibilidade com uma implementação INDEPENDENTE de Modbus TCP (pymodbus).

Evita o teste circular "meu cliente fala com o meu servidor": aqui o meu cliente lê de um
servidor pymodbus e o cliente pymodbus lê do meu servidor.
"""
import asyncio
import inspect

import pytest

pymodbus = pytest.importorskip("pymodbus")
if tuple(int(x) for x in pymodbus.__version__.split(".")[:2]) < (3, 13):
    pytest.skip("requer pymodbus >= 3.13 (API SimDevice/SimData estável)", allow_module_level=True)
from pymodbus.client import AsyncModbusTcpClient
from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

from modbus_tcp import ModbusError, ler_holding_registers
from simulador_clp import CLPSimulado, iniciar_servidor

VALORES = [50, 65, 100, 1, 0]


def _novo_servidor(holding=None, input_=None):
    """Servidor pymodbus com a API nova (SimDevice/SimData).

    holding / input_: (endereço_base_0, [valores]) ou None. A API antiga (ModbusDeviceContext)
    tem endereçamento que muda entre versões (ex.: 3.13.x), por isso não é usada aqui.
    """
    def regs(par):
        return [SimData(par[0], values=par[1], datatype=DataType.REGISTERS)] if par else \
            [SimData(0, values=0, datatype=DataType.REGISTERS)]
    bits = [SimData(0, values=False, datatype=DataType.BITS)]
    dispositivo = SimDevice(1, simdata=(bits, bits, regs(holding), regs(input_)))
    return ModbusTcpServer(dispositivo, address=("127.0.0.1", 0))


def _porta(servidor):
    t = servidor.transport
    return t.sockets[0].getsockname()[1] if hasattr(t, "sockets") else servidor.server.sockets[0].getsockname()[1]



def _kw_unit(fn):
    """O nome do parâmetro de unit id mudou entre versões do pymodbus."""
    params = inspect.signature(fn).parameters
    for nome in ("device_id", "slave", "unit"):
        if nome in params:
            return {nome: 1}
    return {}


def test_meu_cliente_le_de_servidor_pymodbus():
    async def cenario():
        servidor = _novo_servidor(holding=(0, VALORES))
        await servidor.serve_forever(background=True)
        await asyncio.sleep(0.2)
        porta = _porta(servidor)
        try:
            reader, writer = await asyncio.open_connection("127.0.0.1", porta)
            lidos = await ler_holding_registers(reader, writer, 1, 0, 4)
            parcial = await ler_holding_registers(reader, writer, 2, 2, 2)
            with pytest.raises(ModbusError) as exc:   # endereço fora da tabela
                await ler_holding_registers(reader, writer, 3, 100, 1)
            writer.close()
            return lidos, parcial, exc.value.codigo
        finally:
            await servidor.shutdown()

    lidos, parcial, codigo = asyncio.run(cenario())
    assert lidos == VALORES[:4]
    assert parcial == VALORES[2:4]
    assert codigo == 0x02


def test_cliente_pymodbus_le_do_meu_simulador():
    async def cenario():
        clp = CLPSimulado(seed=1, arquivo=None)
        clp.atualizar()
        servidor = await iniciar_servidor(clp, "127.0.0.1", 0)
        porta = servidor.sockets[0].getsockname()[1]
        cliente = AsyncModbusTcpClient("127.0.0.1", port=porta)
        await cliente.connect()
        try:
            kw = _kw_unit(cliente.read_holding_registers)
            ok = await cliente.read_holding_registers(0, count=5, **kw)
            erro = await cliente.read_holding_registers(100, count=1, **kw)
            return ok, erro, list(clp.registradores)
        finally:
            cliente.close()
            servidor.close()

    ok, erro, esperado = asyncio.run(cenario())
    assert not ok.isError() and list(ok.registers) == esperado
    assert erro.isError() and erro.exception_code == 0x02


def test_mapa_float32_input_registers_contra_servidor_pymodbus():
    """Mapa 'de CLP real': função 0x04, int16 com escala, float32 com palavras trocadas."""
    from mapa import carregar_mapa
    from monitor import Monitor, criar_detector
    from metricas import Avaliador

    mapa = carregar_mapa("mapas/exemplo_float32_input.json")
    esperado = {"temperatura": 23.4, "vibracao": 1.25, "estado": 2}
    regs = mapa.codificar(esperado)
    base, fim = 100, 121
    tabela = [regs.get(a, 0) for a in range(base, fim + 1)]

    async def cenario():
        servidor = _novo_servidor(input_=(base, tabela))
        await servidor.serve_forever(background=True)
        await asyncio.sleep(0.2)
        porta = _porta(servidor)
        try:
            mon = Monitor(criar_detector(mapa), Avaliador(), mapa=mapa, host="127.0.0.1",
                          porta=porta, silencioso=True)
            reader, writer = await asyncio.open_connection("127.0.0.1", porta)
            dados, _ = await mon._ler_ciclo(reader, writer)
            writer.close()
            return dados
        finally:
            await servidor.shutdown()

    dados = asyncio.run(cenario())
    assert dados["temperatura"] == pytest.approx(23.4, abs=0.05)
    assert dados["vibracao"] == pytest.approx(1.25)
    assert dados["estado"] == 2
