# Deploy via Microsoft Intune

## O que é
Software distribuído pelo Microsoft Intune (Endpoint Manager). Gerencia dispositivos na nuvem via Azure AD, sem necessidade de infraestrutura on-premises.

## Pré-requisitos para consulta
- Tenant do Azure AD / Entra ID com Intune habilitado
- App Registration no Azure com permissões da Microsoft Graph API:
  - `DeviceManagementApps.Read.All`
  - `DeviceManagementManagedDevices.Read.All`
- Client ID, Client Secret e Tenant ID do App Registration

## API utilizada
Microsoft Graph API: `https://graph.microsoft.com/v1.0/`

## Endpoints relevantes

### Listar apps gerenciados pelo Intune
```
GET https://graph.microsoft.com/v1.0/deviceAppManagement/mobileApps
```

### Status de instalação de um app em todos os devices
```
GET https://graph.microsoft.com/v1.0/deviceAppManagement/mobileApps/{app_id}/deviceStatuses
```

### Status de instalação por device específico
```
GET https://graph.microsoft.com/v1.0/deviceManagement/managedDevices/{device_id}/detectedApps
```

### Listar todos os devices com status de instalação de apps
```
GET https://graph.microsoft.com/v1.0/deviceAppManagement/mobileApps/{app_id}/installSummary
```

## Status de instalação possíveis
- `installed` — instalado com sucesso
- `failed` — falha na instalação
- `notInstalled` — não instalado
- `uninstallFailed` — falha na desinstalação
- `pendingInstall` — instalação pendente
- `unknown` — status desconhecido
- `notApplicable` — não aplicável ao device

## Como identificar que foi Intune
- Device aparece em `managedDevices` com `managementAgent = mdm` ou `easMdm`
- App tem `deviceStatuses` com registro de instalação
- No IGAM, o campo `sources` do asset contém "Microsoft Intune"

## Dados necessários no .env
```
AZURE_TENANT_ID=seu-tenant-id
AZURE_CLIENT_ID=seu-client-id
AZURE_CLIENT_SECRET=seu-client-secret
```

## Autenticação (OAuth2 client_credentials)
```
POST https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token
Content-Type: application/x-www-form-urlencoded

grant_type=client_credentials
&client_id={client_id}
&client_secret={client_secret}
&scope=https://graph.microsoft.com/.default
```
