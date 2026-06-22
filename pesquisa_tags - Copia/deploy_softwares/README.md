# Cruzamento de Dados — Identificação de Método de Deploy

## Objetivo

Identificar, para cada software instalado em cada computador, qual foi o método de deploy utilizado (GPO, Intune, SCCM ou Manual), cruzando dados do InvGate IGAM com as ferramentas de distribuição.

## Identificador Comum

O campo usado para cruzar dados entre todas as fontes é o **hostname** (nome do computador):

| Fonte   | Campo                  | Exemplo              |
|---------|------------------------|----------------------|
| IGAM    | `name` (asset)         | MDFGABAGU13290825    |
| Intune  | `deviceName` (Graph)   | MDFGABAGU13290825    |
| SCCM    | `Name0` (SQL)          | MDFGABAGU13290825    |
| GPO/AD  | `cn` (Computer object) | MDFGABAGU13290825    |

**Importante:** normalizar o hostname antes de cruzar — uppercase, sem sufixo de domínio.

## Fluxo de Cruzamento

```
┌─────────────────────────────────────────────┐
│  1. IGAM (base central)                     │
│     GET /assets-lite/detail/?tag_ids=XX     │
│     GET /installed-software/?asset_id=XX    │
│     Resultado: hostname + lista de software │
└──────────────────┬──────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────┐
│  2. Para cada software, consultar na ordem: │
│                                             │
│  ┌─ Intune (Graph API)                      │
│  │  deviceName + appDisplayName             │
│  │  Se status = installed → "Intune"        │
│  │                                          │
│  ├─ SCCM (SQL ou AdminService)              │
│  │  ComputerName + ApplicationName          │
│  │  Se StatusType = 1 → "SCCM"             │
│  │                                          │
│  ├─ GPO (PowerShell/Registro)               │
│  │  InstallSource contém SYSVOL → "GPO"    │
│  │                                          │
│  └─ Nenhum match → "Manual"                │
└──────────────────┬──────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────┐
│  3. Resultado final                         │
│     hostname | software | versão | método   │
│     Exportar CSV + aplicar tags no IGAM     │
└─────────────────────────────────────────────┘
```

## Ordem de Prioridade

Consultar sempre nesta ordem e parar no primeiro match:

1. **Intune** — mais confiável, tem status detalhado por device/app
2. **SCCM** — segundo mais confiável, tem logs de deployment
3. **GPO** — verificável pelo InstallSource no registro
4. **Manual** — tudo que não bateu com nenhuma fonte acima

## Normalização de Dados

### Hostname
```python
hostname = asset["name"].upper().split(".")[0].strip()
```

### Nome do software
```python
software = installed["name"].strip().lower()
```

Cada fonte pode registrar o nome do software com variações:
- IGAM: "Microsoft 365 Apps for enterprise"
- Intune: "Microsoft 365 Apps"
- SCCM: "Microsoft Office 365 ProPlus"

Usar comparação parcial (contains) ou manter um dicionário de aliases.

## Cuidados para Não Confundir Dados

1. **Sempre normalizar** hostname e nome do software antes de comparar
2. **Parar no primeiro match** — não continuar consultando outras fontes após encontrar
3. **Usar data de instalação como desempate** se o mesmo software aparecer em mais de uma fonte
4. **Não assumir que ausência = manual** sem antes consultar todas as fontes disponíveis
5. **Tratar software sem correspondência** separadamente — pode ser software que não é gerenciado

## Estrutura de Dados Sugerida

```json
{
  "hostname": "MDFGABAGU13290825",
  "igam_asset_id": 125816,
  "software": "Microsoft 365 Apps",
  "version": "16.0.17928",
  "deploy_method": "Intune",
  "source_detail": "status=installed, assignment=required",
  "install_date": "2026-03-15"
}
```

## Credenciais Necessárias (.env)

```env
# IGAM (já configurado)
INV_CLIENT_ID=...
INV_CLIENT_SECRET=...

# Intune (Microsoft Graph)
AZURE_TENANT_ID=...
AZURE_CLIENT_ID=...
AZURE_CLIENT_SECRET=...

# SCCM (SQL ou AdminService)
SCCM_SERVER=...
SCCM_DB_SERVER=...
SCCM_DB_NAME=...
SCCM_DB_USER=...
SCCM_DB_PASSWORD=...

# Active Directory (GPO)
AD_DOMAIN=...
AD_SERVER=...
AD_USER=...
AD_PASSWORD=...
```

## Ordem de Implementação Sugerida

1. Começar com **Intune** — provavelmente já integrado (aparece no `sources` dos assets do IGAM)
2. Adicionar **SCCM** — se a organização usa
3. Adicionar **GPO** — requer acesso remoto ao registro dos computadores
4. **Manual** vem de graça — é tudo que sobrar

## Documentação por Método

- [GPO](gpo.md) — consulta via PowerShell/AD
- [Intune](intune.md) — consulta via Microsoft Graph API
- [SCCM](sccm.md) — consulta via SQL ou AdminService
- [Manual](manual.md) — identificação por exclusão
