"""Orquestrador: coleta → classifica → CSV → gráficos."""
import csv
import logging
import sys
import os

# Adiciona o diretório do projeto ao path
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

CAMPOS_CSV = [
    "computer_id", "computer_name", "last_logged_user",
    "software_name", "software_version", "manufacturer",
    "category", "license", "install_date",
    "install_path", "uninstall_call", "classificacao",
]


def main():
    session = criar_sessao()

    # 1. Coletar computers
    computers = coletar_computers(session)
    if not computers:
        log.error("Nenhum computer encontrado.")
        return

    # 2. Para cada computer, coletar softwares e classificar
    todos_registros = []
    total = len(computers)

    # Abrir CSV em modo streaming (escreve conforme coleta)
    os.makedirs(os.path.dirname(ARQUIVO_CSV), exist_ok=True)
    with open(ARQUIVO_CSV, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=CAMPOS_CSV, delimiter=";")
        writer.writeheader()

        for i, computer in enumerate(computers, 1):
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

            if i % 100 == 0:
                log.info(f"  Progresso: {i}/{total} máquinas — {len(todos_registros)} softwares processados")

    log.info(f"Coleta finalizada. {len(todos_registros)} registros salvos em {ARQUIVO_CSV}")

    # 3. Gerar dados para o frontend
    log.info("Gerando dados para o dashboard...")
    gerar_dados_frontend(ARQUIVO_CSV)

    # Resumo
    usuario = sum(1 for r in todos_registros if r["classificacao"] == "Usuário")
    deploy = sum(1 for r in todos_registros if r["classificacao"] == "Deploy")
    indet = sum(1 for r in todos_registros if r["classificacao"] == "Indeterminado")
    log.info(f"Resumo: {usuario} Usuário | {deploy} Deploy | {indet} Indeterminado | Total: {len(todos_registros)}")


if __name__ == "__main__":
    main()
