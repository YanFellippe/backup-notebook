import os
import sys
import time
import csv
import logging
import requests
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

DOMAIN        = "agu.is.cloud.invgate.net"
BASE_URL      = f"https://{DOMAIN}/public-api/v2"
TOKEN         = os.getenv("INV_TOKEN", "").strip()
CLIENT_ID     = os.getenv("INV_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("INV_CLIENT_SECRET", "").strip()

TAG_ALVO         = "Instalações - Central Software"
DELAY_REQUISICAO = 3.0
MAX_PAGINAS      = 500
PAGE_SIZE        = 200
ARQUIVO_CSV      = "resultado_tags.csv"

HTTP_ERROS = {
    400: "Requisição inválida (400).",
    401: "Não autorizado (401). Verifique credenciais.",
    403: "Acesso negado (403).",
    404: "Recurso não encontrado (404).",
    429: "Muitas requisições (429).",
    500: "Erro interno no servidor (500).",
    503: "Serviço indisponível (503).",
}

SESSION: requests.Session = None


def validar_credenciais() -> None:
    faltando = [n for n, v in [("INV_CLIENT_ID", CLIENT_ID), ("INV_CLIENT_SECRET", CLIENT_SECRET)] if not v]
    if faltando:
        log.error(f"Credenciais ausentes: {', '.join(faltando)}. Abortando.")
        sys.exit(1)
    log.info("Credenciais carregadas com sucesso.")


def obter_access_token() -> str:
    token_url = f"https://{DOMAIN}/oauth2/token/"
    log.info("Solicitando access token via OAuth2...")
    try:
        resp = requests.post(token_url, data={
            "grant_type": "client_credentials",
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
        }, timeout=30)
        resp.raise_for_status()
        access_token = resp.json().get("access_token")
        if not access_token:
            log.error("Resposta OAuth2 sem 'access_token'.")
            sys.exit(1)
        log.info("Access token obtido com sucesso.")
        return access_token
    except requests.exceptions.HTTPError as e:
        if TOKEN:
            log.warning(f"OAuth2 falhou ({e}). Usando INV_TOKEN como fallback.")
            return TOKEN
        log.error("Nenhum token disponível.")
        sys.exit(1)


def criar_sessao() -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {obter_access_token()}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })
    return session


def get_json(url: str, params: dict = None) -> dict:
    resp = SESSION.get(url, params=params, timeout=30)
    if resp.status_code in HTTP_ERROS:
        log.error(f"{HTTP_ERROS[resp.status_code]} URL: {resp.url}")
        resp.raise_for_status()
    resp.raise_for_status()
    time.sleep(DELAY_REQUISICAO)
    return resp.json()


def paginar(url: str, params: dict = None, descricao: str = "") -> list:
    resultados = []
    params = params or {}
    params.setdefault("page_size", PAGE_SIZE)
    params.setdefault("page", 1)

    for pagina in range(1, MAX_PAGINAS + 1):
        log.info(f"Página {pagina} — {descricao}")
        data = get_json(url, params)

        if "results" in data:
            resultados.extend(data["results"])
            total = data.get("count", "?")
            log.info(f"  → {len(resultados)}/{total} coletados")
            if not data.get("next"):
                break
        elif isinstance(data, list):
            resultados.extend(data)
            break
        else:
            break

        params["page"] += 1

    return resultados


def buscar_id_tag(nome_tag: str) -> int | None:
    log.info("Buscando tag em /tags/...")
    tags = paginar(f"{BASE_URL}/tags/", descricao="tags")
    for tag in tags:
        if nome_tag.lower() in tag.get("name", "").lower():
            log.info(f"Tag encontrada: '{tag['name']}' (ID: {tag['id']})")
            return tag["id"]
    log.warning(f"Tag '{nome_tag}' não encontrada.")
    return None


def buscar_assets_por_tag(tag_id: int) -> list:
    """
    Busca assets filtrados por tag_ids via /assets-lite/detail/.
    A API retorna assets que possuem QUALQUER uma das tags informadas,
    então o count pode ser maior que o esperado se houver sobreposição.
    """
    log.info(f"Buscando assets com tag_id={tag_id} via /assets-lite/detail/...")

    # Verificar count
    r = get_json(f"{BASE_URL}/assets-lite/detail/", {"tag_ids": str(tag_id), "status_behavior": "tracked", "page_size": 1})
    total = r.get("count", 0)
    log.info(f"API reporta {total} assets com tag_ids={tag_id}")

    params = {"tag_ids": str(tag_id), "status_behavior": "tracked"}
    ativos = paginar(f"{BASE_URL}/assets-lite/detail/", params=params, descricao="assets com tag")

    log.info(f"Total coletado: {len(ativos)} assets")
    return ativos


def salvar_csv(ativos: list, arquivo: str) -> None:
    campos = ["id", "asset_type", "name", "serial", "inventory_id",
              "model", "manufacturer", "default_ip", "mac_address",
              "owner_name", "status_name", "location_name"]

    with open(arquivo, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        writer.writeheader()
        for a in ativos:
            owner = a.get("owner") or {}
            status = a.get("status") or {}
            location = a.get("location") or {}
            writer.writerow({
                "id":            a.get("id", ""),
                "asset_type":    a.get("asset_type", ""),
                "name":          a.get("name", ""),
                "serial":        a.get("serial", ""),
                "inventory_id":  a.get("inventory_id", "") or "",
                "model":         a.get("model", ""),
                "manufacturer":  a.get("manufacturer", ""),
                "default_ip":    a.get("default_ip", "") or "",
                "mac_address":   a.get("mac_address", "") or "",
                "owner_name":    owner.get("name", "") if isinstance(owner, dict) else str(owner),
                "status_name":   status.get("name", "") if isinstance(status, dict) else str(status),
                "location_name": location.get("name", "") if isinstance(location, dict) else str(location),
            })
    log.info(f"CSV salvo em: {arquivo}")


def main():
    global SESSION

    validar_credenciais()
    SESSION = criar_sessao()

    log.info(f"Iniciando busca pela tag: '{TAG_ALVO}'")

    tag_id = buscar_id_tag(TAG_ALVO)
    if tag_id is None:
        return

    ativos = buscar_assets_por_tag(tag_id)

    if not ativos:
        log.info("Nenhum asset encontrado.")
        return

    # Exibir primeiros 20 no terminal como amostra
    print(f"\n=== Amostra (primeiros 20 de {len(ativos)}) ===\n")
    print(f"{'ID':<8} {'Tipo':<12} {'Nome':<25} {'Serial':<18} {'Modelo':<20} {'IP':<16} {'Proprietário'}")
    print("-" * 130)

    for a in ativos[:20]:
        owner = a.get("owner") or {}
        owner_name = owner.get("name", "-") if isinstance(owner, dict) else str(owner)
        print(
            f"{str(a.get('id', '')):<8} "
            f"{str(a.get('asset_type', '')):<12} "
            f"{str(a.get('name', '')):<25} "
            f"{str(a.get('serial', '')):<18} "
            f"{str(a.get('model', '')):<20} "
            f"{str(a.get('default_ip', '') or '-'):<16} "
            f"{owner_name}"
        )

    # Salvar tudo no CSV
    salvar_csv(ativos, ARQUIVO_CSV)
    print(f"\nTotal: {len(ativos)} asset(s). Resultado completo salvo em '{ARQUIVO_CSV}'.")


if __name__ == "__main__":
    main()
