"""Implementação mínima de Modbus TCP (funções 0x03 e 0x04 - leitura de registradores).

Corrige problemas da versão original:
  * enquadramento correto do fluxo TCP (lê o MBAP e depois exatamente `length-1` bytes);
  * respostas de exceção Modbus (função | 0x80) no servidor e no cliente;
  * validação de endereço, quantidade e protocol id;
  * conferência do transaction id na resposta;
  * leitura de Holding (0x03) e Input Registers (0x04), que muitos CLPs usam.
"""
from __future__ import annotations

import asyncio
import struct

FC_READ_HOLDING = 0x03
FC_READ_INPUT = 0x04
FUNCOES_LEITURA = (FC_READ_HOLDING, FC_READ_INPUT)
MAX_REGISTRADORES = 125  # limite da especificação para leitura de registradores

EXC_FUNCAO_ILEGAL = 0x01
EXC_ENDERECO_ILEGAL = 0x02
EXC_VALOR_ILEGAL = 0x03


class ModbusError(Exception):
    """O servidor respondeu com uma exceção Modbus."""

    def __init__(self, codigo: int):
        super().__init__(f"Exceção Modbus 0x{codigo:02X}")
        self.codigo = codigo


class ProtocolError(Exception):
    """Quadro malformado ou fora do protocolo."""


# ----------------------------------------------------------------- montagem
def montar_requisicao(transaction_id: int, inicio: int, quantidade: int, unit_id: int = 1,
                      funcao: int = FC_READ_HOLDING) -> bytes:
    pdu = struct.pack(">BHH", funcao, inicio, quantidade)
    mbap = struct.pack(">HHHB", transaction_id & 0xFFFF, 0, len(pdu) + 1, unit_id)
    return mbap + pdu


def montar_resposta(transaction_id: int, unit_id: int, valores: list[int],
                    funcao: int = FC_READ_HOLDING) -> bytes:
    pdu = struct.pack(">BB", funcao, len(valores) * 2)
    pdu += struct.pack(f">{len(valores)}H", *valores)
    return struct.pack(">HHHB", transaction_id, 0, len(pdu) + 1, unit_id) + pdu


def montar_excecao(transaction_id: int, unit_id: int, funcao: int, codigo: int) -> bytes:
    pdu = struct.pack(">BB", funcao | 0x80, codigo)
    return struct.pack(">HHHB", transaction_id, 0, len(pdu) + 1, unit_id) + pdu


# ------------------------------------------------------------------ leitura
async def ler_quadro(reader: asyncio.StreamReader) -> tuple[int, int, bytes]:
    """Lê um quadro Modbus TCP completo e devolve (transaction_id, unit_id, pdu).

    Levanta asyncio.IncompleteReadError se a conexão fechar no meio do quadro e
    ProtocolError se o cabeçalho for inválido.
    """
    mbap = await reader.readexactly(7)
    transaction_id, protocolo, tamanho, unit_id = struct.unpack(">HHHB", mbap)
    if protocolo != 0:
        raise ProtocolError(f"protocol id inválido: {protocolo}")
    if not 2 <= tamanho <= 254:
        raise ProtocolError(f"campo length inválido: {tamanho}")
    pdu = await reader.readexactly(tamanho - 1)
    return transaction_id, unit_id, pdu


def interpretar_resposta(pdu: bytes, quantidade: int, funcao: int = FC_READ_HOLDING) -> list[int]:
    codigo = pdu[0]
    if codigo & 0x80:
        raise ModbusError(pdu[1] if len(pdu) > 1 else 0)
    if codigo != funcao:
        raise ProtocolError(f"função inesperada na resposta: 0x{codigo:02X}")
    if len(pdu) < 2 or pdu[1] != len(pdu) - 2 or pdu[1] != quantidade * 2:
        raise ProtocolError("byte count inconsistente na resposta")
    return list(struct.unpack(f">{quantidade}H", pdu[2:]))


async def ler_registradores(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    transaction_id: int,
    inicio: int,
    quantidade: int,
    unit_id: int = 1,
    funcao: int = FC_READ_HOLDING,
    timeout: float = 2.0,
) -> list[int]:
    """Cliente: envia uma requisição 0x03/0x04 e devolve os registradores lidos."""
    writer.write(montar_requisicao(transaction_id, inicio, quantidade, unit_id, funcao))
    await writer.drain()
    tid, _, pdu = await asyncio.wait_for(ler_quadro(reader), timeout)
    if tid != (transaction_id & 0xFFFF):
        raise ProtocolError(f"transaction id divergente: enviado {transaction_id}, recebido {tid}")
    return interpretar_resposta(pdu, quantidade, funcao)


async def ler_holding_registers(reader, writer, transaction_id, inicio, quantidade,
                                unit_id: int = 1, timeout: float = 2.0) -> list[int]:
    return await ler_registradores(reader, writer, transaction_id, inicio, quantidade,
                                   unit_id, FC_READ_HOLDING, timeout)


# ----------------------------------------------------------------- servidor
def responder(transaction_id: int, unit_id: int, pdu: bytes, registradores: list[int]) -> bytes:
    """Servidor: gera a resposta (ou exceção) para uma requisição já enquadrada.

    No simulador, holding e input registers compartilham a mesma tabela.
    """
    funcao = pdu[0]
    if funcao not in FUNCOES_LEITURA:
        return montar_excecao(transaction_id, unit_id, funcao, EXC_FUNCAO_ILEGAL)
    if len(pdu) != 5:
        return montar_excecao(transaction_id, unit_id, funcao, EXC_VALOR_ILEGAL)
    inicio, quantidade = struct.unpack(">HH", pdu[1:5])
    if not 1 <= quantidade <= MAX_REGISTRADORES:
        return montar_excecao(transaction_id, unit_id, funcao, EXC_VALOR_ILEGAL)
    if inicio + quantidade > len(registradores):
        return montar_excecao(transaction_id, unit_id, funcao, EXC_ENDERECO_ILEGAL)
    return montar_resposta(transaction_id, unit_id, registradores[inicio:inicio + quantidade], funcao)
