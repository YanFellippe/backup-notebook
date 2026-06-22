import csv
import os
import sys
import logging
import threading
import webbrowser

from flask import Flask, jsonify, send_from_directory

sys.path.insert(0, os.path.dirname(__file__))

from config import ARQUIVO_CSV
from auth import criar_sessao
from coletar import coletar_computers, coletar_softwares_por_computer
from classificar import processar_softwares
from graficos import gerar_dados_frontend

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

app = Flask(__name__, static_folder="frontend", static_url_path="")

# Estado da coleta
coleta_status = {"rodando": False, "progresso": "", "erro": None, "finalizado": False}

CAMPOS_CSV = [
    "computer_id", "computer_name", "last_logged_user",
    "software_name", "software_version", "manufacturer",
    "category", "license", "install_date",
    "install_path", "uninstall_call", "classificacao",
]

OBRIGATORIOS = [
    "Trend Micro Apex One Security Agent",
    "InvGate Asset Management Agent",
    "LogMeIn123",
    "CutePDF Writer",
    "Adobe Acrobat",
    "Microsoft 365 Apps para Grandes Empresas (pt-br)",
    "Configuration Manager Client",
    "Npcap",
]

# Softwares permitidos
WHITELIST = OBRIGATORIOS + [
    "Adobe Acrobat",
    "Firefox",
    "CutePDF Writer",
    "Microsoft 365",
    "Microsoft Intune Management Extension",
    "IRPF 2026",
    "IRPF 2025",
    "IRPF 2024",
    "Wondercast",
    "Assinador SUPP",
    "InvGate Insight Agent",
    "LogMeIn Rescue Calling Card",
    "PJE Pro",
    "SerproID Desktop",
    "PowerBI Desktop",
    "OBS Studio",
    "XNView",
    "VLC Media Player",
    "Sistema Inteligente de Monitoramento",
    "Ecofont Printer",
    "Java 8 Update 211",
    "Notepad++",
    "K-Lite Codec Pack",
    "NetFrameWork",
    "PDF24 Creator",
    "CCleaner",
    "Dax Studio",
    "CDBurnerXP",
    "Java 8 Update 381",
    "Google Chrome",
    "Adobe Acrobat DC",
    "7-Zip",
    "SketchUp 2017",
    "Adobe Digital Edition",
    "Assinador Livre",
    "Microsoft Visio Viewer 2013",
    "Webex Teams",
    "BRy Signer",
    "LibreOffice",
    "Bizagi Modeler",
    "Microsoft Teams",
    "WPLENUS",
    "Shodo PJE",
    "PJeOffice",
    "Otimizador PDF - TRT14",
    "Navegador PJe",
    "PDFsam",
]

def executar_coleta():
    """Roda a coleta em background."""
    coleta_status["rodando"] = True
    coleta_status["erro"] = None
    coleta_status["finalizado"] = False

    try:
        session = criar_sessao()

        coleta_status["progresso"] = "Coletando lista de computers..."
        computers = coletar_computers(session)
        if not computers:
            coleta_status["erro"] = "Nenhum computer encontrado."
            coleta_status["rodando"] = False
            return

        todos_registros = []
        total = len(computers)

        os.makedirs(os.path.dirname(ARQUIVO_CSV), exist_ok=True)
        with open(ARQUIVO_CSV, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=CAMPOS_CSV, delimiter=";")
            writer.writeheader()

            for i, computer in enumerate(computers, 1):
                coleta_status["progresso"] = f"[{i}/{total}] {computer['name']}"
                log.info(f"[{i}/{total}] Processando: {computer['name']} (ID: {computer['id']})")

                try:
                    softwares = coletar_softwares_por_computer(session, computer["id"])
                except Exception as e:
                    log.warning(f"  Erro ao coletar softwares de {computer['name']}: {e}")
                    continue

                registros = processar_softwares(computer, softwares)
                for reg in registros:
                    writer.writerow(reg)
                todos_registros.extend(registros)

        log.info(f"Coleta finalizada. {len(todos_registros)} registros salvos em {ARQUIVO_CSV}")

        coleta_status["progresso"] = "Gerando dados para o dashboard..."
        gerar_dados_frontend(ARQUIVO_CSV)

        usuario = sum(1 for r in todos_registros if r["classificacao"] == "Usuário")
        deploy = sum(1 for r in todos_registros if r["classificacao"] == "Deploy")
        indet = sum(1 for r in todos_registros if r["classificacao"] == "Indeterminado")
        coleta_status["progresso"] = (
            f"Finalizado — {usuario} Usuário | {deploy} Deploy | {indet} Indeterminado | Total: {len(todos_registros)}"
        )
        coleta_status["finalizado"] = True

    except Exception as e:
        log.error(f"Erro na coleta: {e}")
        coleta_status["erro"] = str(e)
    finally:
        coleta_status["rodando"] = False


# --- Rotas ---

@app.route("/")
def index():
    return send_from_directory("frontend", "index.html")


@app.route("/api/iniciar-coleta", methods=["POST"])
def iniciar_coleta():
    if coleta_status["rodando"]:
        return jsonify({"msg": "Coleta já está em andamento."}), 409
    thread = threading.Thread(target=executar_coleta, daemon=True)
    thread.start()
    return jsonify({"msg": "Coleta iniciada."})


@app.route("/api/status")
def status():
    return jsonify(coleta_status)


@app.route("/api/verificacao-global")
def verificacao_global():
    """Retorna cobertura dos obrigatórios e resumo de softwares por tipo."""
    if not os.path.exists(ARQUIVO_CSV):
        return jsonify({"erro": "Nenhuma coleta realizada ainda."}), 404

    import pandas as pd
    df = pd.read_csv(ARQUIVO_CSV, sep=";", encoding="utf-8-sig")

    def normalizar(nome):
        return (nome or "").strip().lower()

    total_maquinas = int(df["computer_name"].nunique())

    # Cobertura dos obrigatórios
    obrigatorios_cobertura = []
    for item in OBRIGATORIOS:
        mask = df["software_name"].str.lower().str.strip() == normalizar(item)
        qtd_maquinas = int(df[mask]["computer_name"].nunique())
        pct = round((qtd_maquinas / total_maquinas * 100), 1) if total_maquinas > 0 else 0
        obrigatorios_cobertura.append({
            "name": item,
            "maquinas_com": qtd_maquinas,
            "total_maquinas": total_maquinas,
            "percentual": pct,
        })

    # Resumo por categoria/tipo de software
    # Contar softwares distintos e total de instalações por category
    resumo_tipos = (
        df.groupby("category")
        .agg(
            softwares_distintos=("software_name", "nunique"),
            total_instalacoes=("software_name", "count"),
        )
        .reset_index()
        .sort_values("total_instalacoes", ascending=False)
        .to_dict("records")
    )

    return jsonify({
        "total_maquinas": total_maquinas,
        "obrigatorios": obrigatorios_cobertura,
        "resumo_tipos": resumo_tipos,
    })


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    log.info(f"Servidor iniciando em http://localhost:{port}")
    webbrowser.open(f"http://localhost:{port}")
    app.run(host="0.0.0.0", port=port, debug=False)
