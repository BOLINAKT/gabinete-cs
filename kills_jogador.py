# -*- coding: utf-8 -*-
"""Modelo de KILLS por jogador por mapa (10/12/2026) -- base: dados da Cito (coletor_cito.py).

E[kills] = rounds esperados x KPR do jogador x fator do adversario
  - KPR do jogador: kills/round com ENCOLHIMENTO (Gamma-Poisson) para a media; poucos mapas -> perto da media.
  - fator do adversario: quantos kills/round o time ADVERSARIO costuma ceder, relativo a media (encolhido).
  - rounds: distribuicao empirica dos mapas (13x0 ate prorrogacao), nao um numero so.
  - dispersao: Binomial Negativa (kills variam mais que Poisson), dispersao estimada no treino.
P(over L) = soma sobre rounds R de p(R) x P(NB(R x kpr x fator) > L).

Uso como biblioteca: ajustar(df_treino) -> Modelo; Modelo.p_over(player_id, adversario_id, linha).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from scipy import stats

ARQ = "dados_cito/jogadores_mapas.csv"


def carregar(arq: str = ARQ) -> pd.DataFrame:
    d = pd.read_csv(arq)
    d["data"] = pd.to_datetime(d["data"], utc=True)
    d = d[(d["forfeit"] == 0) & (d["rounds"] > 0)].copy()
    return d.sort_values(["data", "map_id", "player_id"]).reset_index(drop=True)


@dataclass
class Modelo:
    kpr_media: float
    kpr: dict                 # player_id -> kpr encolhido
    fator_adv: dict           # team_id -> fator (1 = medio)
    rounds_pmf: tuple         # (valores, probs)
    r_disp: float             # dispersao da NB (grande = Poisson)
    meta: dict = field(default_factory=dict)

    def media(self, pid, adv) -> float:
        return float(np.dot(*self.rounds_pmf) * self.kpr.get(pid, self.kpr_media) * self.fator_adv.get(adv, 1.0))

    def p_over(self, pid, adv, linha: float) -> float:
        lam = self.kpr.get(pid, self.kpr_media) * self.fator_adv.get(adv, 1.0)
        vals, ps = self.rounds_pmf
        mu = vals * lam
        r = self.r_disp
        p_nb = r / (r + mu)
        sob = stats.nbinom.sf(math.floor(linha), r, p_nb)
        return float(np.clip(np.dot(ps, sob), 1e-4, 1 - 1e-4))


def ajustar(tr: pd.DataFrame, a_jog: float = 150.0, b_adv: float = 600.0, meia_vida: float | None = None,
            com_adv: bool = True) -> Modelo:
    """a_jog / b_adv: forca do encolhimento, em ROUNDS (rounds 'emprestados' da media)."""
    w = np.ones(len(tr))
    if meia_vida:
        idade = (tr["data"].max() - tr["data"]).dt.total_seconds() / 86400
        w = 0.5 ** (idade.to_numpy() / meia_vida)
    t = tr.assign(_w=w, _k=tr["kills"] * w, _r=tr["rounds"] * w)
    media = t["_k"].sum() / t["_r"].sum()
    g = t.groupby("player_id")[["_k", "_r"]].sum()
    kpr = ((g["_k"] + a_jog * media) / (g["_r"] + a_jog)).to_dict()
    fator = {}
    if com_adv:
        # kills que o time CEDE por round e por jogador adversario (5 por mapa), relativo a media
        ga = t.groupby("adversario_id")[["_k", "_r"]].sum()
        cede = (ga["_k"] + b_adv * media) / (ga["_r"] + b_adv)
        fator = (cede / media).to_dict()
    mapas = tr.drop_duplicates("map_id")
    vc = mapas["rounds"].value_counts(normalize=True).sort_index()
    pmf = (vc.index.to_numpy(dtype=float), vc.to_numpy())
    # dispersao NB pelo metodo dos momentos nos residuos condicionais aos rounds
    mu = tr["rounds"].to_numpy() * tr["player_id"].map(kpr).to_numpy()
    if com_adv:
        mu = mu * tr["adversario_id"].map(fator).fillna(1.0).to_numpy()
    k = tr["kills"].to_numpy()
    exc = np.sum((k - mu) ** 2 - mu)
    r = float(np.sum(mu ** 2) / exc) if exc > 0 else 1e6
    return Modelo(media, kpr, fator, pmf, max(r, 1.0), {"n": len(tr)})


# ----------------------------------------------------------------- mercados (1 ou mais mapas, duelo)
KMAX = 80


def _nb_pmf(mu: np.ndarray, r: float) -> np.ndarray:
    """Matriz (len(mu), KMAX+1): pmf de kills para cada media."""
    k = np.arange(KMAX + 1)
    p = r / (r + mu)
    return stats.nbinom.pmf(k[None, :], r, p[:, None])


def pmf_mapa(m: Modelo, pid) -> np.ndarray:
    vals, ps = m.rounds_pmf
    return ps @ _nb_pmf(vals * m.kpr.get(pid, m.kpr_media), m.r_disp)


def pmf_mapas(m: Modelo, pid, n_mapas: int = 1) -> np.ndarray:
    base = pmf_mapa(m, pid)
    out = base
    for _ in range(n_mapas - 1):
        out = np.convolve(out, base)
    return out


def p_over_mapas(m: Modelo, pid, linha: float, n_mapas: int = 1) -> float:
    pmf = pmf_mapas(m, pid, n_mapas)
    return float(np.clip(pmf[math.floor(linha) + 1:].sum(), 1e-4, 1 - 1e-4))


def dif_mapa(m: Modelo, pa, pb) -> np.ndarray:
    """pmf de (kills A - kills B) num mapa, com os MESMOS rounds para os dois (indice = dif + KMAX)."""
    vals, ps = m.rounds_pmf
    A = _nb_pmf(vals * m.kpr.get(pa, m.kpr_media), m.r_disp)
    B = _nb_pmf(vals * m.kpr.get(pb, m.kpr_media), m.r_disp)
    out = np.zeros(2 * KMAX + 1)
    for i, p in enumerate(ps):
        out += p * np.convolve(A[i], B[i][::-1])
    return out


def p_duelo(m: Modelo, pa, pb, n_mapas: int = 1) -> tuple:
    """(P(A mata mais), P(empate), P(B mata mais)) somando n mapas."""
    d = dif_mapa(m, pa, pb)
    out = d
    for _ in range(n_mapas - 1):
        out = np.convolve(out, d)
    zero = (len(out) - 1) // 2
    return float(out[zero + 1:].sum()), float(out[zero]), float(out[:zero].sum())
