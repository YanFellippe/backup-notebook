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

FILTRO_TAG       = "REDE DE DADOS-"
DELAY_REQUISICAO = 3.0
MAX_PAGINAS      = 500
PAGE_SIZE        = 200
ARQUIVO_CSV      = "tags_rede_dados.csv"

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


def buscar_tags_rede_dados() -> list:
    """
    Busca todas as tags da API e filtra aquelas cujo nome
    contenha 'REDE DE DADOS-'.
    Retorna lista de dicts com 'id' e 'name'.
    """
    log.info(f"Buscando todas as tags para filtrar por '{FILTRO_TAG}'...")
    todas_tags = paginar(f"{BASE_URL}/tags/", descricao="tags")

    filtradas = []
    for tag in todas_tags:
        nome = tag.get("name", "")
        if FILTRO_TAG.lower() in nome.lower():
            filtradas.append({"id": tag.get("id"), "name": nome})

    log.info(f"Tags encontradas com '{FILTRO_TAG}': {len(filtradas)}")
    return filtradas


def salvar_csv(tags: list, arquivo: str) -> None:
    campos = ["id", "name"]

    with open(arquivo, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        writer.writeheader()
        for tag in tags:
            writer.writerow({
                "id":   tag["id"],
                "name": tag["name"],
            })
    log.info(f"CSV salvo em: {arquivo}")


def main():
    global SESSION

    validar_credenciais()
    SESSION = criar_sessao()

    tags = buscar_tags_rede_dados()

    if not tags:
        log.info("Nenhuma tag com 'REDE DE DADOS-' encontrada.")
        return

    # Exibir no terminal
    print(f"\n=== Tags encontradas: {len(tags)} ===\n")
    print(f"{'ID':<10} {'Nome'}")
    print("-" * 60)
    for tag in tags:
        print(f"{str(tag['id']):<10} {tag['name']}")

    # Salvar CSV
    salvar_csv(tags, ARQUIVO_CSV)
    print(f"\nTotal: {len(tags)} tag(s). Resultado salvo em '{ARQUIVO_CSV}'.")


if __name__ == "__main__":
    main()
