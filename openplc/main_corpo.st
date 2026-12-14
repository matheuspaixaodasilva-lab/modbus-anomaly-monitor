(*
  Corpo do programa "main" (Structured Text) usado no teste com o OpenPLC Runtime v4.
  Cole este texto na área de CÓDIGO (embaixo) da aba "main" do OpenPLC Editor.
  As variáveis NÃO vão aqui: elas são criadas na TABELA de variáveis (veja docs/OPENPLC.md).

  Sinal gerado (sintético, só para exercitar o monitor):
    temperatura : triângulo lento de 59,0 a 63,9 °C (período de 120 s) + ruído de ±1,0 °C
    vibracao    : 2,00 mm/s ± 0,10
    estado      : sempre 1

  Cada varredura dura 20 ms (task0, cíclica). 6000 varreduras = 120 s.

  Para provocar a anomalia do teste, troque a linha da temperatura por:
    temperatura := DINT_TO_INT(base + ruido + 300);   (* +30,0 °C *)
*)

cnt := (cnt + 1) MOD 6000;
semente := (semente * 75 + 74) MOD 65537;        (* gerador pseudoaleatório simples *)
ruido := (semente MOD 21) - 10;                  (* -10 .. +10 *)
base := 600 + ABS(cnt - 3000) / 100;             (* 600 .. 630, em décimos de °C *)
temperatura := DINT_TO_INT(base + ruido);
vibracao := DINT_TO_INT(200 + ruido);
estado := 1;
