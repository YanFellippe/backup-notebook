import os
import json
import tempfile
import logging
from datetime import datetime

log = logging.getLogger(__name__)

PASTA_CHECKPOINT = os.path.join(os.path.dirname(__file__), "checkpoints")


def _caminho(tag_id: int) -> str:
    return os.path.join(PASTA_CHECKPOINT, f"tag_{tag_id}.json")


def carregar(tag_id: int) -> dict | None:
    """Carrega o checkpoint de uma tag, se existir e não estiver concluído.

    Retorna None quando não há checkpoint reutilizável (arquivo ausente,
    corrompido ou já concluído).
    """
    caminho = _caminho(tag_id)
    if not os.path.exists(caminho):
        return None
    try:
        with open(caminho, encoding="utf-8") as f:
            dados = json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        log.warning(f"Checkpoint da tag {tag_id} ilegível ({e}). Ignorando.")
        return None

    if dados.get("concluido"):
        return None

    log.info(f"Checkpoint da tag {tag_id} encontrado: retomando da página "
             f"{dados.get('proxima_pagina')} com {len(dados.get('items', []))} itens.")
    return dados


def salvar(tag_id: int, proxima_pagina: int, items: list, concluido: bool = False) -> None:
    """Grava o progresso de forma atômica (escreve em temp e renomeia),
    para nunca deixar um checkpoint pela metade se cair no meio da escrita."""
    os.makedirs(PASTA_CHECKPOINT, exist_ok=True)
    dados = {
        "tag_id": tag_id,
        "proxima_pagina": proxima_pagina,
        "concluido": concluido,
        "atualizado_em": datetime.now().isoformat(),
        "items": items,
    }
    caminho = _caminho(tag_id)
    fd, tmp = tempfile.mkstemp(dir=PASTA_CHECKPOINT, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False)
        os.replace(tmp, caminho)  # troca atômica
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def concluir(tag_id: int, items: list) -> None:
    """Marca o checkpoint como concluído (coleta da tag terminou)."""
    salvar(tag_id, proxima_pagina=-1, items=items, concluido=True)


def limpar(tag_id: int) -> None:
    """Remove o checkpoint de uma tag (após consumido com sucesso)."""
    caminho = _caminho(tag_id)
    if os.path.exists(caminho):
        os.remove(caminho)
        log.info(f"Checkpoint da tag {tag_id} removido.")
