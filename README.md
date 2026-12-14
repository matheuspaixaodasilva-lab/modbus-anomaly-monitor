# Monitor de anomalias em Modbus TCP

Simulador de CLP com servidor **Modbus TCP**, injetor de falhas e um monitor que aprende o comportamento normal do equipamento e detecta anomalias por **limiares estatísticos adaptativos**. Inclui um experimento reprodutível que mede detecção, falsos positivos e latência contra o rótulo real de cada amostra, e um teste de compatibilidade com o **OpenPLC Runtime v4**.

> **Escopo, sem rodeios:** é um projeto em Python (asyncio), validado em **simulação** e contra o **OpenPLC Runtime v4** em Docker. Não é um sistema embarcado e **não foi validado em CLP físico**. Os números abaixo mostram o comportamento do método *nesses cenários sintéticos*, e não devem ser lidos como desempenho em campo.

## Contexto e a dificuldade central

Este projeto nasceu na faculdade (Engenharia da Computação) como um simulador de CLP com detecção de anomalias em Modbus TCP. A parte difícil não foi o detector: foi **testar de forma minimamente parecida com o real sem ter um CLP**. A progressão de ambientes foi:

1. **Simulador próprio em Python**: controla tudo e dá rótulo real de cada amostra, mas eu escrevo o servidor *e* o cliente, então os dois podem estar errados do mesmo jeito.
2. **Teste contra implementação independente** (`pymodbus`) nos dois sentidos, para validar o protocolo.
3. **OpenPLC Runtime v4 em Docker**: um runtime de CLP de terceiros, com programa em Structured Text. Achei problemas que o simulador nunca mostraria (descoberta que não atravessa o NAT do Docker, variáveis sem endereço enviando zeros, o watchdog do runtime parando o PLC).
4. **ESP32** (virtual no Wokwi ou placa real): próximo degrau, firmware embarcado. Código pronto em [`esp32/`](esp32/), ainda não executado.
5. **CLP físico ou dados de bancada**: não tive acesso. É o que falta para qualquer afirmação sobre campo.

Cada degrau mudou o resultado: com sinal limitado e estacionário (OpenPLC) o detector não gerou nenhum alarme em 8 h; com ruído autocorrelacionado (o caso mais realista) gerou ≈ 96 episódios de falso alarme por hora. Ver "Coleta longa" abaixo.

![Arquitetura](docs/img/arquitetura.png)

## Componentes

| Arquivo | Papel |
|---|---|
| `simulador_clp.py` | Servidor Modbus TCP (função 0x03) com 3 modelos de ruído: `uniforme`, `gaussiano`, `realista` (autocorrelação, deriva e cauda pesada) |
| `injetor_anomalia.py` | Ativa/remove anomalias (menu ou `python injetor_anomalia.py 2`) |
| `monitor.py` | Cliente Modbus + aprendizado + detecção + relatório; reconecta sozinho; `--mapa` aponta para qualquer CLP |
| `mapa.py` + `mapas/*.json` | Mapa de registradores configurável: endereço, tipo (int16/uint32/float32), escala, ordem das palavras, função 0x03/0x04. Inclui `mapas/openplc.json` |
| `analisar_log.py` | Taxa de alarmes por hora a partir do CSV do monitor (baseline) |
| `detector.py` | Lógica de detecção (μ ± kσ clássico ou mediana ± k·MAD robusto, persistência opcional) |
| `metricas.py` | Matriz de confusão, recall, taxa de FP, precisão, latência de detecção e RTT |
| `modbus_tcp.py` | Protocolo: enquadramento TCP, exceções Modbus, validações |
| `experimento.py` | Roda 12 cenários e gera `resultados/` |
| `esp32/` | Sketch Arduino (ESP32 como escravo Modbus) e projeto Wokwi; ainda não executado |
| `openplc/` e `scripts/` | Programa ST do teste com o OpenPLC e script de baseline longo (Windows) |

## Como rodar

```bash
pip install -r requirements.txt

# 3 terminais
python simulador_clp.py --ruido realista
python monitor.py --avaliar          # --avaliar lê o rótulo real (registrador 4, só existe na simulação)
python injetor_anomalia.py           # escolha 1-7; 0 remove

# testes e experimento
pytest
python experimento.py --grafico      # ~3 min; --rapido para uma checagem de 1 min
```

Anomalias: 1–4 são grosseiras (80 Hz, 120 °C, ciclo de 300 ms, status=0); 5–7 são **desvios sutis** (53 Hz, 75 °C, 115 ms), incluídos justamente para mostrar o limite do método.

## Usando com outro servidor Modbus (ou um CLP)

Edite um arquivo de mapa (veja `mapas/exemplo_float32_input.json` e `mapas/openplc.json`) e rode:

```bash
python monitor.py --host 192.168.0.10 --mapa mapas/meu_clp.json --aprendizado 600 --csv coleta.csv
python analisar_log.py coleta.csv
```

O monitor é somente leitura. Passo a passo da instalação ao teste em bancada: **[GUIA.md](GUIA.md)**.

## Como funciona

1. **Aprendizado:** N amostras normais. Para cada variável contínua calcula-se centro e dispersão; a faixa aceita é `centro ± 3·dispersão`.
2. **Variáveis discretas** (como `status`): qualquer valor nunca visto no aprendizado é anomalia.
3. **Piso de σ:** os registradores são inteiros, então σ≈0 geraria faixa degenerada.
4. **Persistência (opcional):** alarma só após N amostras consecutivas fora da faixa, reduzindo falsos positivos ao custo de N−1 amostras de latência.

## Resultados em simulação

Experimento: 5 ciclos × 7 anomalias × 15 amostras cada, separados por trechos normais, `seed=42`, aprendizado com 100 amostras, 1 execução por cenário. Ground truth exato via registrador 4. "Falsos positivos" = FP / amostras **normais**.

| Ruído | Método | Persist. | Falsos pos. | Recall grosseiras | Recall sutis | Precisão |
|---|---|---|---|---|---|---|
| uniforme | clássico | 1 | 0,0% | 100% | 66,7% | 100% |
| uniforme | robusto | 1 | 0,0% | 100% | 33,6% | 100% |
| gaussiano | clássico | 1 | 1,1% | 100% | 66,5% | 97,8% |
| gaussiano | robusto | 1 | 8,4% | 100% | 68,9% | 85,9% |
| realista | clássico | 1 | 11,7% | 100% | 100%* | 83,3% |
| realista | robusto | 1 | 23,2% | 100% | 100%* | 71,6% |
| realista | clássico | 2 | 5,0% | 95,0% | 93,8% | 91,7% |
| realista | robusto | 2 | 12,5% | 95,3% | 94,2% | 81,7% |

Tabela completa (12 cenários, recall por tipo) em [`resultados/resultados.md`](resultados/resultados.md) e `resultados.csv`.

![Resultados](resultados/grafico.png)

**O que os dados mostram**

- **Anomalias grosseiras são detectadas em ~100% dos casos** em qualquer ruído, o que é esperado: ficam muito além de 3σ.
- **O resultado "0% de falsos positivos" só aparece com ruído uniforme limitado.** Com ruído gaussiano surgem ~1%; com ruído realista (autocorrelação + cauda pesada), 12%. A hipótese gaussiana de μ ± 3σ não se sustenta em tempo de ciclo com jitter.
- **Desvios sutis escapam:** o desvio de 53 Hz (≈3σ) não é detectado com ruído uniforme/gaussiano.
- ***** No ruído realista o recall sutil de 100% **não é mérito**: a deriva lenta de temperatura e os picos de ciclo extrapolam os limites aprendidos com apenas 100 amostras, então o detector alarma o tempo todo (por isso a precisão cai). Janela curta subestima a variância de séries autocorrelacionadas.
- **O método "robusto" não é melhor aqui:** com distribuição assimétrica, a MAD subestima a cauda direita e piora os falsos positivos.
- **Persistência 2** corta os falsos positivos pela metade ou mais, ao custo de ~1 amostra de latência e ~5 p.p. de recall.

**Latência (leia com cuidado)**

- *RTT Modbus* (requisição→resposta, loopback): mediana ≈ 0,13–0,21 ms, p99 ≈ 0,3–0,5 ms. Em rede real e em hardware embarcado será maior e com mais jitter.
- *Latência de detecção*: o detector decide na mesma amostra (persistência 1), então na prática ela é limitada pelo **intervalo de polling** (10 ms no experimento, 1 s no modo interativo).
- O processamento do detector em si leva microssegundos no PC. Não é uma medida de ESP32 ou de CLP.

## Teste com o OpenPLC Runtime v4

O monitor foi apontado para o **OpenPLC Runtime v4** (Docker), um runtime de CLP de código aberto que não foi escrito por mim, com um programa ST que gera temperatura e vibração com ruído e as expõe em holding registers (`%QW0..2`).

| Item | Resultado |
|---|---|
| Leitura com cliente independente (`pymodbus`) e com o monitor, usando `mapas/openplc.json` | funcionou; escala e tipos corretos |
| Anomalia injetada (+30 °C na temperatura) | detectada; o alarme cessou ao restaurar o programa |
| Alarmes fora da anomalia | nenhum, segundo a análise do CSV |
| Leituras monitoradas / alarmes | 879 / 61 (incluem a anomalia e as janelas de reinício do runtime) |
| RTT Modbus (via Docker) | média 2,5 ms · p99 4,4 ms |

**Isto prova compatibilidade de protocolo e de mapeamento, não desempenho em CLP real.** O sinal é sintético e o primeiro teste foi curto (~14 min); sem rótulo real não há recall nem taxa de falsos positivos. Depois disso houve uma coleta de **8,09 h sem alarmes e sem lacunas** (ver abaixo). Passo a passo, problemas encontrados e como foram resolvidos: **[docs/OPENPLC.md](docs/OPENPLC.md)**. O procedimento para um baseline de horas: [docs/BASELINE_LONGO.md](docs/BASELINE_LONGO.md).

## Coleta longa (8 h, sem anomalias injetadas)

| Cenário | Duração | Leituras | Alarmes (todos falsos) | Episódios/h |
|---|---|---|---|---|
| OpenPLC v4 (Docker), sinal sintético estacionário | 8,09 h | 28 800 | **0** | 0 |
| Simulador, `--ruido realista` (autocorrelacionado) | 8,08 h | 28 896 | 1 726 (**5,97 %**) | **≈ 96** |

Dois resultados, os dois honestos: o método é estável por 8 h contra um servidor de terceiros e não alarma num sinal estacionário limitado; **mas** com ruído autocorrelacionado (o caso mais próximo de processo real) o detector com limiares aprendidos gera cerca de 96 episódios de falso alarme por hora. A hipótese é janela de aprendizado curta frente à memória do sinal (limites apertados demais); ainda não testada. ![OpenPLC 8 h](docs/img/baseline_openplc_8h.png)

![Simulador 8 h](docs/img/baseline_simulador_8h.png)

Detalhes, limitações e problemas nos dados: [docs/BASELINE_LONGO.md](docs/BASELINE_LONGO.md).

## Documentação

- [docs/DOCUMENTACAO_TECNICA.md](docs/DOCUMENTACAO_TECNICA.md): arquitetura, protocolo, detector, métricas, validação, problemas encontrados, limitações e uso de IA.
- [docs/OPENPLC.md](docs/OPENPLC.md): teste com o OpenPLC Runtime v4.
- [docs/BASELINE_LONGO.md](docs/BASELINE_LONGO.md): baseline de várias horas.
- [GUIA.md](GUIA.md): da instalação ao teste em bancada.

## O que foi corrigido em relação à primeira versão

- **Corrida arquivo:** o simulador lia `anomalia.txt` enquanto o injetor escrevia; arquivo vazio derrubava o servidor inteiro (`int('')`). Agora a escrita é atômica e a leitura tolera arquivo inválido.
- **Anomalias inexistentes** (tipo 7 etc.) deixavam os registradores "congelados"; agora há validação.
- **Protocolo Modbus:** o enquadramento assumia 1 `read()` = 1 mensagem; agora lê o cabeçalho MBAP e exatamente `length-1` bytes. Adicionadas exceções Modbus, validação de endereço/quantidade e conferência do transaction id (que antes estourava `struct.error` após 65.535 leituras).
- **Métricas:** `falsos_positivos` nunca era incrementado e "taxa de detecção" era `alarmes/total`. Agora há rótulo real, matriz de confusão e latência por episódio.
- **Detector:** `status` com σ=0 virou tratamento discreto; piso de σ; aprendizado contaminado por anomalia gera aviso.
- **Monitor:** reconexão automática, relatório garantido ao sair (também em queda de conexão), log CSV opcional.
- **Testes automatizados** (61): protocolo, detector, métricas, mapa e integração ponta a ponta, mais compatibilidade com o `pymodbus` (implementação independente) nos dois sentidos: meu cliente lê de um servidor pymodbus, e um cliente pymodbus lê do meu simulador, inclusive com exceção de endereço inválido.

## Limitações conhecidas

- Simulação em loopback (e Docker local no teste com OpenPLC), sem perda, reordenação ou atraso real de rede.
- Os modelos de ruído e o programa do OpenPLC são hipóteses do autor, não dados de um CLP real.
- Uma execução por cenário, uma seed; os resultados variam um pouco entre execuções por causa do agendamento do asyncio.
- Sem comparação com limites fixos de engenharia (o *baseline* de mercado). A coleta longa mostrou ~6 % de falsos positivos com ruído autocorrelacionado; o detector ainda não trata deriva lenta.
- O runtime do OpenPLC parou duas vezes por watchdog de scan em Docker/Windows (causa não identificada; ver [docs/OPENPLC.md](docs/OPENPLC.md)).
- Detector univariado por registrador; não captura correlação entre variáveis.
- Apenas leitura (funções 0x03 e 0x04); não cobre escritas, nem ataques de rede.

## Próximos passos

- Reduzir os falsos positivos do cenário autocorrelacionado (aprendizado maior, re-aprendizado em janela deslizante, EWMA/CUSUM) e medir o efeito com a mesma coleta de 8 h.
- Repetir a coleta longa do OpenPLC com anomalias injetadas e rótulo real.
- Capturar dados de um CLP/bancada real e comparar com limites fixos de engenharia.
- Repetir com várias seeds e intervalos de confiança; comparar com EWMA/CUSUM e janela deslizante com re-aprendizado.

## Autoria e licença

Código original e validação no ambiente por Matheus Paixão da Silva. A reestruturação do código, dos testes e dos guias foi feita com apoio de IA (Claude); detalhes em [docs/DOCUMENTACAO_TECNICA.md](docs/DOCUMENTACAO_TECNICA.md#13-autoria-e-uso-de-ia). Licença [MIT](LICENSE).
