# -*- coding: utf-8 -*-
"""Kills MAPAS 1-2 (soma), as cegas na dobra B (10/12/2026). Linha = 2 x media por mapa, em .5.
Regua = historico: soma de 2 mapas passados sorteados (todas as duplas) acima da linha."""
import math, numpy as np, pandas as pd
import kills_jogador as kj, medir_kills as mk
d = kj.carregar(); ini = d.data.min().normalize()
dias = pd.date_range(ini + pd.Timedelta(days=14), d.data.max().normalize()); dias_b = dias[len(dias) // 2:]
PAR = dict(a_jog=150, b_adv=300, meia_vida=None, com_adv=False)
out = []
for dia in dias_b:
    tr = d[d.data < dia]; te = d[(d.data >= dia) & (d.data < dia + pd.Timedelta(days=1)) & (d.map_number <= 2)]
    if te.empty: continue
    m = kj.ajustar(tr, **PAR); hist = {k: v.to_numpy() for k, v in tr.groupby("player_id")["kills"]}
    s = te.groupby(["match_id", "player_id"]).agg(k=("kills", "sum"), n=("map_id", "nunique")).reset_index()
    for r in s[s.n == 2].itertuples():
        h = hist.get(r.player_id)
        if h is None or len(h) < mk.MIN_MAPAS: continue
        linha = math.floor(2 * h.mean()) + 0.5
        soma = (h[:, None] + h[None, :])[~np.eye(len(h), dtype=bool)]
        out.append({"map_id": r.match_id, "y": int(r.k > linha),
                    "p_hist": ((soma > linha).sum() + 1) / (len(soma) + 2),
                    "p_mod": kj.p_over_mapas(m, r.player_id, linha, 2)})
r = pd.DataFrame(out)
print("jogador x serie", len(r), "series", r.map_id.nunique())
print("logloss hist", mk.ll(r.y, r.p_hist).mean().round(4), "modelo", mk.ll(r.y, r.p_mod).mean().round(4), "moeda", round(np.log(2), 4))
g, lo, hi = mk.bootstrap(r); print(f"vs historico: ganho {g:+.4f} IC95 [{lo:+.4f}; {hi:+.4f}] ->", "PASSA" if g > .002 and lo > 0 else "NAO PASSA")
g, lo, hi = mk.bootstrap(r.assign(p_moeda=.5), "p_moeda"); print(f"vs moeda:     ganho {g:+.4f} IC95 [{lo:+.4f}; {hi:+.4f}]")
