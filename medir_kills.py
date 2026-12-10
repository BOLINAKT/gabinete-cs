# -*- coding: utf-8 -*-
"""Medicao HONESTA do modelo de kills (10/12/2026): over/under na linha do jogador.

- Cada dia e previsto SO com os dias anteriores (origem rolante, nada do futuro).
- Linha L = media de kills do jogador nos mapas anteriores, arredondada para .5 (como a casa faz).
- Regua a bater = o HISTORICO dele: quantas vezes o jogador passou de L nos mapas anteriores
  ((acima+1)/(n+2)). E o sinal "historico/medias" que ele ja usa.
- So jogadores com >= 5 mapas antes (a casa so abre linha de quem ela conhece).
- Dobra A (escolhe os ajustes) e dobra B (cega, so confere). Passa so com ganho > 0,002 e IC95 > 0
  na dobra B. Bootstrap por MAPA (os 10 jogadores de um mapa nao sao independentes).
"""
from __future__ import annotations

import itertools
import json
import math
import sys

import numpy as np
import pandas as pd

import kills_jogador as kj

MIN_MAPAS = 5


def prever_dia(d: pd.DataFrame, dia, params: dict) -> pd.DataFrame:
    tr = d[d["data"] < dia]
    te = d[(d["data"] >= dia) & (d["data"] < dia + pd.Timedelta(days=1))]
    if te.empty or tr.empty:
        return pd.DataFrame()
    hist = tr.groupby("player_id")["kills"].agg(list)
    m = kj.ajustar(tr, **params)
    out = []
    for r in te.itertuples(index=False):
        h = hist.get(r.player_id)
        if h is None or len(h) < MIN_MAPAS:
            continue
        linha = math.floor(float(np.mean(h))) + 0.5
        acima = sum(1 for k in h if k > linha)
        out.append({"map_id": r.map_id, "player_id": r.player_id, "dia": dia, "linha": linha,
                    "y": int(r.kills > linha), "p_hist": (acima + 1) / (len(h) + 2),
                    "p_mod": m.p_over(r.player_id, r.adversario_id, linha), "tier": r.tier})
    return pd.DataFrame(out)


def rodar(d, dias, params):
    return pd.concat([prever_dia(d, x, params) for x in dias], ignore_index=True)


def ll(y, p):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    return -(y * np.log(p) + (1 - y) * np.log(1 - p))


def bootstrap(res: pd.DataFrame, a="p_hist", b="p_mod", n=4000, seed=7):
    res = res.assign(_g=ll(res.y, res[a]) - ll(res.y, res[b]))   # >0 = modelo melhor
    por_mapa = res.groupby("map_id")["_g"].agg(["sum", "count"])
    s, c = por_mapa["sum"].to_numpy(), por_mapa["count"].to_numpy()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(s), size=(n, len(s)))
    bs = s[idx].sum(1) / c[idx].sum(1)
    return float(s.sum() / c.sum()), float(np.quantile(bs, .025)), float(np.quantile(bs, .975))


def main() -> int:
    d = kj.carregar()
    ini = d["data"].min().normalize()
    dias = pd.date_range(ini + pd.Timedelta(days=14), d["data"].max().normalize(), freq="D")
    meio = len(dias) // 2
    dias_a, dias_b = dias[:meio], dias[meio:]
    print(f"dados {d['data'].min():%d/%m}..{d['data'].max():%d/%m}; dobra A {dias_a[0]:%d/%m}-{dias_a[-1]:%d/%m}, "
          f"dobra B (cega) {dias_b[0]:%d/%m}-{dias_b[-1]:%d/%m}")
    grade = [dict(a_jog=a, b_adv=b, meia_vida=h, com_adv=c)
             for a, b, h, c in itertools.product([50, 150, 400], [300, 1000], [None, 10], [True, False])
             if c or b == 300]
    melhor, ll_melhor = None, 9
    for g in grade:
        r = rodar(d, dias_a, g)
        v = ll(r.y, r.p_mod).mean()
        print(f"  A {g}: logloss {v:.4f} (hist {ll(r.y, r.p_hist).mean():.4f}, n={len(r)})")
        if v < ll_melhor:
            melhor, ll_melhor = g, v
    print("escolhido na dobra A:", melhor)
    rb = rodar(d, dias_b, melhor)
    g, lo, hi = bootstrap(rb)
    passa = g > 0.002 and lo > 0
    resumo = {"escolhido": melhor, "dobra_b_n": len(rb), "dobra_b_mapas": int(rb.map_id.nunique()),
              "logloss_hist": float(ll(rb.y, rb.p_hist).mean()), "logloss_modelo": float(ll(rb.y, rb.p_mod).mean()),
              "ganho": g, "ic95": [lo, hi], "passa": passa}
    for t, x in rb.groupby("tier"):
        gt = (ll(x.y, x.p_hist) - ll(x.y, x.p_mod)).mean()
        resumo.setdefault("por_tier", {})[str(t)] = {"n": len(x), "ganho": float(gt)}
    # calibracao grossa do modelo na dobra B
    rb["faixa"] = pd.cut(rb.p_mod, [0, .35, .45, .55, .65, 1])
    resumo["calibracao"] = {str(k): [float(v.p_mod.mean()), float(v.y.mean()), len(v)] for k, v in rb.groupby("faixa", observed=True)}
    print(json.dumps(resumo, indent=1, ensure_ascii=False))
    print("VEREDITO:", "PASSA" if passa else "NAO PASSA")
    return 0


if __name__ == "__main__":
    sys.exit(main())
