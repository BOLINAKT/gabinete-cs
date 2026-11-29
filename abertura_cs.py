# -*- coding: utf-8 -*-
"""BOT DE ABERTURA DA POLYMARKET (CS, 29/11/2026) -- em MODO REGISTRO. Fila dele de 15/11: "bot de abertura da
Polymarket" ("o foco e Polymarket").

A PREMISSA FOI MEDIDA ANTES (_medicoes/medir_abertura_polymarket_cs.py, partidas de 28/10 a 29/11, SO livro real,
spread <= 12 pontos -- com livro vazio a abertura "errava" muito, mas aquele preco nao e apostavel):
  - abertura x ultimo preco antes do jogo: logloss +0,006 [-0,001; +0,014] -- quase igual;
  - modelo x abertura: -0,022 [-0,051; +0,008] -- no CS, em media, a Polymarket e MELHOR que o modelo;
  - aberturas 24 h+ antes com 10%+ de valor: ROI +41% em 22 apostas, IC95 [-4%; +83%] -- amostra pequena, NAO PROVADO.
Por isso este robo REGISTRA (aberturas_cs.jsonl), nao recomenda: a cada leitura (polymarket_cs.yml), toda partida
vista pela 1a vez ha menos de 2 h e que comeca daqui a 24 h+ ganha o preco justo do modelo e o valor de cada lado no
preco de COMPRA (meio + metade do spread); valor >= 10% vira ALERTA. placar() confere com o resultado e mede o ROI de
verdade, aposta a aposta. So vira recomendacao se o placar sair do zero.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
HIST = RAIZ / "polymarket_cs_historico.jsonl"
ATUAL = RAIZ / "polymarket_cs.json"
REGISTRO = RAIZ / "aberturas_cs.jsonl"
HORAS_ABERTO_MAX = 2.0      # "recem-aberto": visto pela 1a vez ha no maximo isto
HORAS_ATE_JOGO_MIN = 24.0   # onde a medicao achou a vantagem
VALOR_ALERTA = 0.10
SPREAD_MAXIMO = 0.12        # o mesmo do app (serie_cs.SPREAD_MAXIMO): livro vazio nao e preco


def _ts(s):
    import pandas as pd
    t = pd.Timestamp(str(s).replace(" ", "T"))
    return t.tz_convert(None) if t.tzinfo is not None else t


def primeira_vez(hist_linhas) -> dict:
    """Pura. {evento: 1o coletado_em}."""
    fora = {}
    for x in hist_linhas:
        e = x.get("evento")
        if e and (e not in fora or x["coletado_em"] < fora[e]):
            fora[e] = x["coletado_em"]
    return fora


def avaliar(p_mod_a: float, p_a: float, spread: float) -> dict:
    """Pura. Preco de compra de cada lado e o valor do modelo nele."""
    sp = float(spread or 0)
    if sp > SPREAD_MAXIMO:
        return {"compra_a": None, "compra_b": None, "valor_a": None, "valor_b": None, "alerta": None,
                "livro_vazio": True}
    ca, cb = float(p_a) + sp / 2, (1 - float(p_a)) + sp / 2
    va = p_mod_a / ca - 1 if 0.02 < ca < 0.98 else None
    vb = (1 - p_mod_a) / cb - 1 if 0.02 < cb < 0.98 else None
    lado = None
    if va is not None and va >= VALOR_ALERTA and (vb is None or va >= vb):
        lado = "a"
    elif vb is not None and vb >= VALOR_ALERTA:
        lado = "b"
    return {"compra_a": round(ca, 4), "compra_b": round(cb, 4), "valor_a": None if va is None else round(va, 4),
            "valor_b": None if vb is None else round(vb, 4), "alerta": lado}


def main() -> int:
    import pandas as pd
    import precos_core as pc
    agora = pd.Timestamp.now(tz="UTC").tz_convert(None)
    hist = [json.loads(l) for l in HIST.read_text(encoding="utf-8").splitlines() if l.strip()]
    vistos = primeira_vez(hist)
    ja = set()
    if REGISTRO.exists():
        ja = {json.loads(l)["evento"] for l in REGISTRO.read_text(encoding="utf-8").splitlines() if l.strip()}
    atuais = json.loads(ATUAL.read_text(encoding="utf-8")).get("partidas") or []
    novos = []
    for p in atuais:
        e = p.get("evento")
        if not e or e in ja or p.get("p_a") is None or not p.get("inicio_utc") or e not in vistos:
            continue
        aberto_ha = (agora - _ts(vistos[e])).total_seconds() / 3600
        ate_jogo = (_ts(p["inicio_utc"]) - agora).total_seconds() / 3600
        if aberto_ha <= HORAS_ABERTO_MAX and ate_jogo >= HORAS_ATE_JOGO_MIN:
            novos.append((p, aberto_ha, ate_jogo))
    if not novos:
        print("[abertura cs] nenhum mercado recem-aberto com 24 h+ ate o jogo")
        return 0
    est = pc.Estado()
    linhas = []
    for p, aberto_ha, ate_jogo in novos:
        bo = int(p.get("bo") or 3)
        j = {"id": p["evento"], "casa": p["time_a"], "fora": p["time_b"], "bo": bo, "estrito": True,
             "inicio_utc": str(p["inicio_utc"])}
        calc = pc.calcular(est, {"lido_em": agora.isoformat(), "jogos": [j], "linhas": []})[0]
        base = {"registrado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "evento": p["evento"],
                "time_a": p["time_a"], "time_b": p["time_b"], "torneio": p.get("torneio"), "bo": bo,
                "inicio_utc": str(p["inicio_utc"]), "aberto_ha_h": round(aberto_ha, 2), "ate_jogo_h": round(ate_jogo, 1),
                "p_a": p["p_a"], "spread": p.get("spread"), "liquidez": p.get("liquidez")}
        if not calc.get("precificado"):
            linhas.append({**base, "sem_preco": "; ".join(calc.get("avisos") or [])})
            continue
        pm = float(calc["mercados"][0]["lados"][0]["p_modelo"])
        linhas.append({**base, "p_modelo_a": round(pm, 4), "pouco_dado": bool(calc.get("pouco_dado")),
                       **avaliar(pm, p["p_a"], p.get("spread"))})
    with REGISTRO.open("a", encoding="utf-8") as f:
        for l in linhas:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")
    al = [l for l in linhas if l.get("alerta")]
    print(f"[abertura cs] {len(linhas)} mercado(s) recem-aberto(s), {len(al)} alerta(s)")
    for l in al:
        lado = l["time_a"] if l["alerta"] == "a" else l["time_b"]
        print(f"  ALERTA {l['time_a']} x {l['time_b']}: {lado} a {1 / l['compra_' + l['alerta']]:.2f} "
              f"(justa {1 / (l['p_modelo_a'] if l['alerta'] == 'a' else 1 - l['p_modelo_a']):.2f}, "
              f"valor {100 * l['valor_' + l['alerta']]:.0f}%)")
    return 0


def placar(d, linhas) -> dict:
    """Confere cada ALERTA com o resultado da serie na base (d = base_elo.carregar). 1 u por alerta, no preco de
    compra registrado. -> {n, acertos, lucro, roi, ic95, linhas}."""
    import numpy as np
    import pandas as pd
    import base_elo as be
    import precos_core as pc
    mapa = json.loads((RAIZ / "times_canonicos.json").read_text(encoding="utf-8"))
    res = []
    for l in linhas:
        if not l.get("alerta"):
            continue
        ini = _ts(l["inicio_utc"])
        ta, tb = be.canonico(l["time_a"], mapa), be.canonico(l["time_b"], mapa)
        s = d[(((d.time1 == ta) & (d.time2 == tb)) | ((d.time1 == tb) & (d.time2 == ta)))
              & (d.dt >= ini - pd.Timedelta(hours=36)) & (d.dt <= ini + pd.Timedelta(hours=36))]
        if s.empty:
            res.append({**l, "resultado": None})
            continue
        g = s.groupby(["pagina", "data", "time1", "time2"]).first().reset_index().iloc[0]
        ss = s[(s.pagina == g.pagina) & (s.data == g.data)]
        v_a = int(((ss.vencedor == 1) == (ss.time1 == ta)).sum())
        ganhou_a = v_a > len(ss) - v_a
        acertou = ganhou_a if l["alerta"] == "a" else not ganhou_a
        preco = l["compra_" + l["alerta"]]
        res.append({**l, "resultado": "ganhou" if acertou else "perdeu", "lucro": (1 / preco - 1) if acertou else -1.0})
    feitos = [r for r in res if r.get("resultado")]
    if not feitos:
        return {"n": 0, "pendentes": len(res), "linhas": res}
    lu = np.array([r["lucro"] for r in feitos])
    rng = np.random.default_rng(7)
    bt = lu[rng.integers(0, len(lu), (2000, len(lu)))].mean(1)
    return {"n": len(feitos), "acertos": sum(r["resultado"] == "ganhou" for r in feitos), "lucro": float(lu.sum()),
            "roi": float(lu.mean()), "ic95": (float(np.percentile(bt, 2.5)), float(np.percentile(bt, 97.5))),
            "pendentes": len(res) - len(feitos), "linhas": res}


if __name__ == "__main__":
    sys.exit(main())
