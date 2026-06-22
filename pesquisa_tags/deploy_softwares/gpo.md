# Deploy via GPO (Group Policy Object)

## O que é
Software distribuído via políticas de grupo do Active Directory. O Windows aplica a instalação automaticamente quando o computador ou usuário faz logon.

## Pré-requisitos para consulta
- Acesso ao Active Directory (credenciais com permissão de leitura em Group Policy)
- Módulo PowerShell `GroupPolicy` instalado (vem com RSAT)
- Conectividade com o Domain Controller

## Onde ficam os dados
- **Group Policy Results (RSoP)**: mostra quais GPOs foram aplicadas em cada computador
- **Event Log do Windows**: `Microsoft-Windows-GroupPolicy/Operational` (Event IDs 4016, 4017 para software)
- **Registro do Windows**: `HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Group Policy\AppMgmt`

## Comandos úteis para consulta

### Listar GPOs de software aplicadas em um computador remoto
```powershell
Get-GPResultantSetOfPolicy -Computer "NOME_PC" -ReportType Html -Path "C:\temp\gpo_report.html"
```

### Listar todos os pacotes de software distribuídos via GPO
```powershell
Get-GPO -All | ForEach-Object {
    $gpo = $_
    [xml]$report = Get-GPOReport -Guid $gpo.Id -ReportType Xml
    $report.GPO.Computer.ExtensionData | Where-Object { $_.Name -eq "Software Installation" }
}
```

### Verificar no registro de um computador remoto
```powershell
Invoke-Command -ComputerName "NOME_PC" -ScriptBlock {
    Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*" |
    Where-Object { $_.InstallSource -like "*\\SYSVOL\\*" } |
    Select-Object DisplayName, DisplayVersion, InstallDate, InstallSource
}
```

## Como identificar que foi GPO
- `InstallSource` contém caminho de rede com `SYSVOL` ou `NETLOGON`
- Software aparece no relatório RSoP (Resultant Set of Policy)
- Event Log de Group Policy registra a instalação

## Dados necessários no .env
```
AD_DOMAIN=seu.dominio.local
AD_SERVER=dc01.seu.dominio.local
AD_USER=usuario_com_permissao
AD_PASSWORD=senha
```
