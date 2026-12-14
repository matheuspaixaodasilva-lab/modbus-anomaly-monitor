"""Mapa de registradores configurável (JSON): permite apontar o monitor para qualquer CLP.

Cada variável declara endereço (base 0, como vai no quadro Modbus), tipo, escala e offset:
    valor_engenharia = valor_bruto * escala + offset

Tipos: uint16, int16, uint32, int32, float32 (32 bits ocupam 2 registradores).
`ordem_palavras`: "alta_primeiro" (big-endian de palavras, o mais comum) ou
"baixa_primeiro" (palavras trocadas, comum em alguns fabricantes). Dentro de cada
registrador a ordem de bytes é sempre big-endian, como manda o Modbus.

Categorias: "continua" (limiar μ ± kσ), "discreta" (valor nunca visto = anomalia) e
"rotulo" (só existe em simulação; lido apenas com --avaliar).
"""
from __future__ import annotations

import json
import struct
from dataclasses import dataclass, field

from config import NOMES, REG_ROTULO, UNIDADES, UNIT_ID
from modbus_tcp import MAX_REGISTRADORES

TIPOS = {"uint16": (1, ">H"), "int16": (1, ">h"), "uint32": (2, ">I"),
         "int32": (2, ">i"), "float32": (2, ">f")}
CATEGORIAS = ("continua", "discreta", "rotulo")
FUNCOES = {"holding": 0x03, "input": 0x04}
ORDENS = ("alta_primeiro", "baixa_primeiro")
LACUNA_MAXIMA = 10  # registradores "vazios" tolerados para juntar duas variáveis numa só leitura
CHAVES_VARIAVEL = {"nome", "endereco", "tipo", "escala", "offset", "unidade", "categoria", "sigma_min"}
CHAVES_MAPA = {"unit_id", "funcao", "ordem_palavras", "variaveis"}


class MapaInvalido(ValueError):
    pass


@dataclass(frozen=True)
class Variavel:
    nome: str
    endereco: int
    tipo: str = "uint16"
    escala: float = 1.0
    offset: float = 0.0
    unidade: str = ""
    categoria: str = "continua"
    sigma_min: float | None = None

    @property
    def largura(self) -> int:
        return TIPOS[self.tipo][0]

    @property
    def sigma_minimo(self) -> float:
        """Piso de σ: meia unidade de resolução (inteiros) ou 1e-3 (float, ajustável)."""
        if self.sigma_min is not None:
            return self.sigma_min
        return 1e-3 if self.tipo == "float32" else 0.5 * abs(self.escala)


@dataclass
class Mapa:
    variaveis: list[Variavel]
    unit_id: int = UNIT_ID
    funcao: str = "holding"
    ordem_palavras: str = "alta_primeiro"
    _validado: bool = field(default=False, repr=False)

    def __post_init__(self) -> None:
        if self.funcao not in FUNCOES:
            raise MapaInvalido(f"funcao deve ser uma de {list(FUNCOES)}")
        if self.ordem_palavras not in ORDENS:
            raise MapaInvalido(f"ordem_palavras deve ser uma de {list(ORDENS)}")
        if not 0 <= self.unit_id <= 255:
            raise MapaInvalido("unit_id deve estar entre 0 e 255")
        nomes, ocupados = set(), {}
        for v in self.variaveis:
            if v.nome in nomes:
                raise MapaInvalido(f"nome repetido: {v.nome}")
            nomes.add(v.nome)
            if v.tipo not in TIPOS:
                raise MapaInvalido(f"{v.nome}: tipo '{v.tipo}' inválido (use {list(TIPOS)})")
            if v.categoria not in CATEGORIAS:
                raise MapaInvalido(f"{v.nome}: categoria '{v.categoria}' inválida (use {list(CATEGORIAS)})")
            if not 0 <= v.endereco <= 65535 - v.largura + 1:
                raise MapaInvalido(f"{v.nome}: endereço fora de 0..65535")
            if v.categoria == "discreta" and v.tipo == "float32":
                raise MapaInvalido(f"{v.nome}: variável discreta não pode ser float32")
            for a in range(v.endereco, v.endereco + v.largura):
                if a in ocupados:
                    raise MapaInvalido(f"{v.nome} sobrepõe {ocupados[a]} no endereço {a}")
                ocupados[a] = v.nome
        if sum(v.categoria == "rotulo" for v in self.variaveis) > 1:
            raise MapaInvalido("no máximo uma variável de categoria 'rotulo'")
        if not self.continuas and not self.discretas:
            raise MapaInvalido("o mapa precisa de ao menos uma variável monitorada")

    # ---------------------------------------------------------------- consultas
    @property
    def continuas(self) -> list[Variavel]:
        return [v for v in self.variaveis if v.categoria == "continua"]

    @property
    def discretas(self) -> list[Variavel]:
        return [v for v in self.variaveis if v.categoria == "discreta"]

    @property
    def rotulo(self) -> Variavel | None:
        return next((v for v in self.variaveis if v.categoria == "rotulo"), None)

    @property
    def codigo_funcao(self) -> int:
        return FUNCOES[self.funcao]

    def blocos(self, incluir_rotulo: bool = False) -> list[tuple[int, int, list[Variavel]]]:
        """Agrupa variáveis próximas em leituras contíguas: [(inicio, quantidade, variaveis)]."""
        vs = sorted((v for v in self.variaveis if incluir_rotulo or v.categoria != "rotulo"),
                    key=lambda v: v.endereco)
        blocos: list[tuple[int, int, list[Variavel]]] = []
        for v in vs:
            if blocos:
                inicio, qtd, lista = blocos[-1]
                fim = inicio + qtd
                novo_fim = max(fim, v.endereco + v.largura)
                if v.endereco - fim <= LACUNA_MAXIMA and novo_fim - inicio <= MAX_REGISTRADORES:
                    blocos[-1] = (inicio, novo_fim - inicio, lista + [v])
                    continue
            blocos.append((v.endereco, v.largura, [v]))
        return blocos

    # ---------------------------------------------------------------- decodificação
    def decodificar(self, inicio: int, registradores: list[int], variaveis: list[Variavel]) -> dict[str, float]:
        saida = {}
        for v in variaveis:
            i = v.endereco - inicio
            palavras = list(registradores[i:i + v.largura])
            if v.largura == 2 and self.ordem_palavras == "baixa_primeiro":
                palavras.reverse()
            bruto = struct.unpack(TIPOS[v.tipo][1], struct.pack(">" + "H" * v.largura, *palavras))[0]
            if v.categoria in ("discreta", "rotulo"):
                saida[v.nome] = int(bruto)
            else:
                saida[v.nome] = bruto * v.escala + v.offset
        return saida

    def codificar(self, valores: dict[str, float]) -> dict[int, int]:
        """Inverso de decodificar (útil em testes): devolve {endereço: registrador}."""
        regs = {}
        for v in self.variaveis:
            if v.nome not in valores:
                continue
            bruto = valores[v.nome]
            if v.categoria == "continua":
                bruto = (bruto - v.offset) / v.escala
            if v.tipo != "float32":
                bruto = int(round(bruto))
            fmt = TIPOS[v.tipo][1]
            palavras = list(struct.unpack(">" + "H" * v.largura, struct.pack(fmt, bruto)))
            if v.largura == 2 and self.ordem_palavras == "baixa_primeiro":
                palavras.reverse()
            for k, p in enumerate(palavras):
                regs[v.endereco + k] = p
        return regs

    @classmethod
    def padrao(cls) -> "Mapa":
        """Layout do simulador: freq, temp, ciclo, status (uint16, 0-3) + rótulo no endereço 4."""
        vs = [Variavel(n, i, unidade=UNIDADES[n], categoria="discreta" if n == "status" else "continua")
              for i, n in enumerate(NOMES)]
        vs.append(Variavel("rotulo_real", REG_ROTULO, categoria="rotulo"))
        return cls(vs)


def carregar_mapa(caminho: str) -> Mapa:
    try:
        with open(caminho, encoding="utf-8") as f:
            dados = json.load(f)
    except json.JSONDecodeError as e:
        raise MapaInvalido(f"JSON inválido em {caminho}: {e}") from e
    if not isinstance(dados, dict) or "variaveis" not in dados:
        raise MapaInvalido("o JSON precisa ter a chave 'variaveis'")
    extras = set(dados) - CHAVES_MAPA - {"comentario"}
    if extras:
        raise MapaInvalido(f"chaves desconhecidas no mapa: {sorted(extras)}")
    variaveis = []
    for item in dados["variaveis"]:
        extras = set(item) - CHAVES_VARIAVEL
        if extras:
            raise MapaInvalido(f"chaves desconhecidas em {item.get('nome', '?')}: {sorted(extras)}")
        if "nome" not in item or "endereco" not in item:
            raise MapaInvalido("toda variável precisa de 'nome' e 'endereco'")
        variaveis.append(Variavel(**item))
    return Mapa(variaveis, **{k: dados[k] for k in ("unit_id", "funcao", "ordem_palavras") if k in dados})
