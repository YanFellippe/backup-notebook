import time
import logging
import requests
from config import (
    BASE_URL, DELAY_REQUISICAO, PAGE_SIZE, MAX_PAGINAS,
    FORMAT_TYPES_PERMITIDOS, IGNORAR_VMS, EXIGIR_USUARIO_LOGADO,
)

log = logging.getLogger(__name__)


def get_json(session: requests.Session, url: str, params: dict = None, accept: str = "application/json") -> dict:
    headers = {"Accept": accept}
    resp = session.get(url, params=params, headers=headers, timeout=30)
    resp.raise_for_status()
    time.sleep(DELAY_REQUISICAO)
    return resp.json()


def paginar(session: requests.Session, url: str, params: dict = None, descricao: str = "") -> list:
    """Pagina endpoint padrão REST (count/next/results)."""
    resultados = []
    params = params or {}
    params.setdefault("page_size", PAGE_SIZE)
    params.setdefault("page", 1)

    for pagina in range(1, MAX_PAGINAS + 1):
        data = get_json(session, url, params, accept="application/json")

        if "results" in data:
            pagina_items = data["results"]
            resultados.extend(pagina_items)
            total = data.get("count", "?")
            log.info(f"  {descricao} — página {pagina} — {len(resultados)}/{total}")

            # Para se: página veio vazia, não há próxima, ou já coletou tudo
            if not pagina_items:
                break
            if not data.get("next"):
                break
            if isinstance(total, int) and len(resultados) >= total:
                break
        elif isinstance(data, list):
            resultados.extend(data)
            break
        else:
            break

        params["page"] += 1

    return resultados


def paginar_jsonapi(session: requests.Session, url: str, params: dict = None, descricao: str = "") -> list:
    """Pagina endpoint JSON:API (links/data) usado por /computers/."""
    resultados = []
    params = params or {}
    params.setdefault("page_size", PAGE_SIZE)
    params.setdefault("page", 1)

    for pagina in range(1, MAX_PAGINAS + 1):
        data = get_json(session, url, params, accept="application/vnd.api+json")

        items = data.get("data", [])
        resultados.extend(items)

        meta = items[0].get("meta", {}).get("pagination", {}) if items else {}
        total = meta.get("count", "?")
        log.info(f"  {descricao} — página {pagina} — {len(resultados)}/{total}")

        if not data.get("links", {}).get("next"):
            break

        params["page"] += 1

    return resultados


def coletar_computers(session: requests.Session) -> list:
    """Coleta todos os computers ativos (tracked)."""
    log.info("Coletando lista de computers...")
    computers_raw = paginar_jsonapi(
        session,
        f"{BASE_URL}/computers/",
        params={"status_behavior": "tracked"},
        descricao="computers",
    )

    computers = []
    ignorados = 0
    for c in computers_raw:
        attrs = c.get("attributes", {})

        # Apenas máquinas com status Online (ativas na rede)
        connectivity = (attrs.get("connectivity_status") or "").strip().lower()
        if connectivity != "online":
            ignorados += 1
            continue

        # Ignorar VMs se configurado
        if IGNORAR_VMS and attrs.get("virtual"):
            ignorados += 1
            log.debug(f"  Ignorando VM: {attrs.get('name')} ({attrs.get('virtual')})")
            continue

        # Exigir usuário logado
        if EXIGIR_USUARIO_LOGADO and not (attrs.get("last_logged_user") or "").strip():
            ignorados += 1
            log.debug(f"  Ignorando sem usuário logado: {attrs.get('name')}")
            continue

        # Filtrar por format_type (laptop, desktop, etc.)
        if FORMAT_TYPES_PERMITIDOS:
            format_type = (attrs.get("format_type") or "").strip().lower()
            if format_type not in FORMAT_TYPES_PERMITIDOS:
                ignorados += 1
                log.debug(f"  Ignorando format_type '{attrs.get('format_type')}': {attrs.get('name')}")
                continue

        computers.append({
            "id": int(c["id"]),
            "name": attrs.get("name", ""),
            "serial": attrs.get("serial", ""),
            "inventory_id": attrs.get("inventory_id", ""),
            "last_logged_user": attrs.get("last_logged_user", ""),
        })

    log.info(f"Total de computers coletados: {len(computers)} (ignorados {ignorados} por filtros)")
    return computers


def coletar_softwares_por_computer(session: requests.Session, asset_id: int) -> list:
    """Coleta softwares instalados em um computer específico."""
    return paginar(
        session,
        f"{BASE_URL}/installed-software/",
        params={"asset_id": asset_id},
        descricao=f"sw asset={asset_id}",
    )
