import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

# === API InvGate ===
DOMAIN        = "agu.is.cloud.invgate.net"
BASE_URL      = f"https://{DOMAIN}/public-api/v2"
CLIENT_ID     = os.getenv("INV_CLIENT_ID", "").strip()
CLIENT_SECRET = os.getenv("INV_CLIENT_SECRET", "").strip()
TOKEN         = os.getenv("INV_TOKEN", "").strip()

PAGE_SIZE        = 200   # máximo aceito pela API
MAX_PAGINAS      = 1000

# === Ritmo da coleta (evita block de IP na AWS e token vencido) ===
# Intervalo base entre requisições + jitter aleatório (não ter padrão robótico).
DELAY_REQUISICAO   = 1.5    # segundos entre páginas (base)
JITTER_MAX         = 1.0    # segundos aleatórios somados ao delay (0..JITTER_MAX)

# Retry / backoff quando a API responde 429 (rate limit) ou 5xx.
MAX_TENTATIVAS     = 5      # tentativas por requisição antes de desistir
BACKOFF_BASE       = 5.0    # 1ª espera; dobra a cada tentativa (5, 10, 20, 40s...)
BACKOFF_MAX        = 120.0  # teto de espera por tentativa

# === PostgreSQL ===
PG_HOST     = os.getenv("PG_HOST", "localhost").strip()
PG_PORT     = os.getenv("PG_PORT", "5432").strip()
PG_DBNAME   = os.getenv("PG_DBNAME", "painel_ics").strip()
PG_USER     = os.getenv("PG_USER", "postgres").strip()
PG_PASSWORD = os.getenv("PG_PASSWORD", "").strip()


def pg_conninfo(dbname: str | None = None) -> str:
    """Monta a string de conexão. Permite sobrescrever o dbname
    (usado para conectar ao 'postgres' e criar a base na primeira vez)."""
    return (
        f"host={PG_HOST} port={PG_PORT} "
        f"dbname={dbname or PG_DBNAME} user={PG_USER} password={PG_PASSWORD}"
    )


# === Smart Tags dos painéis ===
def _tag_id(nome_var: str) -> int | None:
    valor = os.getenv(nome_var, "").strip()
    return int(valor) if valor.isdigit() else None


TAG_ID_INVENTARIADOS = _tag_id("TAG_ID_INVENTARIADOS")
TAG_ID_MONITORADOS   = _tag_id("TAG_ID_MONITORADOS")
