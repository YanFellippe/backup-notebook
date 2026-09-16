import time
import random
import logging
import requests
from config import (
    BASE_URL, PAGE_SIZE, MAX_PAGINAS,
    DELAY_REQUISICAO, JITTER_MAX,
    MAX_TENTATIVAS, BACKOFF_BASE, BACKOFF_MAX,
)
from auth import obter_access_token
import checkpoint

log = logging.getLogger(__name__)

# Status que justificam esperar e tentar de novo (temporários).
STATUS_RETENTAVEIS = {429, 500, 502, 503, 504}


class ApiClient:
    """Cliente HTTP resiliente para a API InvGate.

    - Mantém o token e o renova automaticamente em caso de 401.
    - Respeita um intervalo (com jitter) entre requisições.
    - Faz retry com backoff exponencial em rate limit / erros temporários.
    """

    def __init__(self):
        self.session = requests.Session()
        self._aplicar_token(obter_access_token())

    def _aplicar_token(self, token: str) -> None:
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        })

    def _renovar_token(self) -> None:
        log.warning("Token vencido/inválido (401). Renovando...")
        self._aplicar_token(obter_access_token())

    def _pausa_entre_requisicoes(self) -> None:
        """Intervalo base + jitter, para não criar um padrão robótico
        que a proteção da AWS/WAF possa sinalizar."""
        time.sleep(DELAY_REQUISICAO + random.uniform(0, JITTER_MAX))

    def get_json(self, url: str, params: dict = None,
                 accept: str = "application/json") -> dict:
        """GET com renovação de token, retry/backoff e pausa educada."""
        headers = {"Accept": accept}
        ja_renovou_token = False

        for tentativa in range(1, MAX_TENTATIVAS + 1):
            try:
                resp = self.session.get(url, params=params, headers=headers, timeout=30)
            except requests.exceptions.RequestException as e:
                # Erro de rede/timeout: espera e tenta de novo.
                espera = min(BACKOFF_BASE * (2 ** (tentativa - 1)), BACKOFF_MAX)
                log.warning(f"Erro de rede ({e}). Tentativa {tentativa}/{MAX_TENTATIVAS}. "
                            f"Aguardando {espera:.0f}s...")
                time.sleep(espera)
                continue

            # Token vencido: renova uma vez e repete sem contar tentativa.
            if resp.status_code == 401 and not ja_renovou_token:
                self._renovar_token()
                headers_auth = self.session.headers  # já atualizado
                ja_renovou_token = True
                continue

            # Rate limit / erro temporário: backoff exponencial.
            if resp.status_code in STATUS_RETENTAVEIS:
                # Respeita Retry-After se a API informar.
                retry_after = resp.headers.get("Retry-After")
                if retry_after and retry_after.isdigit():
                    espera = min(float(retry_after), BACKOFF_MAX)
                else:
                    espera = min(BACKOFF_BASE * (2 ** (tentativa - 1)), BACKOFF_MAX)
                log.warning(f"HTTP {resp.status_code} em {url}. "
                            f"Tentativa {tentativa}/{MAX_TENTATIVAS}. "
                            f"Aguardando {espera:.0f}s (backoff)...")
                time.sleep(espera)
                continue

            resp.raise_for_status()
            self._pausa_entre_requisicoes()
            return resp.json()

        raise RuntimeError(f"Falha após {MAX_TENTATIVAS} tentativas: {url}")


def paginar(client: ApiClient, url: str, params: dict = None,
            descricao: str = "") -> list:
    """Pagina endpoint REST padrão (count/next/results). Usado por /tags/."""
    resultados = []
    params = dict(params or {})
    params.setdefault("page_size", PAGE_SIZE)
    params.setdefault("page", 1)

    for pagina in range(1, MAX_PAGINAS + 1):
        data = client.get_json(url, params, accept="application/json")

        if "results" in data:
            items = data["results"]
            resultados.extend(items)
            total = data.get("count", "?")
            log.info(f"  {descricao} — página {pagina} — {len(resultados)}/{total}")
            if not items or not data.get("next"):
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


def paginar_jsonapi(client: ApiClient, url: str, params: dict = None,
                    descricao: str = "", pagina_inicial: int = 1,
                    resultados_iniciais: list = None, on_page=None) -> list:
    """Pagina endpoint JSON:API (links/data). Usado por /computers/.

    pagina_inicial / resultados_iniciais: permitem retomar de um checkpoint.
    on_page(pagina, resultados, total): callback após cada página — usado
    para salvar o checkpoint.
    """
    resultados = list(resultados_iniciais or [])
    params = dict(params or {})
    params.setdefault("page_size", PAGE_SIZE)
    params["page"] = pagina_inicial

    for pagina in range(pagina_inicial, MAX_PAGINAS + 1):
        data = client.get_json(url, params, accept="application/vnd.api+json")
        items = data.get("data", [])
        resultados.extend(items)

        meta = items[0].get("meta", {}).get("pagination", {}) if items else {}
        total = meta.get("count", "?")
        log.info(f"  {descricao} — página {pagina} — {len(resultados)}/{total}")

        tem_proxima = bool(data.get("links", {}).get("next"))

        if on_page:
            # Informa qual seria a PRÓXIMA página a coletar (para retomada).
            proxima = pagina + 1 if tem_proxima else -1
            on_page(proxima, resultados, tem_proxima)

        if not tem_proxima:
            break
        params["page"] += 1

    return resultados


def listar_tags(client: ApiClient) -> list:
    """Retorna todas as tags (id, name)."""
    return paginar(client, f"{BASE_URL}/tags/", descricao="tags")


def _normalizar_computer(c: dict) -> dict:
    attrs = c.get("attributes", {})
    return {
        "id":               int(c["id"]),
        "name":             attrs.get("name", "") or "",
        "inventory_id":     attrs.get("inventory_id", "") or "",
        "serial":           attrs.get("serial", "") or "",
        "format_type":      str(attrs.get("format_type", "") or ""),
        "last_logged_user": attrs.get("last_logged_user", "") or "",
    }


def coletar_computers_por_tag(client: ApiClient, tag_id: int,
                              usar_checkpoint: bool = True) -> list:
    """Coleta os computers de uma Smart Tag, com checkpoint por página.

    Se houver um checkpoint reutilizável, retoma da última página salva.
    A cada página, grava o progresso; ao terminar, limpa o checkpoint.
    """
    log.info(f"Coletando computers da tag_id={tag_id}...")

    pagina_inicial = 1
    brutos_iniciais: list = []

    if usar_checkpoint:
        cp = checkpoint.carregar(tag_id)
        if cp:
            pagina_inicial = cp["proxima_pagina"]
            brutos_iniciais = cp["items"]

    def on_page(proxima_pagina: int, resultados: list, tem_proxima: bool):
        # Salva após cada página. Se não há próxima, marca como concluído.
        checkpoint.salvar(
            tag_id,
            proxima_pagina=proxima_pagina,
            items=resultados,
            concluido=not tem_proxima,
        )

    brutos = paginar_jsonapi(
        client,
        f"{BASE_URL}/computers/",
        params={"tag_ids": str(tag_id)},
        descricao=f"computers tag={tag_id}",
        pagina_inicial=pagina_inicial,
        resultados_iniciais=brutos_iniciais,
        on_page=on_page if usar_checkpoint else None,
    )

    computers = [_normalizar_computer(c) for c in brutos]

    # Coleta da tag concluída: checkpoint não é mais necessário.
    if usar_checkpoint:
        checkpoint.limpar(tag_id)

    log.info(f"  → {len(computers)} computers coletados da tag {tag_id}")
    return computers
