import os
import logging
import psycopg
from config import pg_conninfo, PG_DBNAME

log = logging.getLogger(__name__)


def garantir_database() -> None:
    """Cria o database do painel caso ainda não exista.

    Conecta na base administrativa 'postgres' porque não é possível
    criar um database de dentro dele mesmo.
    """
    with psycopg.connect(pg_conninfo(dbname="postgres"), autocommit=True) as conn:
        existe = conn.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", (PG_DBNAME,)
        ).fetchone()
        if existe:
            log.info(f"Database '{PG_DBNAME}' já existe.")
            return
        # Nome do DB vem de config (não de entrada externa); ainda assim
        # usamos identificador seguro via psycopg.sql.
        from psycopg import sql
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(PG_DBNAME)))
        log.info(f"Database '{PG_DBNAME}' criado.")


def aplicar_schema() -> None:
    """Executa o schema.sql (idempotente — usa IF NOT EXISTS)."""
    caminho = os.path.join(os.path.dirname(__file__), "schema.sql")
    with open(caminho, encoding="utf-8") as f:
        ddl = f.read()
    with psycopg.connect(pg_conninfo()) as conn:
        conn.execute(ddl)
        conn.commit()
    log.info("Schema aplicado.")


def salvar_snapshot(inventariados: list, monitorados: list) -> dict:
    """Grava um snapshot completo numa única transação.

    inventariados / monitorados: listas de dicts de computers
    (saída de coletar_computers_por_tag).

    Retorna dict com o resumo (qtds e percentual) já persistido.
    """
    # Consolidar todos os ICs vistos nesta coleta (união das duas tags)
    por_id: dict[int, dict] = {}
    ids_inventariados: set[int] = set()
    ids_monitorados: set[int] = set()

    for c in inventariados:
        por_id[c["id"]] = c
        ids_inventariados.add(c["id"])
    for c in monitorados:
        por_id.setdefault(c["id"], c)
        ids_monitorados.add(c["id"])

    qtd_inv = len(ids_inventariados)
    qtd_mon = len(ids_monitorados)
    # Fórmula acordada (provisória): inventariados / monitorados * 100
    pct = round(qtd_inv / qtd_mon * 100, 2) if qtd_mon else None

    with psycopg.connect(pg_conninfo()) as conn:
        try:
            with conn.transaction():
                # 1) UPSERT dimensão de ICs
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO ic (id, name, inventory_id, serial, format_type,
                                        primeira_coleta, ultima_coleta)
                        VALUES (%(id)s, %(name)s, %(inventory_id)s, %(serial)s,
                                %(format_type)s, now(), now())
                        ON CONFLICT (id) DO UPDATE SET
                            name          = EXCLUDED.name,
                            inventory_id  = EXCLUDED.inventory_id,
                            serial        = EXCLUDED.serial,
                            format_type   = EXCLUDED.format_type,
                            ultima_coleta = now()
                        """,
                        list(por_id.values()),
                    )

                # 2) Cabeçalho do snapshot
                snapshot_id = conn.execute(
                    """
                    INSERT INTO coleta_snapshot
                        (qtd_inventariados, qtd_monitorados, ics_validos_pct)
                    VALUES (%s, %s, %s)
                    RETURNING id
                    """,
                    (qtd_inv, qtd_mon, pct),
                ).fetchone()[0]

                # 3) Fato: presença de cada IC nos painéis
                linhas = [
                    {
                        "snapshot_id": snapshot_id,
                        "ic_id": ic_id,
                        "inventariado": ic_id in ids_inventariados,
                        "monitorado": ic_id in ids_monitorados,
                    }
                    for ic_id in por_id
                ]
                with conn.cursor() as cur:
                    cur.executemany(
                        """
                        INSERT INTO ic_snapshot
                            (snapshot_id, ic_id, inventariado, monitorado)
                        VALUES (%(snapshot_id)s, %(ic_id)s,
                                %(inventariado)s, %(monitorado)s)
                        """,
                        linhas,
                    )
            log.info(f"Snapshot {snapshot_id} salvo com sucesso.")
        except Exception:
            log.exception("Falha ao salvar snapshot — rollback aplicado.")
            raise

    return {
        "snapshot_id": snapshot_id,
        "qtd_inventariados": qtd_inv,
        "qtd_monitorados": qtd_mon,
        "ics_validos_pct": pct,
    }
