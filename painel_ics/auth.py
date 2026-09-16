import sys
import logging
import requests
from config import DOMAIN, CLIENT_ID, CLIENT_SECRET, TOKEN

log = logging.getLogger(__name__)


def validar_credenciais() -> None:
    faltando = [n for n, v in [("INV_CLIENT_ID", CLIENT_ID),
                               ("INV_CLIENT_SECRET", CLIENT_SECRET)] if not v]
    if faltando:
        log.error(f"Credenciais ausentes: {', '.join(faltando)}. Abortando.")
        sys.exit(1)
    log.info("Credenciais da API carregadas.")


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
        log.info("Access token obtido.")
        return access_token
    except requests.exceptions.HTTPError as e:
        if TOKEN:
            log.warning(f"OAuth2 falhou ({e}). Usando INV_TOKEN como fallback.")
            return TOKEN
        log.error("Nenhum token disponível.")
        sys.exit(1)
