# Documentação técnica

Este documento explica **como o projeto funciona por dentro, por que cada decisão foi tomada, o que deu errado e o que foi (e não foi) validado**. O [README](../README.md) é a porta de entrada; aqui está o detalhe.

## Sumário

1. [Escopo](#1-escopo)
2. [Arquitetura](#2-arquitetura)
3. [Módulos](#3-módulos)
4. [Protocolo Modbus TCP](#4-protocolo-modbus-tcp)
5. [Mapa de registradores](#5-mapa-de-registradores)
6. [Detector de anomalias](#6-detector-de-anomalias)
7. [Métricas](#7-métricas)
8. [Simulador e injetor](#8-simulador-e-injetor)
9. [Como foi validado](#9-como-foi-validado)
10. [Testes automatizados](#10-testes-automatizados)
11. [Problemas encontrados e correções](#11-problemas-encontrados-e-correções)
12. [Limitações e ameaças à validade](#12-limitações-e-ameaças-à-validade)
13. [Autoria e uso de IA](#13-autoria-e-uso-de-ia)
14. [Glossário](#14-glossário)

---

## 1. Escopo

O projeto lê registradores de um servidor **Modbus TCP**, aprende o comportamento normal dessas variáveis e sinaliza valores fora da faixa aprendida. Foi construído e testado:

- contra um **simulador de CLP** próprio, com rótulo real de cada amostra (permite medir recall, falsos positivos, precisão e latência de forma exata);
- contra o **`pymodbus`**, uma implementação independente do protocolo, nos dois sentidos;
- contra o **OpenPLC Runtime v4**, um runtime de CLP de código aberto (ver [OPENPLC.md](OPENPLC.md));
- com o cliente `mbpoll`, em um ambiente Ubuntu/WSL2 (ver seção 11).

**Não** foi testado em CLP físico, e todos os sinais vêm de modelos escritos pelo autor. Os números descrevem o comportamento do método nesses cenários.

## 2. Arquitetura

```mermaid
flowchart LR
    I[injetor_anomalia.py] -- "anomalia.txt" --> S[simulador_clp.py<br/>servidor Modbus TCP]
    S <-->|Modbus TCP<br/>0x03 / 0x04| M[monitor.py]
    O[OpenPLC Runtime v4<br/>ou outro servidor] <-->|Modbus TCP| M
    M --> D[detector.py<br/>limiares adaptativos]
    M --> A[metricas.py<br/>avaliador]
    M --> C[(CSV)]
    C --> L[analisar_log.py]
    E[experimento.py] -. roda 12 cenários .-> S
    E -.-> M
```

Fluxo do monitor, em ordem:

1. Abre uma conexão TCP com o servidor Modbus (reconecta sozinho se cair).
2. A cada intervalo, lê os registradores definidos no mapa, em blocos contíguos.
3. **Fase de aprendizado:** acumula N amostras e calcula, por variável, o centro e a dispersão.
4. **Monitoramento:** compara cada nova amostra com a faixa aprendida e alarma se sair dela.
5. Opcionalmente grava cada leitura em CSV; ao sair (Ctrl+C ou `--max-amostras`) imprime o relatório.

O monitor é **somente leitura**: nunca escreve nada no CLP.

## 3. Módulos

| Arquivo | Responsabilidade |
|---|---|
| `config.py` | Constantes compartilhadas: porta 5020, unit id, nomes e unidades das variáveis, tabela de anomalias do simulador |
| `modbus_tcp.py` | Protocolo: montagem e leitura de quadros, exceções, validações. Funções 0x03 e 0x04 |
| `simulador_clp.py` | Servidor Modbus TCP com 3 modelos de ruído e injeção de anomalias |
| `injetor_anomalia.py` | Escreve o tipo de anomalia ativo em `anomalia.txt` (escrita atômica) |
| `mapa.py` | Mapa de registradores em JSON: endereço, tipo, escala, ordem de palavras, função |
| `detector.py` | Regra de detecção: μ ± kσ ou mediana ± k·MAD; variáveis discretas; persistência |
| `metricas.py` | Matriz de confusão, recall, taxa de falsos positivos, precisão, latência |
| `monitor.py` | Cliente + aprendizado + detecção + relatório + CSV + reconexão |
| `analisar_log.py` | Taxa de alarmes por hora e episódios a partir do CSV |
| `experimento.py` / `grafico.py` | Experimento reprodutível de 12 cenários e o gráfico |
| `mapas/*.json` | Mapas prontos: simulador, exemplo float32 em input registers e OpenPLC |
| `openplc/main_corpo.st` | Programa ST usado no teste com o OpenPLC |
| `scripts/baseline_windows.ps1` | Baseline longo no Windows (sem teste automatizado) |
| `tests/` | 61 testes |

## 4. Protocolo Modbus TCP

Implementação mínima, só das leituras de registradores (função `0x03` holding, `0x04` input). Um quadro Modbus TCP tem:

```
MBAP (7 bytes)                         PDU
+----------------+-------------+--------+---------+---------------------+
| transaction id | protocol id | length | unit id | função | dados ...  |
|     2 bytes    |  2 (= 0)    |   2    |    1    |   1    | n bytes    |
+----------------+-------------+--------+---------+---------------------+
```

- **Requisição de leitura:** MBAP (7) + função (1) + endereço inicial (2) + quantidade (2) = **12 bytes**.
- **Resposta:** MBAP + função + *byte count* + `quantidade × 2` bytes de dados.
- **Exceção:** função com o bit alto ligado (`função | 0x80`) + código. Implementados: `0x01` função ilegal, `0x02` endereço ilegal, `0x03` valor ilegal.
- `length` no MBAP conta o *unit id* + a PDU, então o cliente lê o cabeçalho e depois **exatamente `length − 1` bytes**. É isso que resolve o enquadramento no fluxo TCP, que não preserva limites de mensagem.
- O *transaction id* tem 16 bits e dá a volta (`& 0xFFFF`); a resposta é conferida contra o da requisição.
- Máximo de 125 registradores por leitura (limite da especificação).

## 5. Mapa de registradores

Cada variável monitorada é declarada em JSON. Exemplo real (`mapas/openplc.json`):

```json
{
  "unit_id": 1,
  "funcao": "holding",
  "variaveis": [
    {"nome": "temperatura", "endereco": 0, "tipo": "int16", "escala": 0.1, "unidade": "°C", "categoria": "continua"}
  ]
}
```

| Campo | Significado |
|---|---|
| `endereco` | Endereço **base 0**, como vai no quadro Modbus (`40001` costuma ser o endereço 0) |
| `tipo` | `uint16`, `int16`, `uint32`, `int32`, `float32` (32 bits ocupam 2 registradores) |
| `escala`, `offset` | `valor = bruto × escala + offset` |
| `ordem_palavras` | `alta_primeiro` (padrão) ou `baixa_primeiro`; só importa para 32 bits. Dentro de cada registrador, sempre big-endian |
| `funcao` | `holding` (0x03) ou `input` (0x04) |
| `categoria` | `continua` (limiar), `discreta` (valor nunca visto = anomalia) ou `rotulo` (só na simulação) |
| `sigma_min` | Piso opcional do desvio; padrão: meia unidade de resolução (`0,5 × escala`) ou `1e-3` para float |

O carregador rejeita chaves desconhecidas, nomes repetidos, sobreposição de endereços, tipos e categorias inválidos, e mais de um rótulo. O monitor junta variáveis próximas em **blocos contíguos** (tolerando até 10 registradores de lacuna) para ler tudo em poucas requisições.

Não monitore contadores que só crescem nem timestamps: eles sempre sairão da faixa aprendida.

## 6. Detector de anomalias

**Aprendizado.** Com N amostras normais, para cada variável contínua:

- método `classico`: `centro = média`, `escala = desvio padrão`;
- método `robusto`: `centro = mediana`, `escala = 1,4826 × MAD` (o fator converte a MAD em estimativa de σ para dados gaussianos).

A faixa aceita é `centro ± k·escala` (padrão `k = 3`). A `escala` nunca fica abaixo de um **piso** (`sigma_min`): registradores são inteiros, então σ≈0 geraria uma faixa degenerada que alarmaria por qualquer variação de uma unidade.

**Variáveis discretas** (estados): o detector guarda o conjunto de valores vistos no aprendizado; qualquer valor fora do conjunto é anomalia. Antes, isso dependia de σ = 0, o que era frágil.

**Persistência (opcional).** Só alarma após `N` amostras consecutivas fora da faixa. Reduz falsos positivos ao custo de `N − 1` amostras de latência de detecção.

**Por que a faixa μ ± 3σ é limitada.** Ela assume distribuição aproximadamente gaussiana e amostras independentes. Em séries autocorrelacionadas, com deriva ou com cauda pesada (como o tempo de ciclo de um CLP com jitter), uma janela curta subestima a variância e o método gera falsos positivos. Isso aparece nos resultados: 0% com ruído uniforme, ~1% com gaussiano, ~12% com o ruído "realista" (ver README). O método `robusto` **não** foi melhor neste simulador.

## 7. Métricas

Calculadas contra o rótulo real (registrador 4, que só existe na simulação):

| Métrica | Definição |
|---|---|
| Recall (taxa de detecção) | VP / (VP + FN) |
| Taxa de falsos positivos | FP / (FP + VN), só sobre amostras **normais** |
| Precisão | VP / (VP + FP) |
| Latência de detecção | tempo entre a 1ª amostra anômala de um episódio e o 1º alarme nele |
| RTT Modbus | tempo requisição → resposta, sem o intervalo de polling |

Na versão original, a "taxa de detecção" era `alarmes / total de leituras` e o contador de falsos positivos nunca era incrementado; essas métricas não mediam o que o nome dizia.

Contra um CLP real (ou o OpenPLC) não há rótulo; o monitor então só conta alarmes e o `analisar_log.py` calcula alarmes e **episódios** por hora, que é o número que importa para quem opera.

## 8. Simulador e injetor

O simulador expõe 5 holding registers: frequência, temperatura, tempo de ciclo, status e o rótulo real. Há 3 modelos de ruído:

- `uniforme`: inteiros uniformes (o da versão original); "bem comportado" demais;
- `gaussiano`: amostras independentes normais;
- `realista`: frequência e temperatura autocorrelacionadas (AR(1), com deriva lenta na temperatura) e tempo de ciclo com cauda pesada (lognormal mais picos raros de jitter). Não é gaussiano.

Há 7 anomalias: 1 a 4 grosseiras (80 Hz, 120 °C, ciclo de 300 ms, status 0) e 5 a 7 **sutis** (53 Hz, 75 °C, 115 ms), incluídas de propósito para mostrar o limite de sensibilidade do método. O injetor escreve o tipo em `anomalia.txt` por arquivo temporário e troca atômica; o simulador trata arquivo ausente, vazio ou inválido como "normal".

O experimento (`experimento.py`) roda 12 cenários (3 ruídos × 2 métodos × 2 persistências) com 5 ciclos × 7 anomalias × 15 amostras separadas por trechos normais, `seed = 42` e aprendizado de 100 amostras. Gera `resultados/resultados.md`, `.csv` e o gráfico.

## 9. Como foi validado

| Validação | O que cobre | Onde |
|---|---|---|
| Testes unitários e de integração | protocolo, detector, métricas, mapa, ponta a ponta | `tests/` |
| `pymodbus`, meu cliente → servidor pymodbus | meu cliente fala o protocolo de verdade | `tests/test_compat_pymodbus.py` |
| `pymodbus`, cliente pymodbus → meu simulador | meu servidor responde ao protocolo de verdade, inclusive a exceção de endereço inválido | idem |
| Mapa float32 em input registers contra servidor pymodbus | tipos de 32 bits, ordem de palavras, função 0x04 | idem |
| `mbpoll` no Ubuntu/WSL2 | cliente de linha de comando independente contra o simulador | seção 11 |
| OpenPLC Runtime v4 em Docker | monitor e mapa contra um runtime de CLP de terceiros | [OPENPLC.md](OPENPLC.md) |

## 10. Testes automatizados

61 testes (`pytest`):

| Arquivo | Testes | O que verifica |
|---|---|---|
| `test_modbus_tcp.py` | 13 | requisição de 12 bytes, *wrap* do transaction id, exceções, `byte count` inconsistente, fragmentação e mensagens coladas, protocol id inválido |
| `test_detector.py` | 11 | exige treino, amostra normal, anomalias grosseiras, status constante, piso de σ, persistência, robustez a outlier, parâmetros inválidos |
| `test_mapa.py` | 21 | decodificação, 32 bits nas duas ordens de palavras, int16 negativo com escala, blocos, validações, JSON, mapas de exemplo |
| `test_mapa_openplc.py` | 4 | mapa do OpenPLC (endereços, bloco único, escala) e faixa do sinal do programa ST |
| `test_metricas.py` | 4 | matriz de confusão, latência por episódio, episódio não detectado, sem rótulo |
| `test_integracao.py` | 4 | ponta a ponta com rótulo, recuperação de servidor ausente e `--max-amostras`, injetor atômico, simulador com anomalia |
| `test_compat_pymodbus.py` | 3 | compatibilidade nos dois sentidos e float32 (pulados se o `pymodbus` não estiver instalado) |
| `test_analisar_log.py` | 1 | taxa de alarmes e episódios |

Verificado com `pymodbus` 3.13.1 e 3.16.3.

## 11. Problemas encontrados e correções

### 11.1 No código original

| Problema | Correção |
|---|---|
| O simulador lia `anomalia.txt` enquanto o injetor escrevia; arquivo vazio derrubava o servidor (`int('')`) | Escrita atômica no injetor; leitura tolerante a arquivo inválido |
| Tipo de anomalia inexistente deixava os registradores "congelados" | Validação do tipo |
| O parser assumia que 1 `read()` = 1 mensagem Modbus | Enquadramento correto: cabeçalho MBAP e `length − 1` bytes |
| `transaction_id` estourava (`struct.error`) após 65.535 leituras | Volta em 16 bits |
| Sem respostas de exceção Modbus | Exceções 0x01, 0x02 e 0x03 no servidor e no cliente |
| `falsos_positivos` nunca incrementado; "taxa de detecção" = alarmes / leituras | Rótulo real, matriz de confusão, latência por episódio |
| `status` com σ = 0 gerava limites frágeis | Tratamento discreto; piso de σ; aviso quando a anomalia contamina o aprendizado |
| Sem reconexão e sem relatório garantido | Reconexão automática; relatório ao sair, inclusive em queda de conexão; CSV opcional |

### 11.2 Ambiente de teste com `mbpoll` (Ubuntu / WSL2)

**Sintomas.** `Connection refused` em `127.0.0.1:5020` e `Connection timed out` em `172.23.0.1:5020` ao ler o simulador com o `mbpoll`; erros de caminho entre shells; `python` não encontrado no Ubuntu; `python.exe` dentro do WSL2 iniciava o simulador, mas a porta ficava invisível no `127.0.0.1` do Ubuntu.

**Causa raiz.** No modo de rede NAT padrão do WSL2, Windows e Ubuntu têm interfaces de loopback **isoladas**. O simulador rodando no Windows e o cliente no Ubuntu precisam atravessar a interface virtual entre host e convidado, o que gera bloqueio ou *timeout*.

**Solução.** Rodar tudo no **mesmo stack de rede** (Ubuntu/WSL2), com `python3` para o simulador e o `mbpoll` em `localhost`:

```bash
cd /mnt/c/Users/<usuario>/modbus-anomaly-monitor
python3 simulador_clp.py --silencioso &
ss -tln | grep 5020
mbpoll -m tcp -p 5020 -a 1 -t 4 -0 -r 0 -c 5 localhost
pkill -f simulador_clp.py        # encerra o simulador em segundo plano
```

Parâmetros do `mbpoll`: `-m tcp` (protocolo), `-p 5020` (porta), `-a 1` (unit id), `-t 4` (holding registers, função 0x03), `-0` (endereçamento base 0), `-r 0` (endereço inicial), `-c 5` (quantidade). O quinto registrador é o rótulo real da simulação.

Boa prática: executar simulador, monitor e `mbpoll` no mesmo ambiente.

### 11.3 OpenPLC Runtime v4

Quatro problemas e as soluções (busca de dispositivos por *broadcast*, leitura `[0, 0, 0]` com `0 located var(s)`, reconexões a cada envio, aviso de `scan overrun`) estão em [OPENPLC.md, seção 7](OPENPLC.md#7-problemas-encontrados-e-como-foram-resolvidos).

### 11.4 Compatibilidade com versões do `pymodbus`

Dois testes de compatibilidade falharam na versão 3.13.x porque usavam a API antiga de servidor do `pymodbus`. Os testes passaram a usar a API nova (`SimDevice` / `SimData`) e tratam o fato de o nome do parâmetro de unit id ter mudado entre versões (`device_id`, `slave`, `unit`). Passam em 3.13.1 e 3.16.3; o módulo é pulado em versões anteriores à 3.13.

## 12. Limitações e ameaças à validade

- **Sinais sintéticos.** Simulador e programa do OpenPLC foram escritos pelo autor. Os modelos de ruído são hipóteses; um CLP real pode se comportar de outro jeito.
- **Sem CLP físico.** Latência, jitter e comportamento sob carga real não foram medidos. O RTT medido é de loopback (0,2 ms no simulador) ou loopback via Docker (2,5 ms no OpenPLC); o tempo do detector é de um PC.
- **Uma execução por cenário e uma seed.** Os resultados variam um pouco entre execuções por causa do agendamento do `asyncio`. Não há intervalos de confiança.
- **Observação curta no OpenPLC.** Cerca de 14 minutos sem alarmes espúrios não estimam uma taxa de falsos positivos. O procedimento de baseline longo está em [BASELINE_LONGO.md](BASELINE_LONGO.md).
- **Sem comparação com limites fixos de engenharia.** É o *baseline* de mercado e o teste que diria se o método agrega algo. Em simulação, um limite fixo simples detecta as anomalias grosseiras tão bem quanto este detector.
- **Detector univariado.** Cada registrador é avaliado isoladamente; não há correlação entre variáveis.
- **Somente leitura.** Não cobre escritas Modbus nem ataques de rede; "detecção de anomalia" aqui é estatística de valores, não de tráfego.
- **Anomalias sutis escapam**, por desenho do método e do experimento.

## 13. Autoria e uso de IA

Os três scripts originais (simulador de CLP, monitor e injetor de anomalia) são do autor. A **reestruturação** (módulos de protocolo, detector, métricas e mapa, experimento reprodutível, testes e guias) foi feita com apoio de uma ferramenta de IA (Claude, da Anthropic). A execução, a depuração e a validação no ambiente real (WSL2, Docker, OpenPLC, Windows), assim como a decisão do que publicar e como descrever as limitações, foram conduzidas pelo autor. O código está nos testes: qualquer pessoa pode rodá-los e verificar o que está descrito aqui.

## 14. Glossário

- **CLP / PLC:** controlador lógico programável, o computador industrial que lê sensores e comanda máquinas.
- **Holding register / input register:** registradores de 16 bits do Modbus; os *holding* são de leitura e escrita (função 0x03), os *input* são só de leitura (função 0x04).
- **MBAP:** cabeçalho do Modbus TCP (transaction id, protocol id, length, unit id).
- **Unit id:** número do "escravo" Modbus; em gateways identifica o dispositivo por trás da porta.
- **σ (desvio padrão), MAD:** medidas de dispersão; a MAD (desvio absoluto mediano) é mais resistente a valores extremos.
- **RTT:** *round-trip time*; tempo entre o envio da requisição e a chegada da resposta.
- **Falso positivo / falso negativo:** alarme sem anomalia / anomalia sem alarme.
- **Episódio:** sequência contínua de amostras anômalas (ou em alarme). É a unidade que o operador percebe.
- **ST (Structured Text):** linguagem de programação textual de CLPs (IEC 61131-3).
