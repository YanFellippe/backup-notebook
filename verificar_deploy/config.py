"""Configurações centralizadas do projeto."""
import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

DOMAIN        = "agu.is.cloud.invgate.net"
BASE_URL      = f"https://{DOMAIN}/public-api/v2"
CLIENT_ID     = os.getenv("INV_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("INV_CLIENT_SECRET", "").strip()
TOKEN         = os.getenv("INV_TOKEN", "").strip()

DELAY_REQUISICAO = 5.0
PAGE_SIZE        = 200
MAX_PAGINAS      = 500

# Filtros de máquinas — apenas esses format_type serão processados
# (ex: "Laptop", "Desktop"). Vazio = aceitar todos.
FORMAT_TYPES_PERMITIDOS = ["laptop", "desktop"]

# Ignorar máquinas virtuais (campo 'virtual' preenchido)?
IGNORAR_VMS = True

# Exigir last_logged_user preenchido?
EXIGIR_USUARIO_LOGADO = True

ARQUIVO_CSV      = "verificar_deploy/resultado.csv"
PASTA_GRAFICOS   = "verificar_deploy/graficos"
