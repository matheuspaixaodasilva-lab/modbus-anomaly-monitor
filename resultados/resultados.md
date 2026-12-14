| Ruído | Método | Persist. | Falsos pos. | Recall grosseiras | Recall sutis | Precisão | Latência detecção (mediana) | RTT p50 / p99 |
|---|---|---|---|---|---|---|---|---|
| uniforme | classico | 1 | 0.0% | 100.0% | 66.7% | 100.0% | 0.000 s | 0.176 / 0.317 ms |
| uniforme | classico | 2 | 0.0% | 93.4% | 62.1% | 100.0% | 0.011 s | 0.129 / 0.254 ms |
| uniforme | robusto | 1 | 0.0% | 100.0% | 33.6% | 100.0% | 0.000 s | 0.126 / 0.281 ms |
| uniforme | robusto | 2 | 0.0% | 93.3% | 62.2% | 100.0% | 0.011 s | 0.153 / 0.374 ms |
| gaussiano | classico | 1 | 1.1% | 100.0% | 66.5% | 97.8% | 0.000 s | 0.158 / 0.295 ms |
| gaussiano | classico | 2 | 0.0% | 93.3% | 62.2% | 100.0% | 0.011 s | 0.135 / 0.289 ms |
| gaussiano | robusto | 1 | 8.4% | 100.0% | 68.9% | 85.9% | 0.000 s | 0.155 / 0.307 ms |
| gaussiano | robusto | 2 | 0.2% | 93.3% | 62.2% | 99.5% | 0.011 s | 0.149 / 0.278 ms |
| realista | classico | 1 | 11.7% | 100.0% | 100.0% | 83.3% | 0.000 s | 0.130 / 0.308 ms |
| realista | classico | 2 | 5.0% | 95.0% | 93.8% | 91.7% | 0.011 s | 0.211 / 0.348 ms |
| realista | robusto | 1 | 23.2% | 100.0% | 100.0% | 71.6% | 0.000 s | 0.179 / 0.330 ms |
| realista | robusto | 2 | 12.5% | 95.3% | 94.2% | 81.7% | 0.011 s | 0.186 / 0.342 ms |

Recall por tipo de anomalia (persistência 1):

| Ruído | Método | [1] | [2] | [3] | [4] | [5] | [6] | [7] |
|---|---|---|---|---|---|---|---|---|
| uniforme | classico | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 100.0% | 100.0% |
| uniforme | robusto | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 0.0% | 100.0% |
| gaussiano | classico | 100.0% | 100.0% | 100.0% | 100.0% | 0.0% | 100.0% | 100.0% |
| gaussiano | robusto | 100.0% | 100.0% | 100.0% | 100.0% | 6.7% | 100.0% | 100.0% |
| realista | classico | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |
| realista | robusto | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% | 100.0% |

Parâmetros: k=3.0, aprendizado=100 amostras, 5 ciclos x 7 anomalias x 15 amostras, seed=42, atualização do CLP=5 ms, polling=10 ms.
