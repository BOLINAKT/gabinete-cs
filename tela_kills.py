# -*- coding: utf-8 -*-
"""Tela de KILLS e DUELOS do CS2 (10/12/2026). Modelo: kills_jogador.py; dados: coletor_cito.py.

Medido as cegas (medir_kills.py, medir_kills_m12.py, medir_duelo.py), dobra B 26/11-10/12/2026:
  kills no mapa   +0,026 IC95 [+0,019; +0,032] sobre o historico do jogador; +0,019 sobre a moeda
  kills mapas 1-2 +0,032 IC95 [+0,019; +0,044]; +0,035 sobre a moeda
  duelo           +0,019 IC95 [+0,011; +0,027] sobre o historico
O que NAO foi medido: contra a LINHA DA CASA (a Cito so da linhas de casas no plano pago).
"""
from __future__ import annotations

import math
import re
from pathlib import Path

import numpy as np
import pandas as pd

import coletor_cito as cc
import kills_jogador as kj

PARAMS = dict(a_jog=150, b_adv=300, meia_vida=None, com_adv=False)   # escolhido na dobra A
POUCO = 5      # menos mapas que isso: o numero e quase so a media geral
DESTAQUE = 1.72


def _versao() -> tuple:
    return tuple(sorted((p.name, p.stat().st_mtime) for p in Path(cc.DETALHES).glob("*.jsonl")))


def base(versao: tuple | None = None):
    """(df jogador x mapa, modelo ajustado em TUDO). Sem API: so le os arquivos do dados_cito/."""
    det = cc._ler_jsonl(cc.DETALHES)
    linhas = [ln for d in det.values() for ln in cc.achatar(d)]
    if not linhas:
        return None, None
    df = pd.DataFrame(linhas)
    df["data"] = pd.to_datetime(df["data"], utc=True)
    df = df[(df["forfeit"] == 0) & (pd.to_numeric(df["rounds"], errors="coerce") > 0)].copy()
    df["rounds"] = df["rounds"].astype(float)
    df = df.sort_values("data").reset_index(drop=True)
    return df, kj.ajustar(df, **PARAMS)


def _norm(s: str) -> str:
    s = re.sub(r"[^a-z0-9]", "", str(s).casefold())
    for pre in ("team",):
        if s.startswith(pre) and len(s) > len(pre) + 2:
            s = s[len(pre):]
    return s


def times(df: pd.DataFrame) -> pd.DataFrame:
    """Times com o ultimo mapa jogado (mais recente primeiro)."""
    t = df.groupby(["time_id", "time"])["data"].max().reset_index().sort_values("data", ascending=False)
    return t.drop_duplicates("time_id")


def achar_time(df: pd.DataFrame, nome: str):
    """time_id pelo nome (Liquipedia x Cito escrevem diferente). Exato normalizado, senao contido. None = nao achou."""
    if not nome:
        return None
    t = times(df)
    alvo = _norm(nome)
    ex = t[t["time"].map(_norm) == alvo]
    if len(ex):
        return ex.iloc[0]["time_id"]
    cont = t[t["time"].map(lambda x: len(_norm(x)) >= 3 and (_norm(x) in alvo or alvo in _norm(x)))]
    return cont.iloc[0]["time_id"] if len(cont) else None


def elenco(df: pd.DataFrame, time_id) -> pd.DataFrame:
    """Os jogadores do ULTIMO mapa do time (elenco atual), com quantos mapas cada um tem na base."""
    g = df[df["time_id"] == time_id]
    if g.empty:
        return g
    ult = g[g["map_id"] == g.sort_values("data")["map_id"].iloc[-1]][["player_id", "jogador", "time"]]
    n = df.groupby("player_id").agg(mapas=("map_id", "nunique"), media=("kills", "mean"))
    return ult.join(n, on="player_id").reset_index(drop=True)


def linha_justa(m, pid, n_mapas: int) -> float:
    """A linha .5 onde over e under ficam mais perto de 50/50 (onde a casa deveria abrir)."""
    pmf = kj.pmf_mapas(m, pid, n_mapas)
    acum = np.cumsum(pmf)
    k = int(np.searchsorted(acum, 0.5))
    cand = [k - 0.5, k + 0.5]
    return min(cand, key=lambda L: abs(pmf[math.floor(L) + 1:].sum() - 0.5))


def odd(p: float) -> str:
    if p <= 0:
        return "—"
    o = 1 / p
    return f"{o:.2f}" + (" ★" if o < DESTAQUE else "")


def tabela_time(df, m, time_id, n_mapas: int) -> pd.DataFrame:
    linhas = []
    for r in elenco(df, time_id).itertuples():
        L = linha_justa(m, r.player_id, n_mapas)
        p = kj.p_over_mapas(m, r.player_id, L, n_mapas)
        linhas.append({"Jogador": r.jogador + (" ⚠ pouco dado" if r.mapas < POUCO else ""),
                       "Mapas na base": int(r.mapas), "Média/mapa": round(float(r.media), 1),
                       "Kills esperados": round(float(np.dot(np.arange(len(kj.pmf_mapas(m, r.player_id, n_mapas))),
                                                             kj.pmf_mapas(m, r.player_id, n_mapas))), 1),
                       "Linha justa": L, "Over (justa)": odd(p), "Under (justa)": odd(1 - p)})
    return pd.DataFrame(linhas)


def render(st, casa: str | None = None, fora: str | None = None, chave: str = "k") -> None:
    df, m = _base_cache(st)
    if df is None:
        st.info("Ainda não há dados de jogadores (dados_cito/). Rode `git pull` na pasta dados_cito.")
        return
    st.caption(f"Base da Cito: {df['map_id'].nunique()} mapas, {df['player_id'].nunique()} jogadores, "
               f"{df['data'].min():%d/%m} a {df['data'].max():%d/%m}. Medido às cegas contra o histórico do "
               "jogador e contra 50/50 — **não** contra a linha da casa (a Cito só dá linhas no plano pago).")
    t = times(df)
    nomes = dict(zip(t["time_id"], t["time"]))
    ids = list(nomes)
    ia, ib = achar_time(df, casa), achar_time(df, fora)
    if casa and ia is None:
        st.warning(f"**{casa}** não está na base da Cito (últimos 30 dias). Escolha o time abaixo, se for outro nome.")
    if fora and ib is None:
        st.warning(f"**{fora}** não está na base da Cito (últimos 30 dias). Escolha o time abaixo, se for outro nome.")
    c1, c2, c3 = st.columns([2, 2, 1])
    with c1:
        ta = st.selectbox("Time A", ids, index=ids.index(ia) if ia in ids else 0, format_func=nomes.get, key=f"{chave}_ta")
    with c2:
        tb = st.selectbox("Time B", ids, index=ids.index(ib) if ib in ids else min(1, len(ids) - 1),
                          format_func=nomes.get, key=f"{chave}_tb")
    with c3:
        n_mapas = st.radio("Mercado", [1, 2], format_func=lambda n: "1 mapa" if n == 1 else "Mapas 1-2",
                           key=f"{chave}_n")
    for tid in (ta, tb):
        st.markdown(f"**{nomes[tid]}**")
        st.dataframe(tabela_time(df, m, tid, n_mapas), hide_index=True, width="stretch")

    st.markdown("##### Linha da casa")
    ea, eb = elenco(df, ta), elenco(df, tb)
    todos = pd.concat([ea, eb], ignore_index=True)
    if todos.empty:
        return
    rot = dict(zip(todos["player_id"], todos["jogador"] + " (" + todos["time"] + ")"))
    c1, c2 = st.columns([3, 1])
    with c1:
        pid = st.selectbox("Jogador", list(rot), format_func=rot.get, key=f"{chave}_pid")
    with c2:
        L = st.number_input("Linha", min_value=0.5, max_value=79.5, step=1.0,
                            value=float(linha_justa(m, pid, n_mapas)), key=f"{chave}_L_{pid}_{n_mapas}")
    if L % 1 != 0.5:
        L = math.floor(L) + 0.5
    p = kj.p_over_mapas(m, pid, L, n_mapas)
    st.write(f"Over {L}: **{p:.1%}** → justa **{odd(p)}** · Under {L}: **{1 - p:.1%}** → justa **{odd(1 - p)}**")

    st.markdown("##### Duelo (quem mata mais)")
    if ea.empty or eb.empty:
        return
    ra = dict(zip(ea["player_id"], ea["jogador"]))
    rb = dict(zip(eb["player_id"], eb["jogador"]))
    c1, c2 = st.columns(2)
    with c1:
        pa = st.selectbox(nomes[ta], list(ra), format_func=ra.get, key=f"{chave}_pa")
    with c2:
        pb = st.selectbox(nomes[tb], list(rb), format_func=rb.get, key=f"{chave}_pb")
    ga, em, gb = kj.p_duelo(m, pa, pb, n_mapas)
    sem = ga + gb
    st.write(f"**{ra[pa]}** mata mais: {ga / sem:.1%} → justa **{odd(ga / sem)}** · "
             f"**{rb[pb]}** mata mais: {gb / sem:.1%} → justa **{odd(gb / sem)}**")
    st.caption(f"Empate em kills: {em:.1%} (normalmente devolve a aposta; as odds acima já tiram o empate). "
               "Os dois jogam os MESMOS rounds no mapa — o modelo leva isso em conta.")


def _base_cache(st):
    @st.cache_resource(show_spinner="Lendo os jogadores da Cito...")
    def _f(v):
        return base(v)
    return _f(_versao())
