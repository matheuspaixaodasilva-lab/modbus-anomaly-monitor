# ESP32 como "CLP" virtual (e real)

Objetivo: ter um **dispositivo embarcado de terceiros** (firmware que eu não controlo no nível do protocolo) como alvo do monitor, além do simulador em Python e do OpenPLC.

> **Status honesto:** o sketch e o diagrama foram escritos para o Wokwi, mas **não foram executados pelo autor**. Antes de citar "testado com ESP32" em qualquer lugar, rode os passos abaixo e registre o resultado aqui.

## Mapa de registradores

Idêntico ao do OpenPLC (`mapas/esp32.json`, cópia de `mapas/openplc.json`): holding 0 = temperatura (×0,1 °C), 1 = vibração (×0,01 mm/s), 2 = estado. O potenciômetro faz o papel da temperatura do processo (55–70 °C); girar o potenciômetro durante a coleta é uma "anomalia" manual.

## Opção 1: Wokwi (simulador online do ESP32)

1. Em <https://wokwi.com>, crie um projeto ESP32 e cole `esp32_modbus.ino`, `diagram.json` e `libraries.txt`.
2. Rode. O monitor serial mostra o IP.
3. **Limitação importante:** conexões *de entrada* (o monitor, no seu PC, conectando no ESP32 virtual) exigem o **Wokwi Private IoT Gateway, disponível só em plano pago** ([documentação](https://docs.wokwi.com/guides/esp32-wifi)). Com ele: `--forward 1502:10.13.37.2:502` e o monitor aponta para `127.0.0.1:1502`. No plano gratuito o ESP32 virtual roda, mas o monitor não o alcança.

## Opção 2: placa ESP32 real (a mais barata para sair da simulação)

Um ESP32 DevKit custa na faixa de R$ 40–70. Grave o sketch pela Arduino IDE (biblioteca `modbus-esp8266`, ajuste `SSID`/`SENHA`), ligue um potenciômetro no GPIO 34 e rode:

```bash
python monitor.py --host <IP_DO_ESP32> --porta 502 --mapa mapas/esp32.json --aprendizado 300 --csv esp32.csv
```

Isso passa a ser um teste em **hardware físico real**, ainda que não um CLP industrial.

## Resultado

(preencher após executar: data, duração, leituras, alarmes, RTT, problemas encontrados)
