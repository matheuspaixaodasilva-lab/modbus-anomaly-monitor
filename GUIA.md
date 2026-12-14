# Guia passo a passo: da instalação ao teste em hardware real

Cada etapa diz **o que fazer**, **o resultado esperado** e **o que ela prova**. Faça na ordem; você pode parar em qualquer etapa e já ter algo publicável.

| Etapa | Tempo | O que prova |
|---|---|---|
| 1. Instalação e testes | 15 min | O projeto roda do zero na sua máquina |
| 2. Demo local (3 terminais) | 10 min | O fluxo completo funciona |
| 3. Experimento | 5 min | Os números do README são reproduzíveis |
| 4. Compatibilidade com Modbus de terceiros | 1–2 h | O protocolo não está "certo só contra si mesmo" |
| 5. Mapear um CLP real | 1–3 h | O monitor lê os valores certos (escala, tipo, endereço) |
| 6. Baseline em operação normal | 1–7 dias | Taxa real de falsos positivos |
| 7. Teste de falhas controlado | 1 dia | Detecção e latência em falhas reais |
| 8. Publicar | 1 h | Repositório, README e LinkedIn |

---

## Etapa 1 — Instalação e testes

Requisitos: Python 3.10 ou superior e Git.

**Windows (PowerShell)**
```powershell
python --version
git clone https://github.com/SEU_USUARIO/modbus-anomaly-monitor.git
cd modbus-anomaly-monitor
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest
```

**Linux / macOS**
```bash
python3 --version
git clone https://github.com/SEU_USUARIO/modbus-anomaly-monitor.git
cd modbus-anomaly-monitor
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest
```

Esperado: `61 passed`. Se o `pytest` falhar por falta de `pymodbus`, os testes de compatibilidade são pulados, e o restante passa.

> Se ainda não criou o repositório, extraia o zip em uma pasta e pule o `git clone`.

## Etapa 2 — Demo local com 3 terminais

Abra três terminais na pasta do projeto, com o ambiente virtual ativado.

```bash
# Terminal 1: o "CLP"
python simulador_clp.py --ruido realista

# Terminal 2: o monitor (espera 30 amostras de aprendizado, ~30 s)
python monitor.py --avaliar

# Terminal 3: só DEPOIS do "Monitoramento ativo" no terminal 2
python injetor_anomalia.py 2     # superaquecimento
python injetor_anomalia.py 0     # volta ao normal
```

Esperado: o terminal 2 mostra `⚠️ ANOMALIA DETECTADA: temperatura=120 ...` enquanto a anomalia estiver ativa. Pare o monitor com `Ctrl+C` para ver o relatório (matriz de confusão, latência).

**Erro comum:** injetar a anomalia *durante* o aprendizado. O monitor avisa que os limites ficaram contaminados; reinicie.

## Etapa 3 — Experimento reprodutível

```bash
python experimento.py --rapido      # ~1 min, só para conferir
python experimento.py --grafico     # ~3 min, gera resultados/ completo
```

Os números variam um pouco entre execuções (agendamento do asyncio). Tudo bem: o que importa é a *tendência* (falsos positivos sobem com ruído realista, desvios sutis escapam).

## Etapa 4 — Compatibilidade com Modbus de terceiros

Objetivo: provar que o cliente e o servidor falam o protocolo de verdade, não só entre si.

### 4a. Já feito nos testes
`pytest tests/test_compat_pymodbus.py` roda o seu cliente contra um servidor pymodbus e um cliente pymodbus contra o seu servidor.

### 4b. Cliente independente contra o seu simulador
Instale uma ferramenta de linha de comando (ex.: `mbpoll`, via `apt install mbpoll` no Linux) e leia os mesmos registradores:

```bash
python simulador_clp.py --silencioso &
mbpoll -m tcp -p 5020 -a 1 -t 4 -0 -r 0 -c 5 localhost
```
`-t 4` = holding registers, `-0` = endereço base 0, `-r 0` = começa no endereço 0. Os valores devem bater com o que o simulador imprime.

### 4c. Wireshark
Capture a interface de loopback, filtre por `mbtcp` (ou `tcp.port == 5020`) e confira que cada requisição tem 12 bytes e o *transaction id* da resposta é igual ao da requisição.

### 4d. Servidor Modbus de terceiros com interface (opcional, bom para portfólio)
O **OpenPLC Runtime** (open source) roda num PC Linux ou Raspberry Pi e expõe Modbus TCP. Siga o README oficial do projeto para instalar, crie um programa simples que atualize algumas variáveis e confira na documentação da **sua versão** qual endereço Modbus corresponde a cada variável. Depois aponte o monitor para ele com um mapa próprio (etapa 5).

> **Feito e documentado:** o passo a passo com o OpenPLC Runtime v4 em Docker (programa, mapa `mapas/openplc.json`, problemas encontrados e resultados) está em [docs/OPENPLC.md](docs/OPENPLC.md). O baseline de horas está em [docs/BASELINE_LONGO.md](docs/BASELINE_LONGO.md).

## Etapa 5 — Mapear um CLP real

### 5.1 Antes de conectar
- **Autorização:** só conecte em equipamento seu, de bancada ou com autorização escrita de quem responde por ele. Nunca em produção sem aval.
- O monitor é **somente leitura** (funções 0x03/0x04). Ainda assim, polling consome conexões e processamento do CLP: comece com intervalo de 1 s ou mais.
- Pergunte ao responsável: IP, porta (padrão 502), *unit id*, e **a tabela de registradores** do manual do fabricante.

### 5.2 Descobrir os dados do manual
Para cada variável, anote:

| Campo | Onde achar | Observações |
|---|---|---|
| Endereço | Tabela Modbus do manual | **Cuidado com a convenção:** `40001` costuma significar holding, endereço **0**; `30001` é input register, endereço **0**. O JSON usa endereço base 0 |
| Função | Tabela | Holding = `"holding"` (0x03). Input = `"input"` (0x04) |
| Tipo | Tabela | `uint16`, `int16`, `uint32`, `int32`, `float32` |
| Escala | Tabela | Ex.: temperatura em décimos de grau: `"escala": 0.1` |
| Ordem das palavras | Tabela ou teste | Só vale para 32 bits (veja 5.4) |

### 5.3 Criar o arquivo de mapa
Copie `mapas/exemplo_float32_input.json`, renomeie (ex.: `mapas/meu_clp.json`) e edite. Cada variável tem uma categoria:

- `"continua"`: grandezas analógicas (temperatura, vibração, corrente);
- `"discreta"`: estados e códigos (valor nunca visto no aprendizado = anomalia);
- **Não monitore** contadores que só crescem, nem timestamps: eles sempre sairão da faixa aprendida.

### 5.4 Conferir os valores antes de monitorar
Leia com uma ferramenta independente e compare com o painel/IHM do equipamento:
```bash
mbpoll -m tcp -a 1 -t 3 -0 -r 100 -c 4 192.168.0.10     # input registers (-t 3)
mbpoll -m tcp -a 1 -t 4 -0 -r 100 -c 4 192.168.0.10     # holding registers (-t 4)
```
Se um `float32` vier absurdo (ex.: 1e-38 ou 3e+30), troque `"ordem_palavras"` para `"baixa_primeiro"`. Se a temperatura vier 10× maior ou menor, ajuste a `escala`.

### 5.5 Rodar o monitor contra o CLP real
```bash
python monitor.py --host 192.168.0.10 --porta 502 --mapa mapas/meu_clp.json \
                  --intervalo 1 --aprendizado 600 --csv coleta.csv
```
Use um aprendizado **longo** (centenas de amostras ou mais). No experimento, 100 amostras foram pouco para o ruído com deriva e geraram muitos falsos positivos. O aprendizado deve cobrir a operação normal: partida, carga alta e baixa, mudança de turno.

## Etapa 6 — Baseline em operação normal

Deixe o monitor rodando **sem provocar nada** por pelo menos 24 h (ideal: uma semana). Depois:

```bash
python analisar_log.py coleta.csv
```

Todo alarme nesse período é falso positivo. A saída mostra alarmes por hora, episódios por hora e quais variáveis mais alarmaram. Perguntas para decidir:
- Quantos episódios por hora a equipe toleraria? (Em geral, poucos por turno; mais que isso vira "alarme que ninguém lê".)
- Se a taxa estiver alta: aumente `--k` (4 ou 5), use `--persistencia 3` e aprendizado maior. Anote cada ajuste e o efeito.

## Etapa 7 — Teste de falhas controlado

Só em bancada ou em janela de manutenção autorizada.

1. Com o monitor ativo e estável, provoque uma falha **segura e reversível**: desligar um ventilador, simular sensor desconectado, forçar um valor por manual na IHM, carga fora do normal.
2. Anote o horário real de início de cada falha.
3. Compare com o CSV (`alarme=1`) e calcule: detectou? Em quanto tempo? Quantos falsos alarmes antes e depois?
4. Repita cada falha 5 a 10 vezes. Uma única ocorrência não prova nada.
5. **Compare com o baseline do mercado:** limites fixos de engenharia (alarme de alta/baixa do próprio CLP). Se o seu detector não detectar nada que o limite fixo não detecte, diga isso no relatório. Esse é um resultado honesto e válido.

Registre tudo num `resultados_campo.md` com: equipamento, mapa usado, parâmetros (`k`, persistência, aprendizado), nº de horas, nº de falhas, detecções, falsos positivos e latência.

## Etapa 8 — Publicar

```bash
git init
git add .
git commit -m "Monitor de anomalias Modbus TCP: simulador, detector, experimento e testes"
git branch -M main
git remote add origin https://github.com/SEU_USUARIO/modbus-anomaly-monitor.git
git push -u origin main
```

Checklist do repositório:
- [ ] `README.md` com resultados e limitações (já está pronto)
- [ ] `resultados/grafico.png` aparecendo no README
- [ ] *Topics* no GitHub: `modbus`, `industrial-automation`, `anomaly-detection`, `python`, `asyncio`, `plc`
- [ ] Uma licença (MIT é a mais comum em portfólio)
- [ ] Se fez a etapa 6 ou 7, adicione os resultados de campo ao README, **separados** dos resultados de simulação

**Texto sugerido para LinkedIn** (ajuste com suas palavras):

> Publiquei um projeto de monitoramento de anomalias em redes industriais Modbus TCP: simulador de CLP, cliente/servidor Modbus implementados em Python (asyncio) e validados contra o pymodbus e o OpenPLC Runtime v4, detector estatístico adaptativo com experimento reprodutível e 61 testes automatizados. O mais interessante foi medir os limites do método: com ruído realista, o clássico μ±3σ gera 12% de falsos positivos. Próximo passo: validar com dados de CLP real. Código: [link]

Se fizer as etapas 6 e 7, troque a última frase pelo resultado de campo.

---

## Problemas comuns

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `Exceção Modbus 0x02` | Endereço inexistente (ou convenção 1-base vs 0-base) | Confira o endereço e tente ±1 com `mbpoll` |
| `Exceção Modbus 0x01` | Função não suportada | Troque `"funcao"` entre `holding` e `input` |
| `Exceção Modbus 0x0B` ou sem resposta | *Unit id* errado (gateways) | Ajuste `"unit_id"` no mapa |
| Timeout / reconexões em loop | Firewall, IP ou porta errados; CLP com limite de conexões | Teste com `mbpoll`; feche outros clientes |
| Valor 10× errado | Falta `escala` | Ajuste no JSON |
| `float32` absurdo | Ordem de palavras trocada | `"ordem_palavras": "baixa_primeiro"` |
| Alarme logo após o aprendizado | Aprendizado curto ou variável com tendência/contador | Aprenda por mais tempo; remova contadores do mapa |
| `Erro no mapa de registradores` | JSON com chave desconhecida ou sobreposição | A mensagem diz qual variável |
