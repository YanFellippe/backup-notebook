# Deploy Manual

## O que é
Software instalado manualmente por um técnico ou pelo próprio usuário, sem uso de ferramenta de deploy automatizado.

## Como identificar instalação manual
Não existe um registro direto que diga "foi instalado manualmente". A identificação é por exclusão: se o software não veio de GPO, Intune ou SCCM, provavelmente foi manual.

## Critérios de detecção (por exclusão)

### 1. Não veio de GPO
- `InstallSource` no registro NÃO contém `SYSVOL` ou `NETLOGON`
- Software NÃO aparece no RSoP do computador

### 2. Não veio de Intune
- Device NÃO tem o app nos `deviceStatuses` do Intune
- Ou o device nem é gerenciado pelo Intune

### 3. Não veio de SCCM
- Software NÃO aparece nos deployment reports do SCCM
- Computador NÃO tem o agente SCCM instalado
- Ou o software não está em nenhum pacote/aplicação do SCCM

## Indicadores adicionais de instalação manual

### No registro do Windows
```powershell
Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*" |
    Select-Object DisplayName, DisplayVersion, InstallDate, InstallSource, Publisher |
    Where-Object {
        $_.InstallSource -notlike "*SYSVOL*" -and
        $_.InstallSource -notlike "*ccmcache*"
    }
```

- `InstallSource` com caminho local (ex: `C:\Users\...\Downloads\`) = provável instalação manual
- `InstallSource` com `ccmcache` = veio do SCCM
- `InstallSource` com `SYSVOL` = veio de GPO

### No IGAM
- Campo `sources` do asset contém apenas "Agent" (sem "Microsoft Intune" ou outra integração)
- Software aparece no `/installed-software/` mas não tem correspondência em nenhuma ferramenta de deploy

## Estratégia para automação
1. Coletar lista de software instalado via IGAM (`/installed-software/`)
2. Cruzar com GPO, Intune e SCCM
3. O que sobrar = instalação manual
4. Aplicar tag "Instalação Manual" via `POST /tags/assign/`

## Dados necessários no .env
Nenhum adicional — depende dos dados já coletados das outras fontes (GPO, Intune, SCCM) e do IGAM.
