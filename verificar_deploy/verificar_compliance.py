import os
import sys
import json
import time
import logging
import requests
import schedule
from datetime import datetime
from requests.auth import HTTPBasicAuth
from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, os.path.dirname(__file__))

from auth import criar_sessao
from config import BASE_URL, DOMAIN, DELAY_REQUISICAO, FORMAT_TYPES_PERMITIDOS, IGNORAR_VMS, EXIGIR_USUARIO_LOGADO
from coletar import coletar_softwares_por_computer
from whitelist import (
    OBRIGATORIOS,
    WHITELIST,
    FABRICANTES_IGNORADOS,
    PADROES_SISTEMA,
    SOFTWARES_PROIBIDOS,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

MAQUINAS_POR_DIA = 20
ARQUIVO_CONTROLE = "verificar_deploy/compliance_controle.json"

TESTE_COMPUTER_ID = int(os.getenv("TESTE_COMPUTER_ID", "11710"))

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
INVGATE_PRIORITY_ID = int(os.getenv("INVGATE_PRIORITY_ID", "2"))  # Medium
INVGATE_TYPE_ID = int(os.getenv("INVGATE_TYPE_ID", "1"))  # Incident

TIPOS_PERMITIDOS = ["standard", "suite"]

def normalizar(nome: str) -> str:
    return (nome or "").strip().lower()


def extrair_conta_usuario(install_path: str) -> str:
    """Extrai o nome de usuário do install_path (ex: C:\\Users\\joao.silva\\...)."""
    path = (install_path or "").strip()
    lower = path.lower()
    for prefix in ["\\users\\", "/users/"]:
        idx = lower.find(prefix)
        if idx != -1:
            rest = path[idx + len(prefix):]
            sep = rest.find("\\") if "\\" in rest else rest.find("/")
            if sep != -1:
                return rest[:sep]
            return rest
    return "Sistema"


def carregar_controle() -> dict:
    """Carrega o arquivo de controle para saber quais máquinas já foram verificadas."""
    if os.path.exists(ARQUIVO_CONTROLE):
        with open(ARQUIVO_CONTROLE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"ultimo_indice": 0, "chamados_abertos": []}


def salvar_controle(controle: dict):
    os.makedirs(os.path.dirname(ARQUIVO_CONTROLE), exist_ok=True)
    with open(ARQUIVO_CONTROLE, "w", encoding="utf-8") as f:
        json.dump(controle, f, ensure_ascii=False, indent=2)


def obter_proximas_maquinas(session, controle: dict) -> list:
    """Obtém as próximas N máquinas para verificar (paginação direta na API)."""
    pagina = controle.get("proxima_pagina", 1)

    log.info(f"Buscando {MAQUINAS_POR_DIA} máquinas (página {pagina} da API)...")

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
        log.error(f"Erro ao buscar máquinas na página {pagina}: {e}")
        return []

    items = data.get("data", [])
    if not items:
        log.info("Fim da lista de máquinas, voltando para a página 1.")
        controle["proxima_pagina"] = 1
        return []

    has_next = data.get("links", {}).get("next")
    if has_next:
        controle["proxima_pagina"] = pagina + 1
    else:
        controle["proxima_pagina"] = 1

    computers = []
    ignorados = 0
    for c in items:
        attrs = c.get("attributes", {})
        connectivity = (attrs.get("connectivity_status") or "").strip().lower()
        if connectivity != "online":
            ignorados += 1
            continue

        # Ignorar VMs se configurado
        if IGNORAR_VMS and attrs.get("virtual"):
            ignorados += 1
            continue

        # Exigir usuário logado
        if EXIGIR_USUARIO_LOGADO and not (attrs.get("last_logged_user") or "").strip():
            ignorados += 1
            continue

        # Filtrar por format_type (laptop, desktop, etc.)
        if FORMAT_TYPES_PERMITIDOS:
            format_type = (attrs.get("format_type") or "").strip().lower()
            if format_type not in FORMAT_TYPES_PERMITIDOS:
                ignorados += 1
                continue

        computers.append({
            "id": int(c["id"]),
            "name": attrs.get("name", ""),
            "serial": attrs.get("serial", ""),
            "inventory_id": attrs.get("inventory_id", ""),
            "last_logged_user": attrs.get("last_logged_user", ""),
        })

    log.info(f"  {len(computers)} máquinas válidas (ignoradas {ignorados} por filtros).")
    return computers


def verificar_maquina(session, computer: dict) -> dict:
    """Verifica uma máquina e retorna softwares não homologados e proibidos."""
    softwares_raw = coletar_softwares_por_computer(session, computer["id"])
    whitelist_norm = [normalizar(w) for w in WHITELIST]

    nao_homologados = []
    proibidos = []
    vistos = set()  # Evitar duplicatas

    for sw in softwares_raw:
        version = sw.get("version", {})
        program = version.get("program", {})
        tipo = (program.get("types") or "").strip().lower()

        # Filtrar apenas Padrão e Suíte
        if tipo not in TIPOS_PERMITIDOS:
            continue

        nome = program.get("name", "").strip()
        if not nome:
            continue

        fabricante = program.get("manufacturer", {}).get("name", "").strip()
        nome_norm = normalizar(nome)
        install_path = sw.get("install_path", "") or ""
        conta = extrair_conta_usuario(install_path)

        chave = f"{nome_norm}|{version.get('version', '')}"
        if chave in vistos:
            continue
        vistos.add(chave)

        eh_proibido = any(p in nome_norm for p in SOFTWARES_PROIBIDOS)
        if eh_proibido:
            proibidos.append({
                "name": nome,
                "version": version.get("version", ""),
                "manufacturer": fabricante,
                "category": program.get("category", ""),
                "conta": conta,
            })
            continue

        if any(fab in normalizar(fabricante) for fab in FABRICANTES_IGNORADOS):
            continue

        if any(nome_norm.startswith(p) for p in PADROES_SISTEMA):
            continue

        if nome_norm not in whitelist_norm:
            nao_homologados.append({
                "name": nome,
                "version": version.get("version", ""),
                "manufacturer": fabricante,
                "category": program.get("category", ""),
                "conta": conta,
            })

    return {"nao_homologados": nao_homologados, "proibidos": proibidos}


def _get_base_url() -> str:
    return INVGATE_URLS[INVGATE_ENV]


def _get_auth() -> HTTPBasicAuth:
    """Retorna credenciais Basic Auth para o InvGate ITSM."""
    return HTTPBasicAuth(INVGATE_USERNAME, INVGATE_API_KEY)


def buscar_category_id(nome_categoria: str = "Verificação de Instalações") -> int | None:
    """Busca o ID de uma categoria pelo nome no InvGate ITSM."""
    base_url = _get_base_url()
    try:
        resp = requests.get(
            f"{base_url}/api/v1/categories",
            auth=_get_auth(),
            timeout=30,
        )
        resp.raise_for_status()
        categorias = resp.json()

        for cat in categorias:
            if cat.get("name", "").strip().lower() == nome_categoria.strip().lower():
                log.info(f"  Categoria '{nome_categoria}' encontrada: ID {cat['id']}")
                return int(cat["id"])

        log.warning(f"  Categoria '{nome_categoria}' não encontrada no ITSM.")
        return None
    except Exception as e:
        log.error(f"  Erro ao buscar categorias: {e}")
        return None


INVGATE_EMAIL_DOMAIN = os.getenv("INVGATE_EMAIL_DOMAIN", "agu.gov.br")


def buscar_usuario_itsm(username: str) -> int | None:
    """Busca o ID do usuário no InvGate ITSM pelo username (last_logged_user).
    
    Trata formatos como 'DOMINIO\\usuario' ou 'usuario' e busca pelo email exato.
    """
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
                        log.info(f"  Usuário '{username}' encontrado no ITSM: ID {user_id} ({user_email})")
                        return user_id

        log.warning(f"  Usuário '{username}' ({email}) não encontrado no ITSM.")
        return None
    except Exception as e:
        log.error(f"  Erro ao buscar usuário '{username}' no ITSM: {e}")
        return None


def verificar_chamado_aberto(computer: dict, controle: dict) -> bool:
    """Verifica se já existe um chamado aberto recente para esta máquina (evita duplicidade)."""
    hoje = datetime.now().date()
    for chamado in controle.get("chamados_abertos", []):
        if chamado.get("computer_id") == computer["id"]:
            data_chamado = datetime.fromisoformat(chamado["data"]).date()

            if (hoje - data_chamado).days < 30:
                return True
    return False


def _url_computador(computer_id: int) -> str:
    """Gera a URL de perfil do computador no InvGate Insight (IGAM)."""
    return f"https://{DOMAIN}/#/profile/computer/{computer_id}/summary"


def _montar_tabela_softwares(softwares: list, cor_header: str = "#2c3e50") -> str:
    """Gera uma tabela HTML estilizada com a lista de softwares."""
    linhas = []
    for i, sw in enumerate(softwares):
        fundo = "#ffffff" if i % 2 == 0 else "#f7f9fb"
        celula = (
            "padding:11px 16px;border-bottom:1px solid #eceff1;"
            "font-size:13px;color:#37474f;vertical-align:middle;"
        )
        linhas.append(
            f"<tr style='background-color:{fundo};'>"
            f"<td style='{celula}font-weight:600;color:#263238;'>{sw['name']}</td>"
            f"<td style='{celula}'>"
            f"<span style='background:#eceff1;border-radius:4px;padding:2px 8px;font-size:12px;color:#546e7a;'>"
            f"{sw['version'] or 'N/A'}</span></td>"
            f"<td style='{celula}'>{sw['manufacturer'] or 'N/A'}</td>"
            f"<td style='{celula}'>"
            f"<span style='background:#e8eef5;border-radius:4px;padding:2px 8px;font-size:12px;color:#37474f;'>"
            f"{sw.get('conta', 'Sistema')}</span></td>"
            f"</tr>"
        )

    th = (
        "text-align:left;padding:12px 16px;font-size:12px;font-weight:600;"
        "letter-spacing:0.4px;text-transform:uppercase;color:#ffffff;"
    )

    return (
        f"<table role='presentation' style='border-collapse:separate;border-spacing:0;width:100%;"
        f"margin-top:10px;border:1px solid #e0e4e8;border-radius:8px;overflow:hidden;"
        f"box-shadow:0 1px 3px rgba(0,0,0,0.06);'>"
        f"<thead><tr style='background-color:{cor_header};'>"
        f"<th style='{th}'>Software</th>"
        f"<th style='{th}'>Versão</th>"
        f"<th style='{th}'>Fabricante</th>"
        f"<th style='{th}'>Conta</th>"
        f"</tr></thead>"
        f"<tbody>{''.join(linhas)}</tbody>"
        f"</table>"
    )


def abrir_chamado_itsm(computer: dict, softwares_irregulares: list, category_id: int = None, prioridade: int = None) -> dict:
    """Abre um chamado no InvGate ITSM listando todos os softwares não homologados."""
    base_url = _get_base_url()

    cat_id = category_id or INVGATE_CATEGORY_ID
    prio = prioridade or INVGATE_PRIORITY_ID

    last_user = computer.get("last_logged_user", "")
    customer_id = buscar_usuario_itsm(last_user) if last_user else None
    if not customer_id:
        log.warning(f"  Usando customer_id padrão (usuário '{last_user}' não encontrado no ITSM).")
        customer_id = INVGATE_CUSTOMER_ID

    tabela = _montar_tabela_softwares(softwares_irregulares, cor_header="#34495e")
    url_computador = _url_computador(computer["id"])

    titulo = f"[Compliance] Softwares não homologados - {computer['name']}"

    descricao = (
        f"<div style='font-family:Segoe UI,Arial,sans-serif;color:#37474f;max-width:760px;'>"
        f"<h2 style='color:#d35400;margin:0 0 4px;font-size:20px;'>Verificação proativa de compliance</h2>"
        f"<p style='color:#90a4ae;margin:0 0 16px;font-size:13px;'>Inventário de softwares instalados</p>"
        f"<hr style='border:none;border-top:2px solid #e67e22;margin:0 0 18px;'>"
        f"<p style='font-size:14px;line-height:1.6;'>Identificamos <strong>{len(softwares_irregulares)}</strong> software(s) "
        f"não homologado(s) instalado(s) na máquina <strong>{computer['name']}</strong>.</p>"
        f"<div style='background:#f5f7fa;border-radius:8px;padding:12px 16px;margin:14px 0;font-size:13px;'>"
        f"<span style='color:#78909c;'>Usuário logado:</span> "
        f"<strong style='color:#263238;'>{computer.get('last_logged_user', 'N/A')}</strong></div>"
        f"<div style='background:#f5f7fa;border-radius:8px;padding:12px 16px;margin:6px 0 14px;font-size:13px;'>"
        f"<span style='color:#78909c;'>Acessar máquina no Invgate:</span> "
        f"<a href='{url_computador}' style='color:#1565c0;text-decoration:none;font-weight:600;'>Acessar computador</a></div>"
        f"<p style='font-size:14px;font-weight:600;margin:18px 0 0;'>Softwares fora da lista de homologados</p>"
        f"{tabela}"
        f"<div style='background-color:#fef9e7;border-left:4px solid #f39c12;padding:14px 16px;margin-top:20px;border-radius:0 6px 6px 0;'>"
        f"<p style='margin:0;font-size:13px;line-height:1.6;'><em>Identificamos software(s) não homologado(s) e entraremos em contato para esclarecimentos. "
        f"Favor informar o motivo da instalação dos softwares listados acima.</em></p>"
        f"</div>"
        f"<p style='color:#b0bec5;font-size:12px;margin-top:18px;'>Data da verificação: {datetime.now().strftime('%d/%m/%Y %H:%M')}</p>"
        f"</div>"
    )

    payload = {
        "title": titulo,
        "description": descricao,
        "creator_id": INVGATE_CREATOR_ID,
        "customer_id": customer_id,
        "category_id": cat_id,
        "priority_id": prio,
        "type_id": INVGATE_TYPE_ID,
    }

    try:
        resp = requests.post(
            f"{base_url}/api/v1/incident",
            json=payload,
            auth=_get_auth(),
            timeout=30,
        )
        resp.raise_for_status()
        resultado = resp.json()
        log.info(f"  🎫 Chamado criado: #{resultado.get('request_id')} — {resultado.get('status')}")
        return resultado
    except Exception as e:
        log.error(f"  Erro ao abrir chamado para {computer['name']}: {e}")
        return {"status": "ERROR", "info": str(e)}


def abrir_chamado_proibido(computer: dict, softwares_proibidos: list, category_id: int = None) -> dict:
    """Abre um chamado URGENTE para softwares proibidos/alto risco."""
    base_url = _get_base_url()
    cat_id = category_id or INVGATE_CATEGORY_ID

    last_user = computer.get("last_logged_user", "")
    customer_id = buscar_usuario_itsm(last_user) if last_user else None
    if not customer_id:
        log.warning(f"  Usando customer_id padrão (usuário '{last_user}' não encontrado no ITSM).")
        customer_id = INVGATE_CUSTOMER_ID

    linhas_tabela = _montar_tabela_softwares(softwares_proibidos, cor_header="#c0392b")
    url_computador = _url_computador(computer["id"])

    titulo = f"🚨 [CRÍTICO] Softwares PROIBIDOS detectados - {computer['name']}"

    descricao = (
        f"<div style='font-family:Segoe UI,Arial,sans-serif;color:#37474f;max-width:760px;'>"
        f"<h2 style='color:#c0392b;margin:0 0 4px;font-size:20px;'>🚨 Alerta de segurança</h2>"
        f"<p style='color:#90a4ae;margin:0 0 16px;font-size:13px;'>Softwares proibidos detectados no inventário</p>"
        f"<hr style='border:none;border-top:2px solid #e74c3c;margin:0 0 18px;'>"
        f"<p style='font-size:14px;line-height:1.6;'>Foram identificados <strong>{len(softwares_proibidos)}</strong> software(s) "
        f"<strong style='color:#c0392b;'>PROIBIDO(S)</strong> na máquina <strong>{computer['name']}</strong>.</p>"
        f"<div style='background:#f5f7fa;border-radius:8px;padding:12px 16px;margin:14px 0;font-size:13px;'>"
        f"<span style='color:#78909c;'>Usuário logado:</span> "
        f"<strong style='color:#263238;'>{computer.get('last_logged_user', 'N/A')}</strong></div>"
        f"<div style='background:#f5f7fa;border-radius:8px;padding:12px 16px;margin:6px 0 14px;font-size:13px;'>"
        f"<span style='color:#78909c;'>Acessar máquina no Invgate:</span> "
        f"<a href='{url_computador}' style='color:#1565c0;text-decoration:none;font-weight:600;'>Acessar computador</a></div>"
        f"<p style='font-size:14px;font-weight:600;margin:18px 0 0;'>Softwares proibidos encontrados</p>"
        f"{linhas_tabela}"
        f"<div style='background-color:#fdedec;border-left:4px solid #e74c3c;padding:14px 16px;margin-top:20px;border-radius:0 6px 6px 0;'>"
        f"<p style='margin:0;font-size:13px;line-height:1.6;'><strong>Ação necessária:</strong> Estes softwares representam alto risco de segurança "
        f"(pirataria, acesso não autorizado, vazamento de dados ou mineração). "
        f"Solicitar remoção imediata e apurar responsabilidade.</p>"
        f"</div>"
        f"<p style='color:#b0bec5;font-size:12px;margin-top:18px;'>Data da verificação: {datetime.now().strftime('%d/%m/%Y %H:%M')}</p>"
        f"</div>"
    )

    payload = {
        "title": titulo,
        "description": descricao,
        "creator_id": INVGATE_CREATOR_ID,
        "customer_id": customer_id,
        "category_id": cat_id,
        "priority_id": 4,  # Urgente
        "type_id": 1,  # Incident
    }

    try:
        resp = requests.post(
            f"{base_url}/api/v1/incident",
            json=payload,
            auth=_get_auth(),
            timeout=30,
        )
        resp.raise_for_status()
        resultado = resp.json()
        log.info(f"  🚨 Chamado URGENTE criado: #{resultado.get('request_id')} — {resultado.get('status')}")
        return resultado
    except Exception as e:
        log.error(f"  Erro ao abrir chamado urgente para {computer['name']}: {e}")
        return {"status": "ERROR", "info": str(e)}


def executar_verificacao():
    """Executa a verificação diária de compliance."""
    log.info("=" * 60)
    log.info("Iniciando verificação de compliance...")
    log.info(f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M')}")
    log.info(f"Ambiente ITSM: {INVGATE_ENV}")
    log.info("=" * 60)

    controle = carregar_controle()
    session = criar_sessao()

    category_id = INVGATE_CATEGORY_ID
    if category_id == 0:
        log.info("Buscando categoria 'Verificação de Instalações' no ITSM...")
        category_id = buscar_category_id("Verificação de Instalações")
        if not category_id:
            log.error("Categoria não encontrada. Configure INVGATE_CATEGORY_ID no .env.")
            return

    if TESTE_COMPUTER_ID:
        log.info(f"⚠️  MODO TESTE — Verificando apenas a máquina ID: {TESTE_COMPUTER_ID}")

        try:
            resp = session.get(
                f"{BASE_URL}/computers/{TESTE_COMPUTER_ID}/",
                headers={"Accept": "application/vnd.api+json"},
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json().get("data", {})
            attrs = data.get("attributes", {})

            # Verificar se a máquina está Online
            connectivity = (attrs.get("connectivity_status") or "").strip().lower()
            if connectivity != "online":
                log.warning(f"  Máquina {TESTE_COMPUTER_ID} está '{attrs.get('connectivity_status', 'N/A')}' (não está online). Abortando.")
                return

            # Verificar se é VM
            if IGNORAR_VMS and attrs.get("virtual"):
                log.warning(f"  Máquina {TESTE_COMPUTER_ID} é virtual ({attrs.get('virtual')}). Abortando.")
                return

            # Verificar usuário logado
            if EXIGIR_USUARIO_LOGADO and not (attrs.get("last_logged_user") or "").strip():
                log.warning(f"  Máquina {TESTE_COMPUTER_ID} não tem usuário logado. Abortando.")
                return

            # Verificar format_type
            if FORMAT_TYPES_PERMITIDOS:
                format_type = (attrs.get("format_type") or "").strip().lower()
                if format_type not in FORMAT_TYPES_PERMITIDOS:
                    log.warning(f"  Máquina {TESTE_COMPUTER_ID} é '{attrs.get('format_type')}' (não permitido). Abortando.")
                    return

            maquinas = [{
                "id": int(data["id"]),
                "name": attrs.get("name", f"Computer-{TESTE_COMPUTER_ID}"),
                "last_logged_user": attrs.get("last_logged_user", ""),
            }]
            log.info(f"  Máquina encontrada (Online): {maquinas[0]['name']}")
        except Exception as e:
            log.error(f"  Erro ao buscar máquina {TESTE_COMPUTER_ID}: {e}")
            return
    else:
        maquinas = obter_proximas_maquinas(session, controle)

    if not maquinas:
        log.warning("Nenhuma máquina encontrada para verificar.")
        return

    log.info(f"Verificando {len(maquinas)} máquinas...")

    total_chamados = 0
    total_ignorados = 0
    for i, computer in enumerate(maquinas, 1):
        log.info(f"[{i}/{len(maquinas)}] Verificando: {computer['name']} (ID: {computer['id']})")

        if not TESTE_COMPUTER_ID and verificar_chamado_aberto(computer, controle):
            log.info("  ⏭️  Chamado já aberto nos últimos 30 dias. Ignorando.")
            total_ignorados += 1
            continue

        try:
            resultado_verificacao = verificar_maquina(session, computer)
            nao_homologados = resultado_verificacao["nao_homologados"]
            proibidos = resultado_verificacao["proibidos"]
        except Exception as e:
            log.warning(f"  Erro ao coletar softwares: {e}")
            continue

        if proibidos:
            log.info(f"  🚨 {len(proibidos)} software(s) PROIBIDO(S) encontrado(s)!")
            for sw in proibidos:
                log.info(f"      🔴 {sw['name']} ({sw['version'] or 'sem versão'})")

            resultado = abrir_chamado_proibido(computer, proibidos, category_id)
            if resultado.get("status") == "OK" or resultado.get("request_id"):
                total_chamados += 1
                controle["chamados_abertos"].append({
                    "data": datetime.now().isoformat(),
                    "computer_id": computer["id"],
                    "computer_name": computer["name"],
                    "request_id": resultado.get("request_id"),
                    "tipo": "PROIBIDO",
                    "qtd_softwares": len(proibidos),
                })

        if nao_homologados:
            log.info(f"  ⚠️  {len(nao_homologados)} software(s) não homologado(s) encontrado(s)")
            for sw in nao_homologados:
                log.info(f"      - {sw['name']} ({sw['version'] or 'sem versão'})")

            resultado = abrir_chamado_itsm(computer, nao_homologados, category_id)

            if resultado.get("status") == "OK" or resultado.get("request_id"):
                total_chamados += 1
                controle["chamados_abertos"].append({
                    "data": datetime.now().isoformat(),
                    "computer_id": computer["id"],
                    "computer_name": computer["name"],
                    "request_id": resultado.get("request_id"),
                    "tipo": "NAO_HOMOLOGADO",
                    "qtd_softwares": len(nao_homologados),
                })

        if not nao_homologados and not proibidos:
            log.info("  ✅ Todos os softwares estão homologados.")

        time.sleep(DELAY_REQUISICAO)

    salvar_controle(controle)
    log.info("")
    log.info("=" * 60)
    log.info(f"Verificação concluída.")
    log.info(f"  Chamados abertos: {total_chamados}")
    log.info(f"  Máquinas ignoradas (chamado recente): {total_ignorados}")
    log.info(f"  Máquinas em compliance: {len(maquinas) - total_chamados - total_ignorados}")
    log.info("=" * 60)


def main():
    log.info("Script de compliance iniciado. Agendado para rodar às 09:00 diariamente.")
    log.info("Pressione Ctrl+C para encerrar.\n")

    schedule.every().day.at("09:00").do(executar_verificacao)

    while True:
        schedule.run_pending()
        time.sleep(60)


if __name__ == "__main__":
    executar_verificacao()
