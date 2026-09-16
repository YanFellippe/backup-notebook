-- Dimensão: cada IC (computer) conhecido, com seu último estado visto.
CREATE TABLE IF NOT EXISTS ic (
    id              BIGINT PRIMARY KEY,          -- id do /computers/
    name            TEXT        NOT NULL DEFAULT '',
    inventory_id    TEXT        NOT NULL DEFAULT '',
    serial          TEXT        NOT NULL DEFAULT '',
    format_type     TEXT        NOT NULL DEFAULT '',
    primeira_coleta TIMESTAMPTZ NOT NULL DEFAULT now(),
    ultima_coleta   TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Cabeçalho de cada coleta (1 linha por execução).
CREATE TABLE IF NOT EXISTS coleta_snapshot (
    id                BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    coletado_em       TIMESTAMPTZ NOT NULL DEFAULT now(),
    qtd_inventariados INTEGER     NOT NULL DEFAULT 0,
    qtd_monitorados   INTEGER     NOT NULL DEFAULT 0,
    ics_validos_pct   NUMERIC(6,2)
);

-- Fato: presença de cada IC em cada painel, por snapshot.
CREATE TABLE IF NOT EXISTS ic_snapshot (
    snapshot_id     BIGINT  NOT NULL REFERENCES coleta_snapshot(id) ON DELETE CASCADE,
    ic_id           BIGINT  NOT NULL REFERENCES ic(id),
    inventariado    BOOLEAN NOT NULL DEFAULT FALSE,  -- pertence à tag Painel-ICs-inventariados
    monitorado      BOOLEAN NOT NULL DEFAULT FALSE,  -- pertence à tag Painel-ICs-monitorados
    PRIMARY KEY (snapshot_id, ic_id)
);

CREATE INDEX IF NOT EXISTS idx_ic_snapshot_snapshot ON ic_snapshot (snapshot_id);
CREATE INDEX IF NOT EXISTS idx_coleta_snapshot_data ON coleta_snapshot (coletado_em DESC);

-- =====================================================================
-- VIEWS — estado ATUAL (baseado no último snapshot)
-- =====================================================================
-- A tabela `ic` é um acumulado histórico: um ativo que saiu da tag ou
-- virou "não monitorado" continua lá (UPSERT nunca remove). Para saber
-- o que está na tag AGORA, a fonte da verdade é o ÚLTIMO snapshot.
-- =====================================================================

-- Aponta para o snapshot mais recente (por data de coleta).
CREATE OR REPLACE VIEW vw_ultimo_snapshot AS
SELECT id, coletado_em, qtd_inventariados, qtd_monitorados, ics_validos_pct
FROM coleta_snapshot
ORDER BY coletado_em DESC, id DESC
LIMIT 1;

-- Estado atual de cada IC: quem está nos painéis no último snapshot,
-- já com os dados cadastrais vindos da dimensão `ic`.
-- Só aparecem aqui os ativos presentes na coleta mais recente —
-- ativos que saíram da tag NÃO entram nesta view.
CREATE OR REPLACE VIEW vw_ic_estado_atual AS
SELECT
    i.id,
    i.name,
    i.inventory_id,
    i.serial,
    i.format_type,
    s.inventariado,
    s.monitorado,
    us.coletado_em AS snapshot_em
FROM vw_ultimo_snapshot us
JOIN ic_snapshot s ON s.snapshot_id = us.id
JOIN ic          i ON i.id = s.ic_id;

-- Resumo pronto do painel (último snapshot): totais e percentual.
CREATE OR REPLACE VIEW vw_painel_atual AS
SELECT
    coletado_em,
    qtd_inventariados,
    qtd_monitorados,
    ics_validos_pct
FROM vw_ultimo_snapshot;

-- Ativos que "saíram": estão na dimensão `ic` (já foram vistos um dia)
-- mas NÃO aparecem no último snapshot. Útil para auditar quem deixou
-- de ser monitorado / saiu da tag.
CREATE OR REPLACE VIEW vw_ic_ausentes_ultimo_snapshot AS
SELECT
    i.id,
    i.name,
    i.inventory_id,
    i.serial,
    i.ultima_coleta
FROM ic i
WHERE NOT EXISTS (
    SELECT 1
    FROM vw_ultimo_snapshot us
    JOIN ic_snapshot s ON s.snapshot_id = us.id
    WHERE s.ic_id = i.id
);
