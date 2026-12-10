# -*- coding: utf-8 -*-
"""Duelo de jogadores (quem mata mais no MAPA), medido as cegas na dobra B (10/12/2026).
Regua = o historico: sorteia um mapa passado de cada um e ve quem fez mais (empirico, independente).
Pares: cada jogador contra cada adversario do mapa (25 por mapa); empate fica de fora (push)."""
import numpy as np, pandas as pd
import kills_jogador as kj, medir_kills as mk

d = kj.carregar(); ini = d.data.min().normalize()
dias = pd.date_range(ini + pd.Timedelta(days=14), d.data.max().normalize()); dias_b = dias[len(dias) // 2:]
PAR = dict(a_jog=150, b_adv=300, meia_vida=None, com_adv=False)
linhas = []
for dia in dias_b:
    tr = d[d.data < dia]; te = d[(d.data >= dia) & (d.data < dia + pd.Timedelta(days=1))]
    if te.empty: continue
    m = kj.ajustar(tr, **PAR); hist = {k: v.to_numpy() for k, v in tr.groupby("player_id")["kills"]}
    for mid, g in te.groupby("map_id"):
        times = g.time_id.unique()
        if len(times) != 2: continue
        A, B = g[g.time_id == times[0]], g[g.time_id == times[1]]
        for a in A.itertuples():
            for b in B.itertuples():
                if a.kills == b.kills: continue
                ha, hb = hist.get(a.player_id), hist.get(b.player_id)
                if ha is None or hb is None or len(ha) < mk.MIN_MAPAS or len(hb) < mk.MIN_MAPAS: continue
                gt = (ha[:, None] > hb[None, :]).mean(); lt = (ha[:, None] < hb[None, :]).mean()
                pa, pe, pb = kj.p_duelo(m, a.player_id, b.player_id)
                linhas.append({"map_id": mid, "y": int(a.kills > b.kills),
                               "p_hist": np.clip(gt / (gt + lt), .02, .98), "p_mod": pa / (pa + pb)})
r = pd.DataFrame(linhas)
print("pares", len(r), "mapas", r.map_id.nunique())
print("logloss hist", mk.ll(r.y, r.p_hist).mean().round(4), "modelo", mk.ll(r.y, r.p_mod).mean().round(4))
g, lo, hi = mk.bootstrap(r); print(f"ganho {g:+.4f} IC95 [{lo:+.4f}; {hi:+.4f}] ->", "PASSA" if g > .002 and lo > 0 else "NAO PASSA")
