import sys
import logging

import config
from auth import validar_credenciais
from coletar import ApiClient, coletar_computers_por_tag
from db import garantir_database, aplicar_schema, salvar_snapshot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def validar_tags() -> None:
    faltando = []
    if config.TAG_ID_INVENTARIADOS is None:
        faltando.append("TAG_ID_INVENTARIADOS")
    if config.TAG_ID_MONITORADOS is None:
        faltando.append("TAG_ID_MONITORADOS")
    if faltando:
        log.error(f"IDs de tag ausentes no .env: {', '.join(faltando)}. "
                  f"Rode 'python descobrir_tags.py' para obtê-los.")
        sys.exit(1)


def main():
    validar_credenciais()
    validar_tags()

    # 1) Preparar banco
    log.info("Preparando PostgreSQL...")
    garantir_database()
    aplicar_schema()

    # 2) Coletar da API (cliente resiliente: renova token e faz backoff)
    client = ApiClient()
    log.info(f"Coletando painel INVENTARIADOS (tag {config.TAG_ID_INVENTARIADOS})...")
    inventariados = coletar_computers_por_tag(client, config.TAG_ID_INVENTARIADOS)
    log.info(f"Coletando painel MONITORADOS (tag {config.TAG_ID_MONITORADOS})...")
    monitorados = coletar_computers_por_tag(client, config.TAG_ID_MONITORADOS)

    # 3) Persistir snapshot
    resumo = salvar_snapshot(inventariados, monitorados)

    # 4) Resultado
    pct = resumo["ics_validos_pct"]
    pct_str = f"{pct:.2f}%" if pct is not None else "N/A (sem monitorados)"
    print("\n" + "=" * 50)
    print("  PAINEL DE ICs VÁLIDOS — RESULTADO DA COLETA")
    print("=" * 50)
    print(f"  Snapshot ID .......... {resumo['snapshot_id']}")
    print(f"  ICs inventariados .... {resumo['qtd_inventariados']}")
    print(f"  ICs monitorados ...... {resumo['qtd_monitorados']}")
    print(f"  ICs válidos (%) ...... {pct_str}")
    print("=" * 50)
    print("  Fórmula: inventariados / monitorados x 100")
    print(f"  Dados salvos no banco '{config.PG_DBNAME}'.")
    print()


if __name__ == "__main__":
    main()
