import logging
from auth import validar_credenciais
from coletar import ApiClient, listar_tags

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

FILTRO = "painel-ics"


def main():
    validar_credenciais()
    client = ApiClient()

    tags = listar_tags(client)
    encontradas = [t for t in tags if FILTRO in (t.get("name", "") or "").lower()]

    if not encontradas:
        print(f"\nNenhuma tag contendo '{FILTRO}' foi encontrada.")
        print("Verifique o nome exato das etiquetas no InvGate.")
        return

    print(f"\n=== Tags dos painéis encontradas: {len(encontradas)} ===\n")
    print(f"{'ID':<10} {'Nome'}")
    print("-" * 50)
    for t in encontradas:
        print(f"{str(t.get('id')):<10} {t.get('name')}")

    print("\nCopie os IDs para o .env:")
    for t in encontradas:
        nome = (t.get("name") or "").lower()
        if "inventariado" in nome:
            print(f"  TAG_ID_INVENTARIADOS={t.get('id')}")
        elif "monitorado" in nome:
            print(f"  TAG_ID_MONITORADOS={t.get('id')}")


if __name__ == "__main__":
    main()
