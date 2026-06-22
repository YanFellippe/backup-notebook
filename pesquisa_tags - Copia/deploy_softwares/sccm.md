# Deploy via SCCM (System Center Configuration Manager / MECM)

## O que é
Software distribuído pelo Microsoft Endpoint Configuration Manager (antigo SCCM). Gerencia dispositivos on-premises via agente instalado nos computadores.

## Pré-requisitos para consulta
- Acesso ao servidor SCCM (Site Server)
- Permissão de leitura no banco de dados do SCCM (SQL Server)
- Ou acesso à AdminService REST API do SCCM (disponível a partir do SCCM 1810+)

## Opção 1: Consulta via banco SQL do SCCM

### Listar deployments de software e seus status por computador
```sql
SELECT
    cs.Name0            AS ComputerName,
    app.DisplayName     AS ApplicationName,
    ads.StatusType      AS DeploymentStatus,
    ads.LastStatusTime  AS LastUpdate
FROM v_AppDeploymentAssetDetails ads
JOIN v_R_System cs ON ads.MachineID = cs.ResourceID
JOIN fn_ListApplicationCIs(1033) app ON ads.AppCI = app.CI_ID
ORDER BY cs.Name0, app.DisplayName
```

### Status possíveis (StatusType)
- `1` — Success (instalado com sucesso)
- `2` — InProgress (instalação em andamento)
- `3` — RequirementsNotMet (requisitos não atendidos)
- `4` — Unknown (desconhecido)
- `5` — Error (erro na instalação)

### Listar pacotes distribuídos e status
```sql
SELECT
    pkg.Name            AS PackageName,
    adv.AdvertisementID AS DeploymentID,
    cs.Name0            AS ComputerName,
    stat.LastStateName  AS Status,
    stat.LastStatusTime AS LastUpdate
FROM v_ClientAdvertisementStatus stat
JOIN v_R_System cs ON stat.ResourceID = cs.ResourceID
JOIN v_Advertisement adv ON stat.AdvertisementID = adv.AdvertisementID
JOIN v_Package pkg ON adv.PackageID = pkg.PackageID
ORDER BY cs.Name0
```

## Opção 2: AdminService REST API (SCCM 1810+)

### Base URL
```
https://{sccm_server}/AdminService/wmi/
```

### Listar devices
```
GET https://{sccm_server}/AdminService/v1.0/Device
```

### Listar applications
```
GET https://{sccm_server}/AdminService/wmi/SMS_Application
```

## Como identificar que foi SCCM
- Computador tem o agente SCCM instalado (serviço `CcmExec`)
- Software aparece nos deployment reports do SCCM
- Registro do Windows: `HKLM\SOFTWARE\Microsoft\SMS\Mobile Client`
- No computador: `C:\Windows\CCM\Logs\AppEnforce.log` contém logs de instalação

## Dados necessários no .env
```
SCCM_SERVER=sccm01.seu.dominio.local
SCCM_DB_SERVER=sqlsccm.seu.dominio.local
SCCM_DB_NAME=CM_XXX
SCCM_DB_USER=usuario_leitura
SCCM_DB_PASSWORD=senha
```
