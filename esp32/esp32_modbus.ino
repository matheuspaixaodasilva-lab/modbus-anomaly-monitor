// ESP32 como escravo Modbus TCP, com o mesmo mapa de registradores do teste com o OpenPLC:
//   holding 0 = temperatura (0,1 °C)   holding 1 = vibração (0,01 mm/s)   holding 2 = estado
// Biblioteca: "modbus-esp8266" (emelianov), funciona também no ESP32.
// STATUS: escrito para o Wokwi e para uma placa real; NÃO foi executado pelo autor.
#include <WiFi.h>
#include <ModbusIP_ESP8266.h>

const char* SSID = "Wokwi-GUEST";   // troque para a sua rede se usar uma placa real
const char* SENHA = "";
const int PINO_POT = 34;            // potenciômetro = "temperatura do processo"

ModbusIP mb;
unsigned long ultimo = 0;

void setup() {
  Serial.begin(115200);
  WiFi.begin(SSID, SENHA, 6);
  while (WiFi.status() != WL_CONNECTED) { delay(250); Serial.print("."); }
  Serial.print("\nIP: "); Serial.println(WiFi.localIP());
  mb.server(502);
  mb.addHreg(0, 600);   // 60,0 °C
  mb.addHreg(1, 200);   // 2,00 mm/s
  mb.addHreg(2, 1);     // estado: 1 = operando
}

void loop() {
  mb.task();
  if (millis() - ultimo >= 100) {
    ultimo = millis();
    int adc = analogRead(PINO_POT);                   // 0..4095
    int temp = 550 + (long)adc * 150 / 4095;          // 55,0..70,0 °C
    temp += (int)random(-5, 6);                       // ruído de ±0,5 °C
    mb.Hreg(0, temp);
    mb.Hreg(1, 200 + (int)random(-10, 11));           // 1,90..2,10 mm/s
    mb.Hreg(2, 1);
  }
  delay(1);
}
