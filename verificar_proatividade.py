import os
import sys
import json
import time
import logging
import requests
from datetime import datetime
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(__file__))

from auth import criar_sessao
from config import BASE_URL, DOMAIN, DELAY_REQUISICAO, FORMAT_TYPES_PERMITIDOS, IGNORAR_VMS, EXIGIR_USUARIO_LOGADO
from coletar import coletar_softwares_por_computer
from whitelist import OBRIGATORIOS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

MAQUINAS_POR_DIA = int(os.getenv("PROATIVIDADE_MAQUINAS_DIA", "20"))
ARQUIVO_CONTROLE = "verificar_deploy/proatividade_controle.json"

TESTE_COMPUTER_ID = int(os.getenv("TESTE_COMPUTER_ID", "0"))

INVGATE_ENV = os.getenv("INVGATE_ENV", "staging")
INVGATE_URLS = {
    "staging": "https://agu-staging.sd.cloud.invgate.net",
    "production": os.getenv("INVGATE_PROD_URL", ""),
}

INVGATE_USERNAME = os.getenv("INVGATE_USERNAME")
INVGATE_API_KEY = os.getenv("INVGATE_API_KEY")
INVGATE_CUSTOMER_ID = int(os.getenv("INVGATE_CUSTOMER_ID", "0"))
INVGATE_CREATOR_ID = int(os.getenv("INVGATE_CREATOR_ID", "0"))
INVGATE_CATEGORY_ID = int(os.getenv("INVGATE_CATEGORY_ID", "0"))
INVGATE_PRIORITY_ID = int(os.getenv("INVGATE_PRIORITY_ID", "2"))
INVGATE_EMAIL_DOMAIN = os.getenv("INVGATE_EMAIL_DOMAIN", "agu.gov.br")


def normalizar(nome: str) -> str:
    return (nome or "").strip().lower()


def _get_base_url() -> str:
    return INVGATE_URLS[INVGATE_ENV]


def _get_auth() -> HTTPBasicAuth:
    return HTTPBasicAuth(INVGATE_USERNAME, INVGATE_API_KEY)


def _url_computador(computer_id: int) -> str:
    return f"https://{DOMAIN}/#/profile/computer/{computer_id}/summary"


def carregar_controle() -> dict:
    if os.path.exists(ARQUIVO_CONTROLE):
        with open(ARQUIVO_CONTROLE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"proxima_pagina": 1, "chamados_abertos": []}


def salvar_controle(controle: dict):
    os.makedirs(os.path.dirname(ARQUIVO_CONTROLE), exist_ok=True)
    with open(ARQUIVO_CONTROLE, "w", encoding="utf-8") as f:
        json.dump(controle, f, ensure_ascii=False, indent=2)


def buscar_usuario_itsm(username: str) -> int | None:
    """Busca o ID do usuário no InvGate ITSM pelo username."""
    if not username or username == "N/A":
        return None

    if "\\" in username:
        username = username.split("\\")[-1]
    elif "/" in username:
        username = username.split("/")[-1]

    username = username.strip()
    if not username:
        return None

    base_url = _get_base_url()
    email = f"{username}@{INVGATE_EMAIL_DOMAIN}"

    try:
        resp = requests.get(
            f"{base_url}/api/v1/users",
            params={"email": email},
            auth=_get_auth(),
            timeout=30,
        )
        resp.raise_for_status()
        usuarios = resp.json()

        if isinstance(usuarios, list) and len(usuarios) > 0:
            for user in usuarios:
                user_email = (user.get("email") or "").strip().lower()
                if user_email == email.lower():
                    user_id = int(user.get("id", 0))
                    if user_id:
                        return user_id

        return None
    except Exception as e:
        log.error(f"  Erro ao buscar usuário '{username}' no ITSM: {e}")
        return None


def verificar_chamado_aberto(computer_id: int, controle: dict) -> bool:
    """Evita duplicidade — verifica se já tem chamado nos últimos 30 dias."""
    hoje = datetime.now().date()
    for chamado in controle.get("chamados_abertos", []):
        if chamado.get("computer_id") == computer_id:
            data_chamado = datetime.fromisoformat(chamado["data"]).date()
            if (hoje - data_chamado).days < 30:
                return True
    return False


def obter_proximas_maquinas(session, controle: dict) -> list:
    """Obtém as próximas N máquinas para verificar."""
    pagina = controle.get("proxima_pagina", 1)
    log.info(f"Buscando {MAQUINAS_POR_DIA} máquinas (página {pagina})...")

    try:
        resp = session.get(
            f"{BASE_URL}/computers/",
            params={
                "status_behavior": "tracked",
                "page": pagina,
                "page_size": MAQUINAS_POR_DIA,
            },
            headers={"Accept": "application/vnd.api+json"},
            timeout=30,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        log.error(f"Erro ao buscar máquinas: {e}")
        return []

    items = data.get("data", [])
    if not items:
        log.info("Fim da lista, voltando para página 1.")
        controle["proxima_pagina"] = 1
        return []

    controle["proxima_pagina"] = (pagina + 1) if data.get("links", {}).get("next") else 1

    computers = []
    for c in items:
        attrs = c.get("attributes", {})
        connectivity = (attrs.get("connectivity_status") or "").strip().lower()
        if connectivity != "online":
            continue
        if IGNORAR_VMS and attrs.get("virtual"):
            continue
        if EXIGIR_USUARIO_LOGADO and not (attrs.get("last_logged_user") or "").strip():
            continue
        if FORMAT_TYPES_PERMITIDOS:
            format_type = (attrs.get("format_type") or "").strip().lower()
            if format_type not in FORMAT_TYPES_PERMITIDOS:
                continue

        computers.append({
            "id": int(c["id"]),
            "name": attrs.get("name", ""),
            "last_logged_user": attrs.get("last_logged_user", ""),
        })

    log.info(f"  {len(computers)} máquinas válidas encontradas.")
    return computers


def verificar_obrigatorios(session, computer_id: int) -> dict:
    """Verifica quais softwares obrigatórios estão instalados na máquina."""
    softwares_raw = coletar_softwares_por_computer(session, computer_id)

    # Normalizar nomes dos softwares instalados
    instalados_norm = set()
    for sw in softwares_raw:
        version = sw.get("version", {})
        program = version.get("program", {})
        nome = program.get("name", "").strip()
        if nome:
            instalados_norm.add(normalizar(nome))

    resultado = []
    for obrig in OBRIGATORIOS:
        obrig_norm = normalizar(obrig)
        # Match parcial: se o nome obrigatório está contido em algum instalado
        encontrado = any(obrig_norm in inst for inst in instalados_norm)
        resultado.append({
            "name": obrig,
            "instalado": encontrado,
        })

    instalados_count = sum(1 for r in resultado if r["instalado"])
    return {
        "detalhes": resultado,
        "instalados": instalados_count,
        "total": len(OBRIGATORIOS),
        "percentual": round((instalados_count / len(OBRIGATORIOS)) * 100) if OBRIGATORIOS else 0,
    }


def _montar_tabela_obrigatorios(detalhes: list) -> str:
    """Gera tabela HTML listando os softwares obrigatórios instalados."""
    instalados = [item for item in detalhes if item["instalado"]]
    linhas = []
    for i, item in enumerate(instalados):
        fundo = "#ffffff" if i % 2 == 0 else "#f7f9fb"
        celula = "padding:11px 16px;border-bottom:1px solid #eceff1;font-size:13px;vertical-align:middle;"
        linhas.append(
            f"<tr style='background-color:{fundo};'>"
            f"<td style='{celula}font-weight:600;'>{item['name']}</td>"
            f"<td style='{celula}text-align:center;'>"
            f"<span style='background:#2ecc71;color:#fff;border-radius:4px;padding:3px 10px;font-size:11px;font-weight:600;'>INSTALADO</span>"
            f"</td></tr>"
        )

    th = (
        "text-align:left;padding:12px 16px;font-size:12px;font-weight:600;"
        "letter-spacing:0.4px;text-transform:uppercase;color:#ffffff;"
    )

    return (
        f"<table role='presentation' style='border-collapse:separate;border-spacing:0;width:100%;"
        f"margin-top:10px;border:1px solid #e0e4e8;border-radius:8px;overflow:hidden;"
        f"box-shadow:0 1px 3px rgba(0,0,0,0.06);'>"
        f"<thead><tr style='background-color:#2c3e50;'>"
        f"<th style='{th}'>Software Obrigatório</th>"
        f"<th style='{th}text-align:center;'>Status</th>"
        f"</tr></thead>"
        f"<tbody>{''.join(linhas)}</tbody>"
        f"</table>"
    )


def abrir_chamado_proatividade(computer: dict, resultado: dict) -> dict:
    """Abre chamado informativo no InvGate ITSM com os softwares obrigatórios instalados."""
    base_url = _get_base_url()

    last_user = computer.get("last_logged_user", "")
    customer_id = buscar_usuario_itsm(last_user) if last_user else None
    if not customer_id:
        customer_id = INVGATE_CUSTOMER_ID

    url_computador = _url_computador(computer["id"])
    tabela = _montar_tabela_obrigatorios(resultado["detalhes"])
    percentual = resultado["percentual"]

    titulo = f"[Proatividade] Softwares obrigatórios instalados - {computer['name']}"

    descricao = (
        f"<div style='font-family:Segoe UI,Arial,sans-serif;max-width:760px;'>"
        f"<h2 style='color:#2980b9;margin:0 0 4px;font-size:20px;'>Relatório proativo — Softwares obrigatórios</h2>"
        f"<p style='color:#90a4ae;margin:0 0 16px;font-size:13px;'>Medição de proatividade das instalações de imagem pela infra</p>"
        f"<hr style='border:none;border-top:2px solid #2980b9;margin:0 0 18px;'>"
        # Barra de progresso
        f"<div style='background:#eceff1;border-radius:8px;overflow:hidden;height:28px;margin:12px 0;'>"
        f"<div style='background:#2ecc71;height:100%;width:{percentual}%;display:flex;align-items:center;justify-content:center;"
        f"font-size:12px;font-weight:700;color:#fff;min-width:60px;'>{percentual}%</div></div>"
        f"<p style='font-size:14px;line-height:1.6;'>"
        f"<strong>{resultado['instalados']}</strong> de <strong>{resultado['total']}</strong> "
        f"softwares obrigatórios encontrados na máquina <strong>{computer['name']}</strong>.</p>"
        # Info da máquina
        f"<div style='background:#f5f7fa;border-radius:8px;padding:12px 16px;margin:14px 0;font-size:13px;'>"
        f"<span style='color:#78909c;'>Usuário logado:</span> "
        f"<strong>{computer.get('last_logged_user', 'N/A')}</strong></div>"
        f"<div style='background:#f5f7fa;border-radius:8px;padding:12px 16px;margin:6px 0 14px;font-size:13px;'>"
        f"<span style='color:#78909c;'>Acessar máquina:</span> "
        f"<a href='{url_computador}' style='color:#1565c0;text-decoration:none;font-weight:600;'>Acessar computador</a></div>"
        # Tabela
        f"<p style='font-size:14px;font-weight:600;margin:18px 0 0;'>Softwares obrigatórios instalados</p>"
        f"{tabela}"
        f"<p style='color:#b0bec5;font-size:12px;margin-top:18px;'>Data da verificação: {datetime.now().strftime('%d/%m/%Y %H:%M')}</p>"
        f"</div>"
    )

    payload = {
        "title": titulo,
        "description": descricao,
        "creator_id": INVGATE_CREATOR_ID,
        "customer_id": customer_id,
        "category_id": INVGATE_CATEGORY_ID,
        "priority_id": INVGATE_PRIORITY_ID,
        "type_id": 1,
    }

    try:
        resp = requests.post(
            f"{base_url}/api/v1/incident",
            json=payload,
            auth=_get_auth(),
            timeout=30,
        )
        resp.raise_for_status()
        resultado_api = resp.json()
        log.info(f"  🎫 Chamado criado: #{resultado_api.get('request_id')}")
        return resultado_api
    except Exception as e:
        log.error(f"  Erro ao abrir chamado para {computer['name']}: {e}")
        return {"status": "ERROR", "info": str(e)}


def executar_verificacao():
    """Executa a verificação proativa de softwares obrigatórios."""
    log.info("=" * 60)
    log.info("Verificação proativa — Softwares obrigatórios")
    log.info(f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    log.info(f"Ambiente ITSM: {INVGATE_ENV}")
    log.info(f"Softwares obrigatórios na lista: {len(OBRIGATORIOS)}")
    log.info("=" * 60)

    controle = carregar_controle()
    session = criar_sessao()

    if TESTE_COMPUTER_ID:
        log.info(f"⚠️  MODO TESTE — Verificando apenas máquina ID: {TESTE_COMPUTER_ID}")
        try:
            resp = session.get(
                f"{BASE_URL}/computers/{TESTE_COMPUTER_ID}/",
                headers={"Accept": "application/vnd.api+json"},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json().get("data", {})
            attrs = data.get("attributes", {})

            maquinas = [{
                "id": int(data["id"]),
                "name": attrs.get("name", f"Computer-{TESTE_COMPUTER_ID}"),
                "last_logged_user": attrs.get("last_logged_user", ""),
            }]
            log.info(f"  Máquina: {maquinas[0]['name']}")
        except Exception as e:
            log.error(f"  Erro ao buscar máquina {TESTE_COMPUTER_ID}: {e}")
            return
    else:
        maquinas = obter_proximas_maquinas(session, controle)

    if not maquinas:
        log.warning("Nenhuma máquina encontrada.")
        return

    log.info(f"Verificando {len(maquinas)} máquinas...")

    total_chamados = 0
    total_ignorados = 0

    for i, computer in enumerate(maquinas, 1):
        log.info(f"[{i}/{len(maquinas)}] {computer['name']} (ID: {computer['id']})")

        if not TESTE_COMPUTER_ID and verificar_chamado_aberto(computer["id"], controle):
            log.info("  ⏭️  Chamado recente. Ignorando.")
            total_ignorados += 1
            continue

        try:
            resultado = verificar_obrigatorios(session, computer["id"])
        except Exception as e:
            log.warning(f"  Erro ao coletar: {e}")
            continue

        log.info(f"  📊 Cobertura: {resultado['instalados']}/{resultado['total']} ({resultado['percentual']}%)")

        # Abre chamado informativo com os softwares obrigatórios encontrados
        resp_chamado = abrir_chamado_proatividade(computer, resultado)
        if resp_chamado.get("request_id"):
            total_chamados += 1
            controle["chamados_abertos"].append({
                "data": datetime.now().isoformat(),
                "computer_id": computer["id"],
                "computer_name": computer["name"],
                "request_id": resp_chamado.get("request_id"),
                "percentual": resultado["percentual"],
                "instalados": resultado["instalados"],
            })

        time.sleep(DELAY_REQUISICAO)

    salvar_controle(controle)
    log.info("")
    log.info("=" * 60)
    log.info("Verificação concluída.")
    log.info(f"  Chamados abertos (relatórios): {total_chamados}")
    log.info(f"  Ignoradas (chamado recente): {total_ignorados}")
    log.info("=" * 60)


if __name__ == "__main__":
    executar_verificacao()
