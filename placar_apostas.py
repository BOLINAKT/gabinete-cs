# -*- coding: utf-8 -*-
"""PLACAR DAS APOSTAS (Fase 7 do plano do CS, 15/11/2026): o que a lista "Melhores apostas nas
suas casas" indicou, conferido depois nas odds REAIS que ela mostrou.

registrar (no robo, a cada leitura): grava em apostas_cs2.jsonl as apostas da lista naquele
instante -- com a odd, a justa e a fonte de entao (nada refeito depois).
placar: por aposta, a ULTIMA indicacao antes do jogo; 1 unidade em cada; lucro e ROI por fonte da
justa (Pinnacle x modelo) e com/sem destaque. Com poucas apostas e sorte: o IC vai junto.
"""
from __future__ import annotations

import json
import random
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional

import pandas as pd

RAIZ = Path(__file__).resolve().parent
SAIDA = RAIZ / "apostas_cs2.jsonl"


def linhas_para_gravar(melhores: list, lido_em: str) -> list:
    """Pura: as apostas da lista, sem o jogo inteiro dentro."""
    fora = []
    for c in melhores:
        j = c["jogo"]
        fora.append({"lido_em": lido_em, "jogo": j["id"], "inicio_utc": j.get("inicio_utc"), "bo": j.get("bo"),
                     "liga": j.get("liga"), "casa": j["casa"], "fora": j["fora"],
                     "time_casa": j["casou"][0][0], "time_fora": j["casou"][1][0],
                     "mercado": c["mercado"], "aposta": c["aposta"], "onde": c["casa"], "odd": round(c["odd"], 4),
                     "p_justa": round(c["p_justa"], 4), "fonte": c["fonte"], "valor": round(c["valor"], 2),
                     "valor_modelo": None if c["valor_modelo"] is None else round(c["valor_modelo"], 2),
                     "destaque": c["destaque"], "pouco_dado": c["pouco_dado"], "chave": c["chave"]})
    return fora


def ganhou(mapas: List[Dict[str, Any]], chave: Dict[str, Any]) -> Optional[bool]:
    """Pura. mapas: [{"n", "rc", "rf"}] (rounds da casa e da fora em cada mapa jogado).
    None = nao da para conferir (mercado desconhecido, mapa nao jogado, serie empatada)."""
    if not mapas:
        return None
    vc = sum(1 for m in mapas if m["rc"] > m["rf"])
    vf = len(mapas) - vc
    t, lado = chave.get("tipo"), chave.get("lado")
    if t == "venc":
        if vc == vf:
            return None
        return (vc > vf) == (lado == "casa")
    if t == "hc_mapas":
        saldo = (vc - vf) if lado == "casa" else (vf - vc)
        return saldo + float(chave["linha"]) > 0
    if t == "tot_mapas":
        return (len(mapas) > float(chave["linha"])) == (lado == "over")
    if t == "hc_rounds":
        m = next((x for x in mapas if x["n"] == chave.get("mapa")), None)
        if m is None:
            return None
        saldo = (m["rc"] - m["rf"]) if lado == "casa" else (m["rf"] - m["rc"])
        return saldo + float(chave["linha"]) > 0
    return None


def mapas_do_jogo(d: pd.DataFrame, r: dict) -> list:
    """Os mapas da serie nos dados, na orientacao casa/fora da aposta."""
    if not r.get("inicio_utc") or not r.get("time_casa") or not r.get("time_fora"):
        return []
    ini = pd.Timestamp(r["inicio_utc"]).tz_localize(None)
    j = d[(d.dt >= ini - pd.Timedelta(hours=12)) & (d.dt <= ini + pd.Timedelta(hours=18))]
    a, b = r["time_casa"], r["time_fora"]
    ab, ba = j[(j.time1 == a) & (j.time2 == b)], j[(j.time1 == b) & (j.time2 == a)]
    if ab.empty and ba.empty:
        return []
    s, direto = (ab, True) if not ab.empty else (ba, False)
    s = s[s.pagina == s.pagina.iloc[0]]
    return [{"n": int(x.mapa_n), "rc": int(x.rounds1 if direto else x.rounds2),
             "rf": int(x.rounds2 if direto else x.rounds1)} for x in s.itertuples(index=False)]


def ultimas(regs: list) -> list:
    """Pura: por aposta, a ultima indicacao lida ANTES do inicio."""
    ult: dict = {}
    for r in regs:
        if not r.get("inicio_utc") or str(r["lido_em"])[:19] >= str(r["inicio_utc"]).replace(" ", "T")[:19]:
            continue
        k = (r["jogo"], r["mercado"], r["aposta"], r["onde"])
        if k not in ult or r["lido_em"] > ult[k]["lido_em"]:
            ult[k] = r
    return list(ult.values())


def resumo(conferidas: list) -> dict:
    """Pura: conferidas = [{... "lucro": float}]. Lucro, ROI e IC95 por recorte."""
    def rec(ls):
        if not ls:
            return {"n": 0}
        lu = [l["lucro"] for l in ls]
        rnd = random.Random(7)
        b = sorted(sum(rnd.choice(lu) for _ in lu) / len(lu) for _ in range(2000))
        return {"n": len(lu), "acertos": sum(1 for x in lu if x > 0), "lucro": round(sum(lu), 2),
                "roi": round(sum(lu) / len(lu), 3), "ic95_roi": [round(b[50], 3), round(b[1949], 3)]}
    return {"todas": rec(conferidas),
            "justa_pinnacle": rec([l for l in conferidas if l["fonte"] == "Pinnacle"]),
            "justa_modelo": rec([l for l in conferidas if l["fonte"] == "modelo"]),
            "destaque": rec([l for l in conferidas if l["destaque"]]),
            "sem_destaque": rec([l for l in conferidas if not l["destaque"]])}


def placar(d: pd.DataFrame, regs: list) -> dict:
    conf = []
    for r in ultimas(regs):
        g = ganhou(mapas_do_jogo(d, r), r.get("chave") or {})
        if g is None:
            continue
        conf.append({**r, "ganhou": g, "lucro": (r["odd"] - 1) if g else -1.0})
    return {"resumo": resumo(conf), "linhas": conf}


# ---- O FECHAMENTO DA PINNACLE (18/12/2026) ------------------------------------------------------
# Ele mandou o texto "The Quantitative Edge in Sports Pricing" e pediu para ver se faz sentido. O
# lucro em dinheiro so aparece com milhares de apostas; "a odd pega bateu a Pinnacle justa no
# fechamento" aparece com centenas. Medido em 18/12: comprar na Polymarket quando ela paga mais que
# a Pinnacle justa bateu o fechamento em ~77% das vezes no CS (+3,7% a +4,2% em media).
# Fechamento = a ULTIMA leitura do robo da Pinnacle (odds_cs2_historico.jsonl) antes do inicio.
_ENFEITE = re.compile(r"\b(team|gaming|esports?|e-sports|club|clan|gg)\b", re.I)
JANELA_H = 6.0
LADOS = {"casa": "home", "fora": "away", "over": "over", "under": "under"}
OPOSTO = {"home": "away", "away": "home", "over": "under", "under": "over"}


def _k(n: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", _ENFEITE.sub(" ", str(n or "").lower()))


def mesmo_time(a: Any, b: Any) -> bool:
    ka, kb = _k(a), _k(b)
    if not ka or not kb:
        return False
    curto, longo = sorted((ka, kb), key=len)
    return ka == kb or (len(curto) >= 3 and (longo.startswith(curto) or longo.endswith(curto)))


def _t(v: Any):
    try:
        t = pd.Timestamp(str(v).replace(" ", "T"))
        return t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
    except (ValueError, TypeError):
        return None


def jogo_da_pinnacle(r: Mapping[str, Any], partidas: List[Mapping[str, Any]]):
    """(partida da Pinnacle, invertido) da aposta. Pura."""
    t0 = _t(r.get("inicio_utc"))
    for p in partidas:
        if isinstance(r.get("jogo"), int) and p.get("id") == r["jogo"]:
            return p, False
    for p in partidas:
        t1 = _t(p.get("inicio_utc"))
        if t0 is None or t1 is None or abs((t0 - t1).total_seconds()) > JANELA_H * 3600:
            continue
        nc = [r.get("casa"), r.get("time_casa")]
        nf = [r.get("fora"), r.get("time_fora")]
        c1 = any(mesmo_time(p.get("casa"), n) for n in nc) and any(mesmo_time(p.get("fora"), n) for n in nf)
        c2 = any(mesmo_time(p.get("casa"), n) for n in nf) and any(mesmo_time(p.get("fora"), n) for n in nc)
        if c1 != c2:
            return p, c2
    return None, False


def _mercado(chave: Mapping[str, Any]):
    """(tipo, periodo) da Pinnacle para a chave da aposta, ou None."""
    t = chave.get("tipo")
    return {"venc": ("moneyline", 0), "hc_mapas": ("spread", 0), "tot_mapas": ("total", 0)}.get(t) or (
        ("spread", int(chave.get("mapa") or 0)) if t == "hc_rounds" and chave.get("mapa") else None)


def fechamento(r: Mapping[str, Any], partidas: List[Mapping[str, Any]], linhas_do_jogo) -> Optional[Dict[str, Any]]:
    """{p_fech, justa_fech, clv_pct} da aposta pela Pinnacle sem margem no fechamento, ou None. Pura."""
    ch = r.get("chave") or {}
    mk, lado = _mercado(ch), LADOS.get(str(ch.get("lado")))
    odd = r.get("odd")
    if mk is None or lado is None or not odd:
        return None
    p, inv = jogo_da_pinnacle(r, partidas)
    if p is None:
        return None
    if inv and lado in ("home", "away"):
        lado = OPOSTO[lado]
    ini = _t(p.get("inicio_utc"))
    L = None if ch.get("linha") is None else float(ch["linha"])
    ult: Dict[tuple, tuple] = {}
    for l in linhas_do_jogo(p.get("id")) or []:
        if l.get("matchup") != l.get("jogo") or l.get("alternativa") is True and mk[0] == "moneyline":
            continue
        if (l.get("tipo"), l.get("periodo")) != mk or l.get("lado") not in OPOSTO:
            continue
        t = _t(l.get("lido_em"))
        if t is None or (ini is not None and t >= ini):
            continue
        k = (l["lado"], None if l.get("pontos") is None else float(l["pontos"]))
        if k not in ult or t >= ult[k][0]:
            ult[k] = (t, float(l["odd"]))
    if mk[0] == "moneyline":
        a, b = ult.get((lado, None)), ult.get((OPOSTO[lado], None))
    elif mk[0] == "spread":
        a, b = ult.get((lado, L)), ult.get((OPOSTO[lado], -L if L is not None else None))
    else:
        a, b = ult.get((lado, L)), ult.get((OPOSTO[lado], L))
    if not a or not b or a[1] <= 1 or b[1] <= 1:
        return None
    pj = (1 / a[1]) / (1 / a[1] + 1 / b[1])
    return {"p_fech": round(pj, 4), "justa_fech": round(1 / pj, 2), "clv_pct": round((pj * float(odd) - 1) * 100, 1)}


def historico_pinnacle(raiz: Path = RAIZ):
    """(partidas, {jogo: [linhas]}) dos arquivos do robo da Pinnacle do CS."""
    partidas, por_jogo = [], {}
    for arq, alvo in (("odds_cs2_partidas.jsonl", "p"), ("odds_cs2_historico.jsonl", "h")):
        try:
            txt = (raiz / arq).read_text(encoding="utf-8")
        except OSError:
            continue
        for t in txt.splitlines():
            try:
                x = json.loads(t)
            except ValueError:
                continue
            if alvo == "p":
                partidas.append(x)
            else:
                por_jogo.setdefault(x.get("jogo"), []).append(x)
    return partidas, por_jogo


def resumo_do_fechamento(ls: list) -> dict:
    """Pura: {n, bateu, pct_bateu, media_pct} das apostas com clv_pct."""
    v = [float(l["clv_pct"]) for l in ls if l.get("clv_pct") is not None]
    if not v:
        return {"n": 0}
    b = sum(1 for x in v if x > 0)
    return {"n": len(v), "bateu": b, "pct_bateu": round(100 * b / len(v)), "media_pct": round(sum(v) / len(v), 1)}


def carregar() -> list:
    if not SAIDA.exists():
        return []
    return [json.loads(t) for t in SAIDA.read_text(encoding="utf-8").splitlines() if t.strip()]


def registrar() -> int:
    """No robo: monta a lista como o app e acrescenta ao arquivo."""
    import apostas_cs as ap
    import precos_core as pc
    import rondas as rd
    odds = json.loads((RAIZ / "odds_cs2.json").read_text(encoding="utf-8"))

    def _le(nome):
        try:
            return json.loads((RAIZ / nome).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
    est = pc.Estado()
    tab = rd.Tabela(pc.KAPPA_ROUNDS)
    casas = _le("odds_casas_cs2.json")
    try:
        h = (pd.Timestamp.utcnow().tz_localize(None) - pd.Timestamp(casas["lido_em"]).tz_localize(None)).total_seconds() / 3600
        casas_jogos = casas.get("jogos", []) if h <= 36 else []
    except (KeyError, ValueError):
        casas_jogos = []
    jogos = pc.calcular(est, pc.montar_jogos(est, _le("agenda_cs.json"), odds, poly=_le("polymarket_cs.json")))
    c = []
    for j in jogos:
        if j.get("precificado"):
            c += ap.candidatos(j, pc.rounds_da_polymarket(j, tab),
                               pc.outras_casas(j, casas_jogos, est) if casas_jogos else None)
    agora = pd.Timestamp.utcnow().strftime("%Y-%m-%dT%H:%M:%S+00:00")
    novas = linhas_para_gravar(ap.melhores_nas_casas(c), agora)
    with SAIDA.open("a", encoding="utf-8") as f:
        for l in novas:
            f.write(json.dumps(l, ensure_ascii=False) + "\n")
    print(f"[apostas] {len(novas)} indicacoes gravadas ({len(c)} candidatas em {len(jogos)} jogos)")
    return 0


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    if "--registrar" in sys.argv:
        return registrar()
    import base_elo as be
    regs = carregar()
    pl = placar(be.carregar(incluir_c=True), regs)
    print(json.dumps(pl["resumo"], ensure_ascii=False, indent=1))
    partidas, por_jogo = historico_pinnacle()
    med = []
    for r in ultimas(regs):
        f = fechamento(r, partidas, lambda j: por_jogo.get(j, []))
        if f:
            med.append({**r, **f})
    print("Contra o fechamento da Pinnacle (18/12/2026):")
    print(json.dumps({"todas": resumo_do_fechamento(med),
                      "justa_pinnacle": resumo_do_fechamento([m for m in med if m["fonte"] == "Pinnacle"]),
                      "justa_modelo": resumo_do_fechamento([m for m in med if m["fonte"] == "modelo"])},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
