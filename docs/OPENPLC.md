# Teste com o OpenPLC Runtime v4

Este documento descreve, passo a passo e com o que deu errado pelo caminho, como o monitor foi testado contra um servidor Modbus TCP de terceiros: o **OpenPLC Runtime v4** (software de CLP de código aberto), rodando em Docker.

> **O que isto prova e o que não prova.** Prova que o cliente Modbus e o mapa de registradores do projeto funcionam contra um runtime de CLP que não foi escrito por mim (o servidor Modbus é o plugin `modbus_slave` do próprio runtime, como mostra o log de inicialização), e que o monitor detecta um desvio injetado. **Não** prova desempenho em CLP físico: o sinal vem de um programa sintético que eu escrevi, e o período de observação foi curto.

## Ambiente usado

| Item | Versão / detalhe |
|---|---|
| Sistema | Windows, Docker Desktop |
| Runtime | `ghcr.io/autonomy-logic/openplc-runtime:latest` (OpenPLC Runtime v4) |
| Editor | OpenPLC Editor 4.4.1 para Windows (`OpenPLC.Editor_4.4.1.exe`) |
| Cliente de referência | `pymodbus` 3.16.3, Python 3.13 |
| Porta Modbus do runtime | 1502 (a 502 também é permitida pelo OpenPLC; usei 1502 para evitar privilégios) |
| Porta da API/Editor | 8443 (HTTPS, certificado autoassinado) |

## 1. Subir o runtime

```powershell
docker run -d --name openplc `
  -p 8443:8443 -p 1502:1502 `
  -v openplc-data:/var/run/runtime `
  --cap-add=SYS_NICE --cap-add=SYS_RESOURCE `
  ghcr.io/autonomy-logic/openplc-runtime:latest
docker logs openplc
```

A imagem, a porta 8443, o volume e as duas *capabilities* vêm do README oficial do runtime. A publicação da porta Modbus (`-p 1502:1502`) é uma escolha minha, porque o README não trata da porta Modbus.

O runtime não tem usuário padrão. O primeiro usuário é criado pela API REST (sem autenticação, só para o primeiro):

```powershell
curl.exe -k -X POST https://localhost:8443/api/create-user `
  -H "Content-Type: application/json" `
  -d '{\"username\":\"admin\",\"password\":\"TROQUE-ESTA-SENHA\",\"role\":\"admin\"}'
```

(`-k` porque o certificado é autoassinado. Não coloque a senha real em arquivos do repositório.)

## 2. Programa no OpenPLC Editor

1. Novo projeto, linguagem **ST**, um programa `main`.
2. Na **tabela de variáveis** da aba `main` (modo tabela), criar:

| Name | Class | Type | Location | Initial Value |
|---|---|---|---|---|
| temperatura | Local | INT | `%QW0` | |
| vibracao | Local | INT | `%QW1` | |
| estado | Local | INT | `%QW2` | |
| cnt | Local | DINT | | 0 |
| semente | Local | DINT | | 1 |
| ruido | Local | DINT | | |
| base | Local | DINT | | |

   A coluna **Location** é o que liga a variável ao Modbus: `%QW0` vira o holding register de endereço 0.
3. No **corpo** do programa (área de código, embaixo), colar o conteúdo de [`openplc/main_corpo.st`](../openplc/main_corpo.st).
4. Aba **Resource** (valores padrão): `task0`, cíclica, intervalo `T#20ms`, prioridade 1; `instance0` ligando o programa `main` à `task0`.
5. Servidor Modbus: botão **+** na árvore do projeto, **Server**, protocolo **Modbus/TCP**, interface `0.0.0.0`, porta `1502`, pelo menos 3 holding registers (`%QW`), **Enable Server** ligado.
6. Conferir a tabela **Address Mapping Reference** do próprio servidor: deve mostrar `%QW0` a `%QW2` nos endereços 0 a 2 (exibidos como `400001` a `400003` na convenção "Modicon"). Esses são os endereços do arquivo [`mapas/openplc.json`](../mapas/openplc.json).

Sinal gerado pelo programa (conferido por um teste automatizado em `tests/test_mapa_openplc.py`):
temperatura de 59,0 a 63,9 °C (triângulo lento de 120 s com ruído de ±1,0 °C), vibração de 1,90 a 2,10 mm/s, estado sempre 1.

## 3. Conectar o Editor ao runtime e enviar

1. **Device → Configuration → Board Settings**: escolher **OpenPLC Runtime v4** (o padrão é *OpenPLC Simulator*).
2. Digitar o IP `127.0.0.1` e conectar com o usuário criado no passo 1. O botão passa a mostrar **Disconnect** e o status mostra `PLC: EMPTY` até o primeiro envio.
3. **Build & Upload**. Depois do upload o status vira `RUNNING`.
4. Conferir no log do runtime que as variáveis foram mapeadas:

```powershell
docker logs openplc 2>&1 | Select-String "located var"
```

   O esperado é `3 located var(s)`. Se aparecer `0 located var(s)`, o programa roda, mas nada chega aos registradores Modbus (ver "Problemas" abaixo).

## 4. Verificação independente (antes de usar o monitor)

```powershell
python -m pip install pymodbus
python -I -c "from pymodbus.client import ModbusTcpClient as C; c=C('127.0.0.1',port=1502); c.connect(); print(c.read_holding_registers(0,count=3,device_id=1).registers)"
```

Esperado: três números que mudam entre leituras, por exemplo `[612, 208, 1]` (temperatura em décimos de °C, vibração em centésimos de mm/s, estado). Em versões antigas do `pymodbus`, troque `device_id=1` por `slave=1`.

## 5. Rodar o monitor

```powershell
python monitor.py --host 127.0.0.1 --porta 1502 --mapa mapas/openplc.json `
  --intervalo 1 --aprendizado 300 --csv openplc.csv
```

Esperar a mensagem `Monitoramento ativo`. Não provocar nada durante o aprendizado, senão os limites ficam contaminados. Como o OpenPLC não tem o registrador de rótulo da simulação, o monitor roda **sem** `--avaliar`: não há matriz de confusão, só alarmes, relatório de latência e o CSV.

Para provocar a anomalia: trocar a linha da temperatura no corpo do programa por
`temperatura := DINT_TO_INT(base + ruido + 300);` (+30,0 °C), fazer **Build & Upload**, observar o alarme, restaurar a linha original e reenviar.

## 6. Resultado observado

| Item | Valor |
|---|---|
| Aprendizado | 300 amostras (intervalo de 1 s) |
| Leituras em monitoramento ativo | 879 |
| Alarmes emitidos | 61 |
| Anomalia injetada (+30 °C) | detectada (`ANOMALIA DETECTADA` com a temperatura perto de 90 °C) e o alarme cessou ao restaurar o programa |
| Alarmes fora da anomalia | nenhum, segundo a análise do CSV feita pelo autor |
| RTT Modbus | média 2,515 ms · p50 2,578 ms · p95 3,612 ms · p99 4,387 ms · máx 10,810 ms |
| Processamento do detector | média 16,8 µs · p99 48,3 µs · máx 2,85 ms |
| Falhas de comunicação / reconexões | 3 |

Leitura honesta dos números:

- Os 61 alarmes **incluem** o período da anomalia e as janelas em que o runtime reiniciava (cada *Build & Upload* derruba o servidor Modbus por alguns segundos e zera os registradores). O relatório do monitor não separa essas causas, porque sem `--avaliar` não existe rótulo real.
- O RTT de ~2,5 ms é maior que o do simulador em loopback puro (~0,2 ms) porque a requisição atravessa o Docker Desktop. Continua sendo tráfego local e **não** representa a latência de um CLP em rede industrial.
- O tempo do detector é de um PC, não de um ESP32 nem de um CLP.
- Um período de uns 14 minutos sem alarmes espúrios não permite estimar taxa de falsos positivos. O baseline longo está descrito em [`BASELINE_LONGO.md`](BASELINE_LONGO.md).

## 7. Problemas encontrados e como foram resolvidos

| Sintoma | Causa | Solução |
|---|---|---|
| O Editor mostrava "Search for Devices: No devices found" | A busca automática usa *broadcast* na rede local (o runtime responde em UDP 33333), que não atravessa a rede interna do Docker Desktop | Digitar o IP manualmente (`127.0.0.1`) em Board Settings |
| `PLC: RUNNING`, mas a leitura Modbus retornava `[0, 0, 0]` | O envio tinha `0 located var(s)` (visto no log do runtime): a tabela de variáveis estava vazia e as linhas de código estavam na área de declarações, com o corpo vazio | Criar as variáveis na tabela com a coluna Location (`%QW0..2`), deixar só as atribuições no corpo e reenviar; o log passou a mostrar `3 located var(s)` e a leitura retornou os valores |
| Reconexões do monitor durante os testes | Cada *Build & Upload* reinicia o runtime e o servidor Modbus | Esperado; o monitor reconecta sozinho (3 reconexões no relatório). Evitar reenviar o programa durante um baseline |
| Aviso `scan overrun` no log do runtime | Apareceu por volta do momento em que o Debugger do Editor foi aberto; causa não investigada | Não abrir o Debugger durante coletas longas |
| Monitor em loop de `IncompleteReadError: 0 bytes read on a total of 7 expected bytes`, sem leituras, em coleta longa | O watchdog do runtime parou o PLC: `[ERROR] [task TASK0] stuck in one scan for 10 periods (200 ms): stopping the PLC`, seguido de `PLC State: ERROR`. O servidor Modbus (plugin Python `modbus_slave`) para, mas o Docker continua aceitando a conexão TCP e fecha em seguida, então o monitor conecta e não recebe resposta. Ocorreu duas vezes em ~2 h na primeira coleta (período de 420,9 s sem leituras) | Reenviar o programa (*Build & Upload*) devolve para `RUNNING`. Causa **não identificada**: o programa é trivial (poucas operações por scan), então o estouro de 200 ms sugere atraso de escalonamento da VM do Docker Desktop no Windows, e não o código. Mitigação sugerida: tarefa cíclica de `T#100ms` (o watchdog tolera 10 períodos = 1 s) e contador ajustado ao novo período. A coleta seguinte de 8 h rodou sem a falha, mas isso não prova que a mitigação resolveu |

## 8. O que não foi feito

- Teste em CLP físico ou de bancada (sem acesso a equipamento).
- Baseline de várias horas e repetição das falhas (procedimento em [`BASELINE_LONGO.md`](BASELINE_LONGO.md)).
- Comparação com limites fixos de engenharia, que é o *baseline* de mercado e o teste mais importante para dizer se o método agrega algo.

## Fontes consultadas

- README do OpenPLC Runtime v4: <https://github.com/Autonomy-Logic/openplc-runtime>
- Documentação do servidor Modbus e do mapeamento de endereços do OpenPLC Editor: <https://edge.autonomylogic.com/docs/openplc-editor/communication/modbus/addressing> e <https://edge.autonomylogic.com/docs/openplc-editor/communication/modbus/server>
- Notas de versão do OpenPLC Editor: <https://github.com/Autonomy-Logic/openplc-editor/releases>
