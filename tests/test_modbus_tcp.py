import asyncio
import struct

import pytest

from modbus_tcp import (ModbusError, ProtocolError, interpretar_resposta, ler_quadro,
                        montar_requisicao, montar_resposta, responder)

REGS = [50, 65, 100, 1, 0]


def _pdu(frame: bytes) -> bytes:
    return frame[7:]


def test_requisicao_tem_12_bytes_e_campos_corretos():
    frame = montar_requisicao(7, 0, 4, unit_id=1)
    assert len(frame) == 12
    tid, proto, length, unit, fc, inicio, qtd = struct.unpack(">HHHBBHH", frame)
    assert (tid, proto, length, unit, fc, inicio, qtd) == (7, 0, 6, 1, 3, 0, 4)


def test_transaction_id_faz_wrap_em_16_bits():
    assert struct.unpack(">H", montar_requisicao(65536 + 5, 0, 1)[:2])[0] == 5


def test_resposta_ida_e_volta():
    resp = responder(1, 1, _pdu(montar_requisicao(1, 0, 4)), REGS)
    assert interpretar_resposta(_pdu(resp), 4) == [50, 65, 100, 1]


def test_leitura_parcial_do_meio():
    resp = responder(1, 1, _pdu(montar_requisicao(1, 2, 2)), REGS)
    assert interpretar_resposta(_pdu(resp), 2) == [100, 1]


@pytest.mark.parametrize("inicio,qtd,codigo", [
    (3, 5, 0x02),     # passa do fim da tabela
    (100, 1, 0x02),   # endereço inexistente
    (0, 0, 0x03),     # quantidade zero
    (0, 126, 0x03),   # acima do limite da especificação
])
def test_excecoes_de_endereco_e_valor(inicio, qtd, codigo):
    resp = responder(1, 1, _pdu(montar_requisicao(1, inicio, qtd)), REGS)
    with pytest.raises(ModbusError) as e:
        interpretar_resposta(_pdu(resp), max(qtd, 1))
    assert e.value.codigo == codigo


def test_funcao_nao_suportada_gera_excecao_01():
    resp = responder(1, 1, bytes([0x06, 0, 0, 0, 1]), REGS)
    with pytest.raises(ModbusError) as e:
        interpretar_resposta(_pdu(resp), 1)
    assert e.value.codigo == 0x01


def test_byte_count_inconsistente_e_rejeitado():
    resp = montar_resposta(1, 1, [1, 2, 3])
    with pytest.raises(ProtocolError):
        interpretar_resposta(_pdu(resp), 4)


def test_ler_quadro_remonta_dados_fragmentados():
    async def cenario():
        reader = asyncio.StreamReader()
        frame = montar_resposta(9, 1, [1, 2, 3, 4])
        for i in range(0, len(frame), 3):  # entrega de 3 em 3 bytes
            reader.feed_data(frame[i:i + 3])
            await asyncio.sleep(0)
        return await ler_quadro(reader)

    tid, unit, pdu = asyncio.run(cenario())
    assert (tid, unit) == (9, 1)
    assert interpretar_resposta(pdu, 4) == [1, 2, 3, 4]


def test_ler_quadro_separa_duas_mensagens_coladas():
    async def cenario():
        reader = asyncio.StreamReader()
        reader.feed_data(montar_resposta(1, 1, [10]) + montar_resposta(2, 1, [20]))
        a = await ler_quadro(reader)
        b = await ler_quadro(reader)
        return a, b

    (t1, _, p1), (t2, _, p2) = asyncio.run(cenario())
    assert (t1, t2) == (1, 2)
    assert interpretar_resposta(p1, 1) == [10] and interpretar_resposta(p2, 1) == [20]


def test_protocol_id_invalido():
    async def cenario():
        reader = asyncio.StreamReader()
        reader.feed_data(struct.pack(">HHHB", 1, 99, 2, 1) + b"\x03")
        await ler_quadro(reader)

    with pytest.raises(ProtocolError):
        asyncio.run(cenario())
