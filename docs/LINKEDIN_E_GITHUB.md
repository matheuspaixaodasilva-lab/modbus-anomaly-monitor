# Kit de publicação (não precisa ir para o repositório; pode apagar depois)

## GitHub: configurações do repositório

- **Nome:** `modbus-anomaly-monitor`
- **Descrição (About):** Simulador de CLP + monitor de anomalias em Modbus TCP (Python/asyncio). Testado com pymodbus e OpenPLC v4; coleta de 8 h.
- **Topics:** `modbus`, `modbus-tcp`, `anomaly-detection`, `industrial-automation`, `plc`, `openplc`, `ics`, `python`, `asyncio`, `esp32`
- Imagem social (Settings → Social preview): `docs/img/arquitetura.png`
- Fixar o repositório no perfil.

```bash
git init
git add .
git commit -m "Monitor de anomalias Modbus TCP: simulador, detector, testes e coleta de 8 h"
git branch -M main
git remote add origin https://github.com/matheuspaixaodasilva-lab/modbus-anomaly-monitor.git
git push -u origin main
```

Antes do push: `git status` não deve listar nenhum `.csv` de coleta nem `.env`.

## Post do LinkedIn (versão principal)

Meu projeto de faculdade de Engenharia da Computação virou um estudo sobre uma pergunta que eu não esperava: como testar um detector de anomalias industrial sem ter um CLP?

Construí em Python um simulador de CLP Modbus TCP e um monitor que aprende o comportamento normal e alarma desvios. Depois fui subindo de ambiente:

→ simulador próprio (eu controlo tudo, inclusive o gabarito)
→ pymodbus, uma implementação independente do protocolo
→ OpenPLC Runtime v4 em Docker, um runtime de CLP de terceiros

Cada degrau mostrou coisa nova. No OpenPLC apareceram problemas que o simulador nunca mostraria: descoberta de dispositivos que não atravessa o NAT do Docker, variáveis sem endereço mandando zeros, e o watchdog do runtime parando o PLC no meio de uma coleta.

Resultado de 8 h de coleta em cada cenário, sem injetar falha:
• OpenPLC, sinal estacionário: 0 alarmes falsos, 0 lacunas
• Simulador com ruído autocorrelacionado: ~6% de amostras em alarme (~96 episódios por hora)

O segundo número é o importante. Limiares aprendidos em janela curta funcionam bem com ruído "limpo" e sofrem quando o sinal varia devagar, como numa máquina de verdade. Tenho uma hipótese (janela de aprendizado curta) e é o próximo experimento.

O que o projeto NÃO é: não foi validado em CLP físico. Está tudo dito no README, com os números e as limitações.

Próximo passo: rodar no ESP32 como dispositivo embarcado.

Código, testes (61) e gráficos: github.com/matheuspaixaodasilva-lab/modbus-anomaly-monitor

#Python #Modbus #AutomaçãoIndustrial #OpenPLC #SegurançaIndustrial #EngenhariaDaComputação

**Imagens do post (nesta ordem):** 1) `docs/img/arquitetura.png`  2) `docs/img/baseline_simulador_8h.png`  3) `docs/img/baseline_openplc_8h.png`

## Versão curta

Projeto de faculdade que virou estudo: como testar um detector de anomalias Modbus sem CLP real? Simulador próprio → pymodbus → OpenPLC em Docker. 8 h de coleta: 0 alarmes falsos com sinal estacionário, ~96 episódios/h com ruído autocorrelacionado. Código, testes e limitações no GitHub: github.com/matheuspaixaodasilva-lab/modbus-anomaly-monitor

## Seção "Projetos" do perfil (2 linhas)

**Monitor de anomalias Modbus TCP:** simulador de CLP, detector estatístico e testes em Python/asyncio; validado com pymodbus e OpenPLC v4 (Docker) em coletas de 8 h. Falsos positivos medidos, limitações documentadas.

## Frases para entrevista

- "O difícil foi validar sem CLP físico: subi de simulador próprio para pymodbus e para OpenPLC, e cada ambiente revelou problemas diferentes."
- "Em 8 h com ruído autocorrelacionado deu cerca de 96 episódios de falso alarme por hora; minha hipótese é janela de aprendizado curta, e o próximo passo é re-aprendizado em janela deslizante."
- "Não validei em CLP real, e o README diz isso logo no começo."
