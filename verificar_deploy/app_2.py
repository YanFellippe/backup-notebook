"""Verificação de softwares instalados em um computador específico contra uma whitelist."""
import os
import sys
import json
import logging
import webbrowser
import threading

from flask import Flask, jsonify, send_from_directory

sys.path.insert(0, os.path.dirname(__file__))

from auth import criar_sessao
from coletar import coletar_softwares_por_computer

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

COMPUTER_ID = 11710

OBRIGATORIOS = [
    "7-zip",
    "Adobe Acrobat",
    "Assinador Digital SAPIENS versão 1.1",
    "Assinador Digital SAPIENS versão 1.2",
    "Assinador Digital SAPIENS versão 1.4",
    "Configuration Manager Client",
    "CutePDF Writer",
    "Ecofont Printer - 64 bit",
    "GlobalSign SafeNet Authentication Client 10.6",
    "GlobalSign SafeNet Authentication Client 10.8",
    "GlobalSign SafeNet Authentication Client 10.8 R2",
    "GlobalSign SafeNet Authentication Client 10.8 R5",
    "Google Chrome",
    "InvGate Asset Management Agent",
    "K-Lite Codec Pack",
    "Microsoft 365 Apps para Grandes Empresas (pt-br)",
    "Mozilla Firefox",
    "SafeSign",
    "Trend Micro Apex One Security Agent",
    "Otimizador de PDF - TRT14"
]

# Softwares permitidos 
WHITELIST = OBRIGATORIOS + [
    "7-Zip",
    "Adobe Digital Edition",
    "Adobe Reader DC",
    "Assinador Digital SAPIENS",
    "Assinador Livre",
    "BarTender",
    "Bizagi",
    "Br Office - LibreOffice",
    "Bry Signer",
    "CCleaner",
    "CDBurnerXP",
    "CiscoWebex",
    "Cliente SCCM",
    "CMA DESKTOP - Polycom RealPresence",
    "Core PDF Lite",
    "Cute PDF Writer",
    "Dax Studio",
    "Dia (Diagrama 1)",
    "DWG Viewer",
    "Drivestrike",
    "Ecofont",
    "File Zilla",
    "Firebird",
    "Free Download Manager",
    "Free Mind",
    "Free Plane",
    "FreeCad",
    "Freemake Video Converter",
    "Gimp",
    "Google Chrome",
    "Google Desktop",
    "Google Earth",
    "Google SketchUp",
    "IASS 1.9",
    "INTELBRAS_CLOUD_PLUGIN_IE",
    "Jamovi",
    "Java Virtual Machine",
    "K-Lite Codec Pack",
    "Microsoft Office 2016",
    "Microsoft Power BI Desktop",
    "Microsoft Teams",
    "Microsoft Visio",
    "Microsoft Visio Viewer",
    "Módulo de Segurança",
    "Morpho_x64_Safesign",
    "Mozilla Firefox",
    "NAPS2",
    "NotPad++",
    "Open Project 1.4",
    "Oracle Client",
    "Otimizador de PDF do TRT14",
    "OBS Studio",
    "Paperport",
    "PDF Creator",
    "PDF Redirect",
    "PDF SAM",
    "PDF Viewer",
    "Photoscape",
    "Phrase express",
    "PJe Office",
    "Pje Portable",
    "Primo PDF",
    "ProjectLibre",
    "ProjectPro",
    "Qlink",
    "View Sense",
    "Rstudio",
    "Sankhya",
    "SEFIP",
    "Selenium basic",
    "Selenium Webdriver",
    "Sharepoint Designer",
    "Shell Runas",
    "Simplus",
    "Skype For Busines 2016",
    "SQL Developer",
    "SQL Server",
    "Teracopy",
    "Top OCR",
    "VeraCrypt",
    "VLC Media Player",
    "Windows Desktop Search",
    "Windows Mobile Device Center",
    "WinSape",
    "WinSCP",
    "XnView",
    "Zoomlt",
    "Internet Explorer",
    "Pacote Office 2016",
    "Adobe Acrobat Reader DC",
    "K LiteCodec Pack",
    "Antivírus Sophos",
    "Lync",
    "iTunes",
    "SGA Livre",
    "AxCrypt",
    "PDF-XCharge Viewer",
    "XAMPP",
    "Autoit",
    "Calibre",
    "aTube Catcher",
    "QGIS",
    "Qlik Sense",
    "Lightshot",
    "Virtual box",
    "Prezi",
    "Oryx",
    "BlazeVideo HDTV Playel",
    "Zoom Meetings",
    "Winmail Reader",
    "Polycom Real Presence",
    "CleanWipe",
    "CMADesktop",
    "Copemic Desktop Search",
    "PDF24 Creator",
    "PRISMA",
    "ORSE Orçamento de Obras de Sergipe",
    "Pentaho",
    "PuTTy",
    "Loki",
    "Zotero",
    "Citsmart",
    "Citrix Receiver",
    "ELO",
    "Digipix",
    "Mouse Recorder",
    "Browser Brave",
    "MyMP4Box GUI",
    "TIFF and PDF Counter",
    "NCH Debut Video Capture",
    "Symfony",
    "Visual Code",
    "Snap Camera",
    "Paint Net",
    "MENDELEY DESKTOP FOR WINDOWS",
    "S.A.P.O",
    "Anaconda",
    "WEB PKI",
    "Jazz",
    "Ditto",
    "One Tab",
    "ActiveState Perl",
    "pycharm",
    "Foxit Reader",
    "sublimetext",
    "IFC Builder",
    "BOUML",
    "Pace",
    "ANKI",
    "R Project",
    "OwnCloud",
    "Portugol Studio",
    "VisuAlg 3.0",
    "ApowerEdit",
    "DosBox",
    "MySQL Workbench",
    "Oracle_APEX",
    "DBeaver",
    "Softphone",
    "Pulovers",
    "Jasp",
    "Python",
    "INFER32",
    "OBS Studio",
]

app = Flask(__name__, static_folder="frontend_2", static_url_path="")

verificacao_status = {"rodando": False, "resultado": None, "erro": None}


def normalizar(nome: str) -> str:
    return nome.strip().lower()


def extrair_conta_usuario(install_path: str) -> str:
    """Extrai o nome de usuário do install_path (ex: C:\\Users\\joao.silva\\...)."""
    path = (install_path or "").strip()
    lower = path.lower()
    # Padrão: C:\Users\<usuario>\...
    for prefix in ["\\users\\", "/users/"]:
        idx = lower.find(prefix)
        if idx != -1:
            rest = path[idx + len(prefix):]
            # Pega até a próxima barra
            sep = rest.find("\\") if "\\" in rest else rest.find("/")
            if sep != -1:
                return rest[:sep]
            return rest
    return "Todos os usuários"


def verificar_softwares():
    verificacao_status["rodando"] = True
    verificacao_status["resultado"] = None
    verificacao_status["erro"] = None

    try:
        session = criar_sessao()
        log.info(f"Coletando softwares do computer {COMPUTER_ID}...")
        softwares_raw = coletar_softwares_por_computer(session, COMPUTER_ID)

        # Filtrar apenas softwares do tipo Padrão (Standard) e Suíte (Suite)
        TIPOS_PERMITIDOS = ["standard", "suite"]

        # Extrair nomes dos softwares instalados (apenas Padrão e Suíte)
        instalados = []
        for sw in softwares_raw:
            version = sw.get("version", {})
            program = version.get("program", {})
            tipo = (program.get("types") or "").strip().lower()

            # Ignorar softwares do tipo Dependência
            if tipo not in TIPOS_PERMITIDOS:
                continue

            nome = program.get("name", "").strip()
            install_path = sw.get("install_path", "") or ""
            if nome:
                instalados.append({
                    "name": nome,
                    "version": version.get("version", ""),
                    "tipo": program.get("types_key", ""),
                    "conta": extrair_conta_usuario(install_path),
                })

        # Verificar obrigatórios
        nomes_instalados = [normalizar(s["name"]) for s in instalados]

        obrigatorios_status = []
        for item in OBRIGATORIOS:
            encontrado = normalizar(item) in nomes_instalados
            obrigatorios_status.append({"name": item, "instalado": encontrado})

        # Verificar whitelist completa
        whitelist_status = []
        for item in WHITELIST:
            if item in OBRIGATORIOS:
                continue
            encontrado = normalizar(item) in nomes_instalados
            whitelist_status.append({"name": item, "instalado": encontrado})

        # Softwares fora da whitelist → não categorizados
        whitelist_norm = [normalizar(w) for w in WHITELIST]
        nao_categorizados = [
            s for s in instalados if normalizar(s["name"]) not in whitelist_norm
        ]

        verificacao_status["resultado"] = {
            "computer_id": COMPUTER_ID,
            "total_instalados": len(instalados),
            "obrigatorios": obrigatorios_status,
            "whitelist": whitelist_status,
            "nao_categorizados": nao_categorizados,
        }
        log.info(
            f"Verificação concluída. {len(softwares_raw)} coletados, "
            f"{len(instalados)} após filtro (Padrão + Suíte)."
        )

    except Exception as e:
        log.error(f"Erro na verificação: {e}")
        verificacao_status["erro"] = str(e)
    finally:
        verificacao_status["rodando"] = False


# --- Rotas ---

@app.route("/")
def index():
    return send_from_directory("frontend_2", "index.html")


@app.route("/api/verificar", methods=["POST"])
def iniciar_verificacao():
    if verificacao_status["rodando"]:
        return jsonify({"msg": "Verificação já em andamento."}), 409
    thread = threading.Thread(target=verificar_softwares, daemon=True)
    thread.start()
    return jsonify({"msg": "Verificação iniciada."})


@app.route("/api/status")
def status():
    return jsonify(verificacao_status)


@app.route("/api/whitelist")
def get_whitelist():
    return jsonify(WHITELIST)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5001))
    log.info(f"Servidor iniciando em http://localhost:{port}")
    webbrowser.open(f"http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)
