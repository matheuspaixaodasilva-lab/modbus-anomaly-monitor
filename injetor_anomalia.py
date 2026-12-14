"""Injetor de anomalias: escreve (ou remove) o arquivo lido pelo simulador.

Uso interativo:    python injetor_anomalia.py
Uso direto:        python injetor_anomalia.py 2      # ativa anomalia 2
                   python injetor_anomalia.py 0      # remove anomalia
"""
from __future__ import annotations

import os
import sys

from config import ANOMALIAS, ARQUIVO_ANOMALIA


def ativar(tipo: int, caminho: str = ARQUIVO_ANOMALIA) -> None:
    """Escrita atômica: o simulador nunca lê um arquivo pela metade."""
    if tipo not in ANOMALIAS:
        raise ValueError(f"tipo inválido: {tipo}")
    tmp = caminho + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(str(tipo))
    os.replace(tmp, caminho)


def remover(caminho: str = ARQUIVO_ANOMALIA) -> None:
    try:
        os.remove(caminho)
    except FileNotFoundError:
        pass


def aplicar(tipo: int, caminho: str = ARQUIVO_ANOMALIA) -> None:
    if tipo == 0:
        remover(caminho)
        print("[INJETOR] Sistema voltou ao normal.")
    else:
        ativar(tipo, caminho)
        print(f"[INJETOR] Anomalia {tipo} ativada: {ANOMALIAS[tipo][0]}")
        print("[INJETOR] Execute com 0 para remover.")


def pedir_tipo() -> int:
    print("Escolha o tipo de anomalia:")
    for tipo, (descricao, _) in ANOMALIAS.items():
        print(f"{tipo} - {descricao}")
    print("0 - Remover anomalia (voltar ao normal)")
    while True:
        try:
            tipo = int(input("Digite o número: "))
        except ValueError:
            print("Entrada inválida: digite um número.")
            continue
        except EOFError:
            sys.exit(1)
        if tipo == 0 or tipo in ANOMALIAS:
            return tipo
        print(f"Opção inexistente. Use 0 ou {min(ANOMALIAS)}–{max(ANOMALIAS)}.")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        try:
            escolhido = int(sys.argv[1])
            if escolhido != 0 and escolhido not in ANOMALIAS:
                raise ValueError
        except ValueError:
            sys.exit(f"Uso: python {sys.argv[0]} [0-{max(ANOMALIAS)}]")
    else:
        escolhido = pedir_tipo()
    aplicar(escolhido)
