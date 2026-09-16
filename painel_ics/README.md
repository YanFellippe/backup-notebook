# Painel de ICs válidos

Coleta via API InvGate e armazena em PostgreSQL local os ICs das duas
Smart Tags de painel, calculando o percentual de "ICs válidos".

## Fórmula (provisória)

```
ICs Válidos (%) = Qtd. ICs inventariados / Qtd. ICs monitorados x 100
```

> Fórmula acordada como provisória. Se o resultado não fizer sentido
> (ex.: passar de 100%), reavaliar para `válidos / monitorados x 100`.

## Estrutura

| Arquivo | Responsabilidade |
|---|---|
| `config.py` | Configurações; lê credenciais do `.env` |
| `auth.py` | Autenticação OAuth2 na API InvGate |
| `coletar.py` | Cliente resiliente, paginação e coleta por Smart Tag |
| `checkpoint.py` | Salva/retoma o progresso da coleta por página |
| `schema.sql` | DDL das tabelas (snapshots datados) |
| `db.py` | Acesso ao PostgreSQL; escrita transacional |
| `descobrir_tags.py` | Descobre os IDs das tags dos painéis |
| `main.py` | Orquestra coleta + gravação + cálculo |

## Modelo de dados

- `ic` — dimensão: cada IC conhecido (UPSERT, guarda último estado).
- `coleta_snapshot` — cabeçalho: 1 linha por execução, com data e totais.
- `ic_snapshot` — fato: presença de cada IC nos painéis, por snapshot.

Cada execução é um **snapshot datado e imutável**, permitindo acompanhar
a movimentação do ciclo de vida ao longo do tempo (o que sai de
"monitorado" simplesmente deixa de aparecer no snapshot seguinte).

### `ic` é histórico, não estado atual

A tabela `ic` usa UPSERT e **nunca remove** — é um acumulado de todos os
ativos já vistos. A deduplicação é pelo **`id` do ativo** (chave primária),
não pelo IP. Para saber o que está nas tags **agora**, use as views:

| View | O que retorna |
|---|---|
| `vw_painel_atual` | Totais e percentual do último snapshot |
| `vw_ic_estado_atual` | ICs presentes no último snapshot, com flags `inventariado`/`monitorado` e dados cadastrais |
| `vw_ic_ausentes_ultimo_snapshot` | ICs já conhecidos que **não** vieram no último snapshot (saíram da tag / viraram "não monitorado") |
| `vw_ultimo_snapshot` | Aponta para o snapshot mais recente (base das demais) |

Exemplos:
```sql
-- Números atuais do painel
SELECT * FROM vw_painel_atual;

-- Ativos que saíram do monitoramento desde a última vez que apareceram
SELECT * FROM vw_ic_ausentes_ultimo_snapshot;
```

## Segurança dos dados

- Credenciais (API e senha do banco) ficam só no `.env`, fora do git.
- Cada snapshot é gravado em **uma transação única**: se falhar no meio,
  faz rollback e não deixa dados parciais.
- ICs usam UPSERT (`ON CONFLICT`) para não duplicar.

## Como usar

1. Instale as dependências:
   ```powershell
   pip install -r requirements.txt
   ```
2. Confira o `.env` (credenciais da API, senha do PostgreSQL e os IDs
   das tags). Para (re)descobrir os IDs das tags:
   ```powershell
   python descobrir_tags.py
   ```
3. Rode a coleta:
   ```powershell
   python main.py
   ```
4. Visualize o painel no navegador:
   ```powershell
   python servidor.py
   ```
   Abra http://localhost:5000 — mostra o percentual de ICs válidos, os
   totais e o histórico de coletas. Os dados vêm das views do PostgreSQL
   (`vw_painel_atual` e `coleta_snapshot`), então basta atualizar a página
   após cada nova coleta.

## Resiliência da coleta (importante)

O volume é alto (~12 mil ICs por tag) e a coleta é longa. Rodar tudo de
uma vez, rápido, causa dois problemas: o **token OAuth2 vence no meio** e
a **AWS pode bloquear o IP** por excesso de requisições. Por isso o
`ApiClient` (em `coletar.py`) trata isso na raiz:

- **Intervalo com jitter** entre cada página (`DELAY_REQUISICAO` +
  aleatório até `JITTER_MAX`) — evita padrão robótico que dispara o WAF.
- **Renovação automática do token**: ao receber `401`, reautentica e
  repete a requisição, sem perder o progresso.
- **Retry com backoff exponencial** em `429` (rate limit) e `5xx`,
  respeitando o header `Retry-After` quando presente.

- **Checkpoint por página**: o progresso é salvo em `checkpoints/tag_<id>.json`
  após cada página. Se a coleta cair (token, rede, block de IP), a próxima
  execução **retoma da página seguinte**, reaproveitando o que já baixou —
  não recomeça os ~12 mil ICs do zero. Ao concluir a tag, o checkpoint é
  removido automaticamente. A escrita é atômica (temp + rename), então um
  crash no meio da gravação não corrompe o arquivo.

Esses parâmetros ficam em `config.py`:

| Parâmetro | Padrão | O que faz |
|---|---|---|
| `DELAY_REQUISICAO` | 1.5s | Intervalo base entre páginas |
| `JITTER_MAX` | 1.0s | Aleatório somado ao intervalo |
| `MAX_TENTATIVAS` | 5 | Tentativas antes de desistir |
| `BACKOFF_BASE` | 5.0s | 1ª espera; dobra a cada retry |
| `BACKOFF_MAX` | 120s | Teto de espera por tentativa |

## Observações

- Com o ritmo seguro, a coleta completa leva **vários minutos** (é de
  propósito). Rode direto no terminal e deixe concluir — não use timeouts
  curtos. Para agendar, use o Agendador de Tarefas do Windows.
- Requer PostgreSQL local rodando. O database e as tabelas são criados
  automaticamente na primeira execução.
