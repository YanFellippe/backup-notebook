import logging
import psycopg
from flask import Flask, jsonify, send_from_directory
from config import pg_conninfo

logging.basicConfig(level=logging.INFO)
app = Flask(__name__, static_folder="web", static_url_path="")


def _consultar(sql: str, args: tuple = ()):
    with psycopg.connect(pg_conninfo()) as conn:
        cur = conn.execute(sql, args)
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]


@app.get("/")
def index():
    return send_from_directory("web", "index.html")


@app.get("/api/painel")
def api_painel():
    """Resumo do último snapshot (totais e percentual)."""
    linhas = _consultar("SELECT * FROM vw_painel_atual")
    if not linhas:
        return jsonify({"vazio": True})
    p = linhas[0]
    return jsonify({
        "vazio": False,
        "coletado_em": p["coletado_em"].isoformat() if p["coletado_em"] else None,
        "qtd_inventariados": p["qtd_inventariados"],
        "qtd_monitorados": p["qtd_monitorados"],
        "ics_validos_pct": float(p["ics_validos_pct"]) if p["ics_validos_pct"] is not None else None,
    })


@app.get("/api/historico")
def api_historico():
    """Percentual ao longo dos snapshots (para acompanhar a evolução)."""
    linhas = _consultar(
        "SELECT coletado_em, ics_validos_pct, qtd_inventariados, qtd_monitorados "
        "FROM coleta_snapshot ORDER BY coletado_em"
    )
    return jsonify([
        {
            "coletado_em": l["coletado_em"].isoformat() if l["coletado_em"] else None,
            "ics_validos_pct": float(l["ics_validos_pct"]) if l["ics_validos_pct"] is not None else None,
            "qtd_inventariados": l["qtd_inventariados"],
            "qtd_monitorados": l["qtd_monitorados"],
        }
        for l in linhas
    ])


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
