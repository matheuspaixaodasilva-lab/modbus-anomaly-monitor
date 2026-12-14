<#
  Baseline longo no Windows: roda o monitor por N horas contra o OpenPLC (ou outro servidor),
  impede o computador de dormir enquanto o script estiver rodando e, no fim, analisa o CSV.

  Uso (PowerShell, dentro da pasta do projeto):
      .\scripts\baseline_windows.ps1                 # 8 horas, valores padrão
      .\scripts\baseline_windows.ps1 -Horas 2        # teste curto de 2 horas
      .\scripts\baseline_windows.ps1 -Horas 8 -Saida baseline_noite1.csv

  Se o PowerShell bloquear scripts, rode antes (vale só para esta janela):
      Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass

  ATENÇÃO: este script NÃO impede a suspensão por fechar a tampa do notebook.
  Veja docs/BASELINE_LONGO.md. Nenhum teste automatizado cobre este arquivo.
#>
param(
    [double]$Horas = 8,
    [int]$Aprendizado = 600,
    [double]$Intervalo = 1.0,
    [string]$Servidor = "127.0.0.1",
    [int]$Porta = 1502,
    [string]$Mapa = "mapas/openplc.json",
    [string]$Saida = "baseline_openplc.csv",
    [switch]$Sobrescrever
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path "monitor.py")) {
    throw "Rode este script dentro da pasta do projeto (onde está o monitor.py)."
}
if ((Test-Path $Saida) -and -not $Sobrescrever) {
    throw "$Saida já existe e o monitor sobrescreve o arquivo. Use outro -Saida ou -Sobrescrever."
}

Write-Host "Verificando conexão com ${Servidor}:${Porta} ..."
if (-not (Test-NetConnection -ComputerName $Servidor -Port $Porta -InformationLevel Quiet)) {
    throw "Sem resposta em ${Servidor}:${Porta}. O container está rodando (docker ps) e o programa está em RUNNING?"
}

# --max-amostras conta TODAS as leituras, inclusive as do aprendizado.
$amostras = $Aprendizado + [int][math]::Ceiling($Horas * 3600 / $Intervalo)
Write-Host "Aprendizado: $Aprendizado amostras. Monitoramento: $Horas h. Total: $amostras leituras."
Write-Host "Não reenvie o programa no Editor, não abra o Debugger e não feche esta janela."

# ES_CONTINUOUS (0x80000000) + ES_SYSTEM_REQUIRED (0x00000001), em decimal para evitar sinal.
Add-Type -Namespace Energia -Name Estado -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern uint SetThreadExecutionState(uint esFlags);
'@
[void][Energia.Estado]::SetThreadExecutionState([uint32]2147483649)

try {
    python -X utf8 monitor.py --host $Servidor --porta $Porta --mapa $Mapa `
        --intervalo $Intervalo --aprendizado $Aprendizado `
        --max-amostras $amostras --csv $Saida
}
finally {
    [void][Energia.Estado]::SetThreadExecutionState([uint32]2147483648)  # volta ao normal
}

Write-Host ""
Write-Host "=== Análise do CSV ($Saida) ==="
python -X utf8 analisar_log.py $Saida
