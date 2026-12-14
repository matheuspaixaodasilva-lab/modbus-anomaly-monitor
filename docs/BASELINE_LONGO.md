# Baseline longo (operação normal) contra o OpenPLC

**Objetivo:** medir quantos alarmes o monitor emite quando **nada** é provocado. Todo alarme nesse período é, por definição, falso positivo. Num teste de ~14 minutos não aparece nenhum, mas isso não permite estimar uma taxa; horas de observação permitem.

**Limite importante:** o sinal vem de um programa sintético (`openplc/main_corpo.st`). O resultado vale para esse sinal e para este método, não para um CLP real.

## Antes de começar (checklist)

- [ ] Docker Desktop aberto e o container `openplc` rodando: `docker ps` mostra `Up`.
- [ ] O programa está em `RUNNING` e o log mostra `3 located var(s)`.
- [ ] A leitura de teste com o `pymodbus` retorna três números que mudam (ver [`OPENPLC.md`](OPENPLC.md), seção 4).
- [ ] Computador ligado na tomada, com a tampa aberta (notebook).
- [ ] Atualizações do Windows pausadas para a noite (reinício automático derruba tudo).
- [ ] Nome novo para o CSV: **o monitor sobrescreve o arquivo** se ele já existir.

## Rodar

### Opção A — script (Windows)

Na pasta do projeto, no PowerShell:

```powershell
.\scripts\baseline_windows.ps1 -Horas 8
```

Se o PowerShell bloquear o script, rode antes `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` (vale só para aquela janela). O script checa a conexão, calcula o `--max-amostras`, impede a suspensão do sistema enquanto roda, executa o monitor e, no fim, roda `analisar_log.py`. O script não foi coberto por teste automatizado.

### Opção B — comando direto

```powershell
python -X utf8 monitor.py --host 127.0.0.1 --porta 1502 --mapa mapas/openplc.json `
  --intervalo 1 --aprendizado 600 --max-amostras 29400 --csv baseline_noite1.csv
```

`--max-amostras` conta **todas** as leituras, inclusive as do aprendizado. Para 600 amostras de aprendizado e 8 h de monitoramento a 1 leitura por segundo: 600 + 8 × 3600 = 29 400. Ao atingir o número, o monitor encerra sozinho e imprime o relatório.

`-X utf8` evita erro de codificação do Windows com os símbolos que o monitor imprime.

## Evitar que o computador durma

A suspensão é a causa mais comum de baseline perdido. O script cobre a suspensão por inatividade, mas **não** a suspensão por fechar a tampa. Para o caso geral, na tomada:

```powershell
powercfg /change standby-timeout-ac 0      # nunca suspender na tomada
powercfg /change hibernate-timeout-ac 0    # nunca hibernar na tomada
```

Para notebook com tampa fechada (ação "não fazer nada" quando ligado na tomada):

```powershell
powercfg /setacvalueindex SCHEME_CURRENT SUB_BUTTONS LIDACTION 0
powercfg /setactive SCHEME_CURRENT
```

Anote os valores originais (Configurações → Sistema → Energia) para restaurar depois. A tela pode apagar, isso não interrompe o monitor.

Para o container sobreviver a reinício do Docker: `docker update --restart unless-stopped openplc`. Se o computador reiniciar, o baseline terminou: confira no Editor se o programa continua em `RUNNING` antes de recomeçar.

## Durante a coleta

- **Não** faça *Build & Upload* nem abra o Debugger do Editor. O reenvio derruba o servidor Modbus e zera os registradores (alarmes espúrios), e o Debugger apareceu associado a um aviso de `scan overrun` no log do runtime.
- Não feche a janela do PowerShell.
- Se o monitor mostrar `falha na comunicação` e reconectar, tudo bem, mas anote a hora. Muitas reconexões indicam problema no Docker ou no computador, e não no método.

## Depois da coleta

```powershell
python analisar_log.py baseline_noite1.csv
```

A saída mostra: amostras e horas, amostras em alarme, **episódios** de alarme por hora (o número que importa para o operador) e quais variáveis mais alarmaram.

Como interpretar:

- **Zero alarmes** em 8 h com 28 800 leituras: o método não gerou falso positivo para este sinal. Evite dizer "0% de falsos positivos" sem o contexto: sinal sintético, uma noite, uma execução.- **Alarmes distribuídos** ao longo da noite: veja se coincidem com reconexões (olhe o terminal) ou com o ruído. Se vieram do sinal, teste `--k 4`, `--persistencia 3` e aprendizado maior, anotando cada ajuste e o efeito.
- **Alarmes só no começo:** o aprendizado pode ter sido curto para a deriva do sinal (período de 120 s). 600 amostras cobrem cerca de 5 períodos.

## Resultados obtidos (12/12/2026)

Duas coletas em paralelo, ~8 h cada, sem nenhuma anomalia injetada. Em ambas todo alarme é falso positivo por definição.

### A) OpenPLC Runtime v4 (programa ST sintético, `mapas/openplc.json`)

| Item | Valor |
|---|---|
| Período | 12/12 14:17:57 → 22:23:37 (**8,09 h**) |
| Leituras monitoradas | 28 800 (1 por segundo) |
| Lacunas > 3 s | **0** |
| Alarmes / episódios | **0 / 0** |
| RTT Modbus (Docker) | média 3,00 ms · p50 2,69 · p95 4,89 · p99 11,44 · máx 476,5 ms |
| Temperatura | 59,0–64,0 °C (média 61,45; desvio 1,06) |
| Vibração | 1,90–2,10 mm/s |

Leitura honesta: o sinal do ST é uma rampa com ruído limitado e estacionário, o caso fácil. Zero alarmes mostra que o método e o protocolo são estáveis por 8 h contra um servidor de terceiros; **não** mostra taxa de falsos positivos em processo real.

Uma execução anterior (12:05 → 13:48, 1,71 h, 0 alarmes) foi interrompida por uma falha do runtime, descrita em [`OPENPLC.md`](OPENPLC.md), seção 7 (watchdog de scan).

### B) Simulador com `--ruido realista` (rótulo real disponível)

O ruído "realista" tem autocorrelação (AR(1)): temperatura com φ = 0,98 (memória de ~50 s), frequência com φ = 0,90, e jitter de ciclo com cauda pesada. É o cenário difícil para limiares aprendidos.

| Item | Valor |
|---|---|
| Período | 12/12 14:19:06 → 22:23:51 (**8,08 h**) |
| Leituras válidas | 28 896 |
| Verdadeiros negativos / falsos positivos | 27 170 / **1 726** |
| **Taxa de falsos positivos (por amostra)** | **5,97 %** |
| Episódios de alarme | 776 (**≈ 96 por hora**) |
| Causa dos alarmes (violações por variável) | temperatura 1 067 · tempo_ciclo 358 · frequência 321 |
| Alarmes por hora de coleta | 222, 163, 281, 169, 177, 326, 188, 162, 38 (hora incompleta no fim) |
| RTT Modbus (loopback) | média 0,99 ms · p99 2,49 ms · máx 73,8 ms |
| Lacunas > 3 s | 12 (máx 4,1 s) |

**Interpretação.** O detector, como configurado, não é utilizável neste cenário: ~96 episódios por hora é ruído demais para um operador. A causa mais provável é estrutural: a janela de aprendizado é curta frente à memória do processo. Na amostra de aprendizado, o desvio estimado da temperatura (≈ 2,1) ficou abaixo do desvio estacionário real (≈ 3,0), então os limites μ±kσ ficam apertados demais. É o resultado esperado de limiares estáticos sobre um sinal de variação lenta e é a motivação para os próximos passos (aprendizado maior, re-aprendizado em janela deslizante, EWMA/CUSUM). Isso **não** foi testado ainda: é hipótese.

Resultados A e B juntos mostram que o desempenho depende muito do sinal: 0 alarmes com ruído limitado e estacionário, ~6 % de falsos positivos com ruído autocorrelacionado. Um CLP real tende a se parecer mais com B do que com A, o que reforça que os números do README para ruído uniforme/gaussiano são otimistas.

### Problemas nos dados

- O CSV do simulador tinha **17 linhas corrompidas** (de 28 913), com dois registros misturados na mesma linha, por exemplo `...,0,0,,11797121797120976.433,50,...`. Isso é típico de dois processos escrevendo no mesmo arquivo ao mesmo tempo (provavelmente duas instâncias apontando para o mesmo `--csv`; não confirmado). Foram descartadas na análise (0,06 %). Use **um arquivo por processo**.
- Uma terceira coleta (`baseline_noite2.csv`) ficou vazia (só o cabeçalho), pois o monitor não chegou a ler.
- Os CSVs brutos não estão no repositório (`.gitignore`).

## Modelo para registrar o resultado

Guarde o resumo (e não o CSV bruto, que é grande e está no `.gitignore`) em `resultados/baseline_openplc.md`:

```markdown
# Baseline OpenPLC (sinal sintético)

- Data/hora de início e fim:
- Duração (h) e nº de amostras monitoradas:
- Parâmetros: k=, persistência=, aprendizado=, intervalo=
- Alarmes / episódios / episódios por hora:
- Variáveis que mais alarmaram:
- Reconexões durante a coleta (anotadas do terminal):
- Observações (reinícios, o que mudou entre execuções):
- Limitações: sinal sintético, sem CLP real.
```

## O que este baseline não resolve

A comparação com **limites fixos de engenharia** (o alarme de alta/baixa que o próprio CLP já tem) continua sendo o teste que mostra se o método agrega algo. Só faz sentido com dados e falhas reais; em simulação, o limite fixo "temperatura acima de 80 °C" detecta a anomalia de +30 °C tão bem quanto este detector.
