import os
import sys
import time
import csv
import logging
import requests
from dotenv import load_dotenv
from tabulate import tabulate

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

DOMAIN        = "agu.is.cloud.invgate.net"
BASE_URL      = f"https://{DOMAIN}/public-api/v2"
CLIENT_ID     = os.getenv("INV_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("INV_CLIENT_SECRET", "").strip()
TOKEN         = os.getenv("INV_TOKEN", "").strip()

TAG_ID = 430
TAG_NOME = "Instalações - Central Software"

OBRIGATORIOS = [
    "Trend Micro Apex One Security Agent",
    "InvGate Asset Management Agent",
    "LogMeIn123",
    "CutePDF Writer",
    "Adobe Acrobat",
    "Microsoft 365 Apps para Grandes Empresas (pt-br)",
]

DELAY_ENTRE_MAQUINAS = 1.0
MAX_PAGINAS      = 500
PAGE_SIZE        = 100
ARQUIVO_CSV      = "resultado_softwares_obrigatorios.csv"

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


def get_json(url: str, params: dict = None) -> dict | list | None:
    """Faz GET com retry automático em caso de rate limit (429)."""
    max_retries = 5
    for tentativa in range(max_retries):
        resp = SESSION.get(url, params=params, timeout=30)
        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", 10))
            log.warning(f"Rate limit (429). Aguardando {wait}s... (tentativa {tentativa+1}/{max_retries})")
            time.sleep(wait)
            continue
        if resp.status_code == 404:
            log.warning(f"Recurso não encontrado (404): {resp.url}")
            return None
        resp.raise_for_status()
        return resp.json()
    log.error("Rate limit persistente. Abortando requisição.")
    return None


def paginar(url: str, params: dict = None, descricao: str = "") -> list:
    resultados = []
    params = params or {}
    params.setdefault("page_size", PAGE_SIZE)
    params.setdefault("page", 1)

    for pagina in range(1, MAX_PAGINAS + 1):
        log.info(f"  Página {pagina} — {descricao}")
        data = get_json(url, params)

        if data is None:
            break

        if isinstance(data, dict) and "results" in data:
            novos = data["results"]
            if not novos:
                break
            resultados.extend(novos)
            total = data.get("count", "?")
            log.info(f"    → {len(resultados)}/{total} coletados")
            if not data.get("next"):
                break
        elif isinstance(data, list):
            resultados.extend(data)
            break
        else:
            break

        params["page"] += 1

    return resultados


def buscar_assets_por_tag(tag_id: int) -> list:
    """Busca assets com a tag especificada."""
    log.info(f"Buscando assets com tag_id={tag_id}...")
    params = {"tag_ids": str(tag_id), "status_behavior": "tracked"}
    ativos = paginar(f"{BASE_URL}/assets-lite/detail/", params=params, descricao="assets com tag")
    log.info(f"Total: {len(ativos)} assets encontrados.")
    return ativos


def buscar_softwares_asset(asset_id: int) -> list:
    """
    Busca softwares instalados em um asset via GET /installed-software/?asset_id={id}.
    Retorna lista de nomes de programas instalados.
    """
    url = f"{BASE_URL}/installed-software/"
    params = {"asset_id": asset_id, "page_size": PAGE_SIZE}
    softwares = paginar(url, params=params, descricao=f"softwares do asset {asset_id}")

    nomes = []
    for sw in softwares:
        version = sw.get("version") or {}
        program = version.get("program") or {}
        nome = program.get("name", "")
        if nome:
            nomes.append(nome)

    log.info(f"    {len(nomes)} programas encontrados no asset {asset_id}")
    return nomes


def verificar_obrigatorios(softwares_instalados: list) -> dict:
    """
    Compara softwares instalados com a whitelist usando lógica 'contém'.
    softwares_instalados agora é uma lista de strings (nomes dos programas).
    Verifica nos dois sentidos:
      - se o nome da whitelist está contido no nome instalado
      - se o nome instalado está contido no nome da whitelist
    """
    nomes_lower = [nome.lower() for nome in softwares_instalados if nome]

    resultado = {}
    for obrigatorio in OBRIGATORIOS:
        obrig_lower = obrigatorio.lower()
        encontrado = any(
            obrig_lower in nome or nome in obrig_lower
            for nome in nomes_lower
        )
        resultado[obrigatorio] = encontrado

    return resultado


def salvar_csv(resultados: list, arquivo: str) -> None:
    """Salva o resultado em CSV."""
    campos = ["asset_id", "asset_name", "owner"] + OBRIGATORIOS + ["total_instalados", "total_faltando"]

    with open(arquivo, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=campos, delimiter=";")
        writer.writeheader()
        for r in resultados:
            writer.writerow(r)

    log.info(f"CSV salvo em: {arquivo}")


def main():
    global SESSION

    validar_credenciais()
    SESSION = criar_sessao()

    log.info(f"Buscando máquinas com tag '{TAG_NOME}' (ID: {TAG_ID})...")

    assets = buscar_assets_por_tag(TAG_ID)

    if not assets:
        log.info("Nenhum asset encontrado com essa tag.")
        return

    log.info(f"\n{'='*80}")
    log.info(f"Verificando softwares obrigatórios em {len(assets)} máquinas...")
    log.info(f"{'='*80}\n")

    resultados = []
    maquinas_com_falta = 0

    for i, asset in enumerate(assets, 1):
        asset_id = asset.get("id")
        asset_name = asset.get("name", "Sem nome")
        owner = asset.get("owner") or {}
        owner_name = owner.get("name", "-") if isinstance(owner, dict) else str(owner)

        log.info(f"[{i}/{len(assets)}] Verificando: {asset_name} (ID: {asset_id})")

        if i > 1:
            time.sleep(DELAY_ENTRE_MAQUINAS)

        softwares = buscar_softwares_asset(asset_id)
        verificacao = verificar_obrigatorios(softwares)

        instalados = sum(1 for v in verificacao.values() if v)
        faltando = sum(1 for v in verificacao.values() if not v)

        if faltando > 0:
            maquinas_com_falta += 1

        linha = {
            "asset_id": asset_id,
            "asset_name": asset_name,
            "owner": owner_name,
            "total_instalados": instalados,
            "total_faltando": faltando,
        }
        for sw, presente in verificacao.items():
            linha[sw] = "SIM" if presente else "NÃO"

        resultados.append(linha)

    print(f"\n{'='*80}")
    print(f"RESUMO - Softwares Obrigatórios")
    print(f"Tag: {TAG_NOME} | Máquinas verificadas: {len(assets)}")
    print(f"{'='*80}\n")

    # Tabela resumo
    tabela_resumo = []
    for r in resultados:
        tabela_resumo.append([
            r["asset_name"],
            r["owner"],
            f"{r['total_instalados']}/{len(OBRIGATORIOS)}",
            r["total_faltando"],
        ])

    print(tabulate(
        tabela_resumo,
        headers=["Máquina", "Proprietário", "Instalados", "Faltando"],
        tablefmt="fancy_grid",
    ))

    print(f"\n{'='*80}")
    print(f"MÁQUINAS COM SOFTWARES FALTANDO: {maquinas_com_falta}/{len(assets)}")
    print(f"{'='*80}\n")

    tabela_detalhe = []
    for r in resultados:
        if r["total_faltando"] > 0:
            faltantes = [sw for sw in OBRIGATORIOS if r[sw] == "NÃO"]
            tabela_detalhe.append([
                r["asset_name"],
                r["owner"],
                "\n".join(f"❌ {sw}" for sw in faltantes),
            ])

    if tabela_detalhe:
        print(tabulate(
            tabela_detalhe,
            headers=["Máquina", "Proprietário", "Softwares Faltando"],
            tablefmt="fancy_grid",
        ))

    salvar_csv(resultados, ARQUIVO_CSV)
    print(f"\nResultado completo salvo em '{ARQUIVO_CSV}'.")


if __name__ == "__main__":
    main()
