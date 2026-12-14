"""Constantes compartilhadas entre simulador, injetor, monitor e experimento."""

HOST = "localhost"
PORT = 5020
UNIT_ID = 1
ARQUIVO_ANOMALIA = "anomalia.txt"

# Mapa de registradores (holding registers, a partir do endereço 0)
NOMES = ("frequencia", "temperatura", "tempo_ciclo", "status")
UNIDADES = {"frequencia": "Hz", "temperatura": "°C", "tempo_ciclo": "ms", "status": ""}

# Registrador 4 existe SOMENTE na simulação: carrega o rótulo real (ground truth)
# da anomalia ativa, para que o monitor possa ser avaliado com métricas exatas.
# Um monitor "de produção" não lê esse registrador.
REG_ROTULO = 4
N_REGISTRADORES = 5

# tipo -> (descrição, {índice do registrador: valor forçado})
ANOMALIAS = {
    1: ("Sobrecarga de frequência (80 Hz)", {0: 80}),
    2: ("Superaquecimento (120 °C)", {1: 120}),
    3: ("Falha de ciclo (300 ms)", {2: 300}),
    4: ("Falha crítica (status=0)", {3: 0}),
    # Desvios sutis: servem para mostrar o limite de sensibilidade do método.
    5: ("Desvio sutil de frequência (53 Hz)", {0: 53}),
    6: ("Desvio sutil de temperatura (75 °C)", {1: 75}),
    7: ("Desvio sutil de tempo de ciclo (115 ms)", {2: 115}),
}
TIPOS_GROSSEIROS = (1, 2, 3, 4)
TIPOS_SUTIS = (5, 6, 7)
