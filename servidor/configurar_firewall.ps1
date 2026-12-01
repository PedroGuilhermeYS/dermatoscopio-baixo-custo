# Libera o servidor do dermatoscopio no Firewall do Windows, SOMENTE para
# aparelhos da mesma rede local. Rode uma vez, como Administrador:
#
#   powershell -ExecutionPolicy Bypass -File configurar_firewall.ps1
#
# Para desfazer:
#   powershell -ExecutionPolicy Bypass -File configurar_firewall.ps1 -Remover

param(
    [int]$Porta = 8000,
    [int]$PortaDescoberta = 50505,
    [switch]$Remover
)

$ErrorActionPreference = 'Stop'
$grupo = 'Dermatoscopio TCC'

$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Write-Host 'Abra o PowerShell como Administrador e rode de novo.' -ForegroundColor Yellow
    exit 1
}

Get-NetFirewallRule -Group $grupo -ErrorAction SilentlyContinue | Remove-NetFirewallRule
if ($Remover) {
    Write-Host 'Regras removidas.'
    exit 0
}

$comum = @{
    Group         = $grupo
    Direction     = 'Inbound'
    Action        = 'Allow'
    Profile       = 'Any'
    RemoteAddress = 'LocalSubnet'
}
New-NetFirewallRule @comum -DisplayName 'Dermatoscopio - site e video' -Protocol TCP -LocalPort $Porta | Out-Null
New-NetFirewallRule @comum -DisplayName 'Dermatoscopio - busca automatica' -Protocol UDP -LocalPort $PortaDescoberta | Out-Null
Write-Host "Pronto: TCP $Porta e UDP $PortaDescoberta liberadas para a rede local." -ForegroundColor Green

# Uma regra de BLOQUEIO do Python (criada ao clicar em Cancelar no aviso do
# Windows) vence a liberacao acima.
$bloqueios = Get-NetFirewallApplicationFilter | Where-Object { $_.Program -like '*python*.exe' } |
    Get-NetFirewallRule | Where-Object { $_.Action -eq 'Block' -and $_.Direction -eq 'Inbound' -and $_.Enabled -eq 'True' }
if ($bloqueios) {
    Write-Host 'ATENCAO: estas regras bloqueiam o Python e precisam ser apagadas em "Firewall do Windows com Seguranca Avancada":' -ForegroundColor Yellow
    $bloqueios | ForEach-Object { Write-Host "  - $($_.DisplayName)" }
}
