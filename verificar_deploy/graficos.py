"""Processa o CSV e gera um JSON com os dados para o frontend."""
import os
import json
import logging
import pandas as pd

log = logging.getLogger(__name__)

ARQUIVO_JSON = os.path.join(os.path.dirname(__file__), "frontend", "dados.json")


def gerar_dados_frontend(csv_path: str) -> None:
    df = pd.read_csv(csv_path, sep=";", encoding="utf-8-sig")
    log.info(f"Processando {len(df)} registros para o frontend...")

    dados = {
        "total": len(df),
        "pizza": _dados_pizza(df),
        "top_softwares_usuario": _dados_top_softwares_usuario(df),
        "top_maquinas_usuario": _dados_top_maquinas_usuario(df),
        "timeline": _dados_timeline(df),
    }

    os.makedirs(os.path.dirname(ARQUIVO_JSON), exist_ok=True)
    with open(ARQUIVO_JSON, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)

    log.info(f"Dados salvos em {ARQUIVO_JSON}")


def _dados_pizza(df: pd.DataFrame) -> dict:
    contagem = df["classificacao"].value_counts()
    return {"labels": contagem.index.tolist(), "values": contagem.values.tolist()}


def _dados_top_softwares_usuario(df: pd.DataFrame) -> dict:
    usuario_df = df[df["classificacao"] == "Usuário"]
    if usuario_df.empty:
        return {"labels": [], "values": []}
    top = usuario_df["software_name"].value_counts().head(20)
    return {"labels": top.index.tolist(), "values": top.values.tolist()}


def _dados_top_maquinas_usuario(df: pd.DataFrame) -> dict:
    usuario_df = df[df["classificacao"] == "Usuário"]
    if usuario_df.empty:
        return {"labels": [], "values": []}
    top = usuario_df["computer_name"].value_counts().head(20)
    return {"labels": top.index.tolist(), "values": top.values.tolist()}


def _dados_timeline(df: pd.DataFrame) -> dict:
    df_date = df[df["install_date"].notna() & (df["install_date"] != "")].copy()
    if df_date.empty:
        return {"labels": [], "usuario": [], "deploy": [], "indeterminado": []}
    df_date["mes"] = pd.to_datetime(df_date["install_date"], errors="coerce").dt.to_period("M")
    df_date = df_date.dropna(subset=["mes"])
    if df_date.empty:
        return {"labels": [], "usuario": [], "deploy": [], "indeterminado": []}

    pivot = df_date.groupby(["mes", "classificacao"]).size().unstack(fill_value=0)
    return {
        "labels": [str(m) for m in pivot.index],
        "usuario": pivot.get("Usuário", pd.Series(0, index=pivot.index)).tolist(),
        "deploy": pivot.get("Deploy", pd.Series(0, index=pivot.index)).tolist(),
        "indeterminado": pivot.get("Indeterminado", pd.Series(0, index=pivot.index)).tolist(),
    }
