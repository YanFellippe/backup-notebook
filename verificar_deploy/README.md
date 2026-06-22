# Verificar Deploy — Identificação de Método de Instalação de Software

## Objetivo

Identificar, para cada software instalado em cada computador do IGAM, se foi instalado
pelo usuário ou por uma automação de deploy, e gerar gráficos com os resultados.

## Fonte de Dados

Apenas a API do InvGate IGAM (sem integrações externas).

## Estratégia de Coleta

### Por que máquinas → softwares?

- São 16.449 máquinas vs 1.180.235 softwares
- Buscar `/installed-software/` sem filtro = 1.18M registros = ~5.900 páginas = inviável
- Buscar `/installed-software/?asset_id=X` por máquina = ~72 softwares/máquina em média
- Assim, cada máquina precisa de ~1 requisição (page_size=200) em vez de milhares

### Fluxo

```
1. GET /computers/?status_behavior=tracked&page_size=200
   → Coleta todos os computer IDs (16.449 máquinas, ~83 páginas)

2. Para cada computer_id:
   GET /installed-software/?asset_id={computer_id}&page_size=200
   → Coleta softwares instalados naquela máquina

3. Classificar cada software como "Usuário" ou "Deploy" baseado em:
   - install_path (caminho de instalação)
   - uninstall_call (comando de desinstalação)

4. Salvar resultado em CSV

5. Gerar gráficos
```

## Critérios de Classificação

### Instalação pelo USUÁRIO (provável)
- `install_path` contém `C:\Users\` ou `AppData`
- Software instalado em perfil específico do usuário

### Instalação por DEPLOY / automação (provável)
- `install_path` contém `C:\Program Files\` ou `C:\Program Files (x86)\`
- `install_path` contém `C:\Windows\`
- `uninstall_call` contém `MsiExec.exe` (instalação via MSI = típico de deploy)
- `install_path` contém `C:\ProgramData\`
- `install_path` vazio ou nulo (muitos deploys não registram path)

### Indeterminado
- Sem `install_path` e sem `uninstall_call` para inferir
- Software de sistema (drivers, updates do Windows)

## Estrutura do Projeto

```
verificar_deploy/
├── README.md              ← Este arquivo
├── config.py              ← Configurações (credenciais, constantes)
├── auth.py                ← Autenticação OAuth2 no IGAM
├── coletar.py             ← Coleta dados: máquinas + softwares instalados
├── classificar.py         ← Classifica cada software (usuário vs deploy)
├── graficos.py            ← Processa CSV e gera dados.json para o frontend
├── main.py                ← Orquestra tudo: coleta → classifica → JSON
├── resultado.csv          ← (gerado) Dados completos
└── frontend/
    ├── index.html         ← Dashboard (abrir no navegador)
    ├── style.css          ← Estilos do dashboard
    ├── charts.js          ← Lógica dos gráficos (Chart.js)
    └── dados.json         ← (gerado) Dados processados para os gráficos
```

## Gráficos (Dashboard HTML interativo)

O resultado é um arquivo `dashboard.html` que abre no navegador com gráficos interativos (Chart.js):

1. Donut — % software instalado por usuário vs deploy vs indeterminado
2. Barras horizontais — Top 20 softwares mais instalados por usuários
3. Barras horizontais — Máquinas com mais softwares instalados pelo usuário
4. Linha do tempo — Instalações por mês (usuário vs deploy)

## Estimativa de Tempo de Execução

- 16.449 máquinas × 1 requisição cada = ~16.449 requisições
- Com delay de 0.3s = ~82 minutos
- Com delay de 0.1s = ~27 minutos
- Recomendação: rodar com delay de 0.2s (~55 min) para não sobrecarregar a API

## Dependências

```
pip install requests python-dotenv pandas
```

## Como Executar

```bash
cd verificar_deploy
python main.py
```

## Variáveis de Ambiente (.env na raiz)

```env
INV_CLIENT_ID=...
INV_CLIENT_SECRET=...
```
