# -*- coding: utf-8 -*-
"""KILLS e DUELOS do CS2, no fim de cada confronto (10/12/2026; 11/12: sem aba propria, com as linhas das casas).
Modelo: kills_jogador.py; dados: coletor_cito.py.

Medido as cegas (medir_kills.py, medir_kills_m12.py, medir_duelo.py), dobra B 26/11-10/12/2026:
  kills no mapa   +0,026 IC95 [+0,019; +0,032] sobre o historico do jogador; +0,019 sobre a moeda
  kills mapas 1-2 +0,032 IC95 [+0,019; +0,044]; +0,035 sobre a moeda
  duelo           +0,019 IC95 [+0,011; +0,027] sobre o historico
O que AINDA NAO foi medido: contra a LINHA DA CASA. As linhas (PrizePicks/Underdog/Sleeper) vem da Cito
(/cs2/props, teste gratis ate 13/12/2026) e ficam guardadas em dados_cito/props/ para essa medicao.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

import coletor_cito as cc
from auto_altura import SCRIPT as _AUTO   # 22/12/2026: bloco ajusta a propria altura (celular)
import kills_jogador as kj

PARAMS = dict(a_jog=150, b_adv=300, meia_vida=None, com_adv=False)   # escolhido na dobra A
POUCO = 5      # menos mapas que isso: o numero e quase so a media geral
DESTAQUE = 1.72
MERCADOS = {"kills_map_1": 1, "kills_maps_1_2": 2, "kills_maps_1_3": 3}
CASAS = {"prizepicks": "PrizePicks", "underdog": "Underdog", "sleeper": "Sleeper"}
# PrizePicks nao da odd por pick: o Power Play de 2 paga 3x -> por pick equivale a raiz(3) = 1,73
PAG_PRIZEPICKS = 3 ** 0.5
PROPS_CACHE = cc.RAIZ / "cache_props_cito.json"     # leitura do proprio app (fora do git)
RELER_PROPS_MIN = 60     # linha mais velha que isso: le de novo (1 chamada da Cito)
ESPERA_ERRO_H = 6        # a Cito recusou: nao insiste antes disso
JANELA_JOGO_H = 12
DESCONFIA = 15.0         # vantagem acima disso (em %): mais provavel o modelo nao saber algo (reserva, papel)


REPO_DADOS = "BOLINAKT/gabinete-cs-dados"
BAIXAR_NUVEM_MIN = 60


def baixar_dados_nuvem(token: str, pasta: Path | None = None, agora: float | None = None, get=None) -> int:
    """App na NUVEM (11/12/2026): os dados da Cito moram no repositorio PRIVADO (os termos proibem redistribuir),
    entao o app baixa detalhes/ e props/ com um token so de leitura (segredo CITO_DADOS_TOKEN), no maximo 1 vez
    por hora. Devolve quantos arquivos baixou (0 = ainda fresco)."""
    import time
    import urllib.request
    pasta = Path(pasta or cc.DADOS)
    marca = pasta / ".baixado_em"
    agora = agora if agora is not None else time.time()
    try:
        if agora - float(marca.read_text()) < BAIXAR_NUVEM_MIN * 60 and any((pasta / "detalhes").glob("*.jsonl")):
            return 0
    except (OSError, ValueError):
        pass

    def _get(caminho, raw=False):
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO_DADOS}/contents/{caminho}", headers={
            "Authorization": f"Bearer {token}", "User-Agent": "gabinete-cs",
            "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read() if raw else json.load(r)
    get = get or _get
    n = 0
    for sub in ("detalhes", "props"):
        try:
            itens = [x for x in get(sub) if str(x.get("name", "")).endswith(".jsonl")]
        except Exception:  # noqa: BLE001 -- props/ pode nao existir ainda
            if sub == "detalhes":
                raise
            continue
        if sub == "props":
            itens = sorted(itens, key=lambda x: x["name"])[-1:]   # so o mes corrente
        (pasta / sub).mkdir(parents=True, exist_ok=True)
        for x in itens:
            dado = get(f"{sub}/{x['name']}", raw=True)
            tmp = pasta / sub / (x["name"] + ".tmp")
            tmp.write_bytes(dado)
            tmp.replace(pasta / sub / x["name"])
            n += 1
    marca.write_text(str(agora))
    return n


def _preparar_nuvem(st) -> str | None:
    """Na nuvem: baixa os dados se houver o segredo. Devolve um aviso (texto) se nao deu."""
    try:
        token = st.secrets.get("CITO_DADOS_TOKEN")
    except Exception:  # noqa: BLE001
        token = None
    if not token:
        return "falta o segredo CITO_DADOS_TOKEN no app da nuvem"
    try:
        baixar_dados_nuvem(str(token))
    except Exception as e:  # noqa: BLE001
        return f"não consegui baixar os dados da Cito ({type(e).__name__})"
    return None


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
    for suf in ("esports", "esport", "gaming", "team"):   # "G2 Esports" (Liquipedia) = "G2" (Cito)
        if s.endswith(suf) and len(s) >= len(suf) + 2:
            s = s[:-len(suf)]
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
        pmf = kj.pmf_mapas(m, r.player_id, n_mapas)
        linhas.append({"Jogador": r.jogador + (" ⚠ pouco dado" if r.mapas < POUCO else ""),
                       "Mapas na base": int(r.mapas), "Média/mapa": round(float(r.media), 1),
                       "Kills esperados": round(float(np.dot(np.arange(len(pmf)), pmf)), 1),
                       "Linha justa": L, "Over (justa)": odd(p), "Under (justa)": odd(1 - p)})
    return pd.DataFrame(linhas)


# ----------------------------------------------------------------- linhas das casas (puras)
def p_lados(m, pid, linha: float, n_mapas: int) -> tuple:
    """(P over, P devolve, P under). Linha inteira (PrizePicks 30) tem empate = devolve. Pura."""
    pmf = kj.pmf_mapas(m, pid, n_mapas)
    k = math.floor(linha)
    if linha == k:
        return float(pmf[k + 1:].sum()), float(pmf[k]) if k < len(pmf) else 0.0, float(pmf[:k].sum())
    return float(pmf[k + 1:].sum()), 0.0, float(pmf[:k + 1].sum())


def pagamento(prop: dict, lado: str):
    """Quanto a casa paga por 1 (odd decimal) neste lado; (valor, e_equivalente). None se nao ha. Pura."""
    v = prop.get(lado) or {}
    if v.get("decimal"):
        return float(v["decimal"]), False
    if v.get("multiplier"):
        return float(v["multiplier"]), False
    if prop.get("provider") == "prizepicks":
        return PAG_PRIZEPICKS, True
    return None, False


def vantagem(p_ganha: float, p_devolve: float, pag) -> float | None:
    """Retorno esperado por 1 apostado: p*odd + devolve - 1. Pura."""
    if not pag:
        return None
    return p_ganha * pag + p_devolve - 1


def _ts(x):
    try:
        return datetime.fromisoformat(str(x).replace("Z", "+00:00"))
    except ValueError:
        return None


def props_do_jogo(props: list, ids_times: set, inicio_utc=None) -> list:
    """Linhas de KILLS deste confronto: o jogador e de um dos dois times e a partida e a mesma (o outro
    time tambem bate, ou o adversario escrito bate) e comeca perto do horario. Sem repetir: fica a leitura
    mais nova de cada (casa, jogador, mercado). Pura."""
    ids_times = {t for t in ids_times if t}
    ini = _ts(inicio_utc) if inicio_utc else None
    # partidas (matchId) que tem jogadores dos DOIS times -- a Cito junta as casas no mesmo matchId
    times_por_partida: dict = {}
    for p in props:
        times_por_partida.setdefault(p.get("matchId"), set()).add((p.get("team") or {}).get("id"))
    melhor: dict = {}
    for p in props:
        if p.get("market") not in MERCADOS or (p.get("team") or {}).get("id") not in ids_times:
            continue
        if len(ids_times) == 2 and not ids_times <= times_por_partida.get(p.get("matchId"), set()):
            continue
        if ini is not None:
            t = _ts(p.get("startsAt"))
            if t is None or abs(t - ini) > timedelta(hours=JANELA_JOGO_H):
                continue
        ch = (p.get("provider"), (p.get("player") or {}).get("id"), p.get("market"))
        if ch not in melhor or str(p.get("lido_em")) >= str(melhor[ch].get("lido_em")):
            melhor[ch] = p
    return list(melhor.values())


def outro_time(props: list, tid, inicio_utc=None):
    """O adversario de `tid` pelas linhas das casas (mesma partida, mesmo horario) -- quando o nome da
    Liquipedia nao bate com o da Cito. None se nao ha ou se e ambiguo. Pura."""
    ini = _ts(inicio_utc) if inicio_utc else None
    outros = set()
    partidas = {p.get("matchId") for p in props if (p.get("team") or {}).get("id") == tid
                and (ini is None or (_ts(p.get("startsAt")) and abs(_ts(p.get("startsAt")) - ini)
                                     <= timedelta(hours=JANELA_JOGO_H)))}
    for p in props:
        t = (p.get("team") or {}).get("id")
        if p.get("matchId") in partidas and t and t != tid:
            outros.add(t)
    return outros.pop() if len(outros) == 1 else None


def analisar(m, props: list, conhecidos: set) -> pd.DataFrame:
    """Uma linha por (casa, jogador, mercado): chance do modelo, odd justa, pagamento e vantagem. Pura."""
    out = []
    for p in props:
        pid = (p.get("player") or {}).get("id")
        n = MERCADOS[p["market"]]
        L = float(p["line"])
        linha = {"Jogador": (p.get("player") or {}).get("ign"), "Time": (p.get("team") or {}).get("name"),
                 "Casa": CASAS.get(p.get("provider"), p.get("provider")),
                 "Mercado": {1: "Mapa 1", 2: "Mapas 1-2", 3: "Mapas 1-3"}[n], "Linha": L}
        if pid not in conhecidos:
            out.append({**linha, "Melhor lado": "jogador fora da base", "Chance": None, "Justa": "—",
                        "Paga": "—", "Vantagem": None})
            continue
        po, pd_, pu = p_lados(m, pid, L, n)
        lados = []
        for nome, pg_, pp_ in (("Over", po, "over"), ("Under", pu, "under")):
            pag, equiv = pagamento(p, pp_)
            lados.append((nome, pg_, pag, equiv, vantagem(pg_, pd_, pag)))
        # o lado com mais vantagem (sem pagamento: o lado mais provavel)
        nome, pg_, pag, equiv, v = max(lados, key=lambda x: (x[4] if x[4] is not None else -9, x[1]))
        sem = pg_ / (1 - pd_) if pd_ < 1 else pg_
        if v is not None and 100 * v > DESCONFIA:
            nome += " ⚠"
        out.append({**linha, "Melhor lado": nome, "Chance": round(100 * pg_, 1), "Justa": odd(sem),
                    "Paga": "—" if not pag else f"{pag:.2f}" + (" (eq.)" if equiv else ""),
                    "Vantagem": None if v is None else round(100 * v, 1)})
    df = pd.DataFrame(out)
    if not df.empty:
        df = df.sort_values("Vantagem", ascending=False, na_position="last").reset_index(drop=True)
    return df


# ----------------------------------------------------------------- linhas das casas (disco/rede)
def _ler_cache() -> dict:
    try:
        return json.loads(PROPS_CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ultima_do_robo() -> tuple:
    """(lido_em, props) da leitura MAIS NOVA que o robo guardou em dados_cito/props/."""
    pasta = cc.DADOS / "props"
    arqs = sorted(pasta.glob("*.jsonl")) if pasta.is_dir() else []
    if not arqs:
        return None, []
    xs = [json.loads(ln) for ln in arqs[-1].read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not xs:
        return None, []
    ult = max(str(x.get("lido_em")) for x in xs)
    return ult, [x for x in xs if str(x.get("lido_em")) == ult]


def ler_props(agora: datetime | None = None, pode_buscar: bool = True, forcar: bool = False, buscar=None) -> dict:
    """{props, lido_em, fonte, erro, teste_ate}: a leitura mais nova (do app ou do robo); se tiver mais de
    RELER_PROPS_MIN minutos, le de novo na Cito (1 chamada) -- menos se ela recusou ha pouco."""
    agora = agora or datetime.now(timezone.utc)
    c = _ler_cache()
    r_lido, r_props = _ultima_do_robo()
    if r_lido and str(r_lido) > str(c.get("lido_em") or ""):
        c = {**c, "lido_em": r_lido, "props": r_props, "fonte": "robô"}
    idade = (agora - _ts(c["lido_em"])) if c.get("lido_em") and _ts(c["lido_em"]) else None
    velha = idade is None or idade > timedelta(minutes=RELER_PROPS_MIN)
    errou = _ts(c.get("erro_em")) if c.get("erro_em") else None
    pausa = errou is not None and agora - errou < timedelta(hours=ESPERA_ERRO_H)
    if pode_buscar and (forcar or (velha and not pausa)):
        try:
            r = (buscar or _buscar_cito)()
            lido = agora.isoformat(timespec="seconds")
            novo = {"lido_em": lido, "fonte": "lida agora", "erro": None, "erro_em": None,
                    "teste_ate": (r.get("oddsTrial") or {}).get("endsAt"),
                    "props": [cc.enxugar_prop(x, lido) for x in ((r.get("data") or {}).get("props") or [])]}
            c = novo
        except (RuntimeError, OSError, ValueError, SystemExit) as e:
            c = {**c, "erro": str(e) or type(e).__name__, "erro_em": agora.isoformat(timespec="seconds")}
        try:
            PROPS_CACHE.write_text(json.dumps(c, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    c.setdefault("props", [])
    return c


def _buscar_cito() -> dict:
    return cc.Cito(cc._chave()).get("/cs2/props?limit=500")


# ----------------------------------------------------------------- tela
def _marcar(estado, chave) -> None:
    estado[chave] = True


def cartoes(m, df, time_id, props: list, n_mapas: int, manual: dict | None = None) -> list:
    """Um cartao por jogador do elenco atual. Linha = a que voce DIGITOU da Stake; senao a que MAIS casas
    oferecem; senao a justa do modelo. Lado que entra = o de odd justa menor. Embaixo de cada lado: a odd da
    Stake (se digitou) ou a casa que paga mais NESSA linha. Pura."""
    mercado = {1: "kills_map_1", 2: "kills_maps_1_2", 3: "kills_maps_1_3"}[n_mapas]
    manual = manual or {}
    out = []
    for r in elenco(df, time_id).itertuples():
        meus = [p for p in props if (p.get("player") or {}).get("id") == r.player_id and p.get("market") == mercado]
        por_linha: dict = {}
        for p in meus:
            por_linha.setdefault(float(p["line"]), []).append(p)
        justa = linha_justa(m, r.player_id, n_mapas)

        def _com_odd(x):   # casas com odd de verdade nessa linha (PrizePicks so da a linha)
            return sum(1 for p in por_linha[x] if any(pagamento(p, c)[0] and not pagamento(p, c)[1]
                                                    for c in ("over", "under")))
        mine = manual.get(r.player_id)
        if mine:
            L = float(mine[0])
        else:
            L = max(por_linha, key=lambda x: (_com_odd(x), len(por_linha[x]), -abs(x - justa))) if por_linha else justa
        po, pdv, pu = p_lados(m, r.player_id, L, n_mapas)
        lados = {}
        for i, (nome, pg_, chave) in enumerate((("Over", po, "over"), ("Under", pu, "under"))):
            sem = pg_ / (1 - pdv) if pdv < 1 else pg_
            casa = None
            if mine and mine[1 + i] and mine[1 + i] > 1:
                casa = ("Stake", float(mine[1 + i]), vantagem(pg_, pdv, float(mine[1 + i])))
            elif not mine:
                for p in por_linha.get(L, []):
                    pag, equiv = pagamento(p, chave)
                    if pag and not equiv and (casa is None or pag > casa[1]):
                        casa = (CASAS.get(p.get("provider"), p.get("provider")), pag, vantagem(pg_, pdv, pag))
            lados[nome] = {"justa": 1 / sem if sem > 0 else None, "casa": casa}
        entra = min(lados, key=lambda k: lados[k]["justa"] or 99)
        so_linha = [] if mine else sorted({CASAS.get(p.get("provider"), p.get("provider")) for p in por_linha.get(L, [])
                                           if not any(pagamento(p, c)[0] and not pagamento(p, c)[1]
                                                      for c in ("over", "under"))})
        outras = [] if mine else sorted({f"{CASAS.get(p.get('provider'), p.get('provider'))} {float(p['line']):g}"
                                         for x, ps_ in por_linha.items() if x != L for p in ps_})
        origem = "Stake" if mine else ("casa" if por_linha else "modelo")
        out.append({"pid": r.player_id, "jogador": r.jogador, "pouco": r.mapas < POUCO, "linha": L,
                    "da_casa": origem != "modelo", "origem": origem,
                    "lados": lados, "entra": entra, "so_linha": so_linha, "outras": outras})
    return out


CSS_K = """<style>
  .kt { display:flex; gap:14px; flex-wrap:wrap; }
  .kcol { flex:1 1 320px; min-width:280px; }
  .kcol h3 { margin:0 0 6px; font-size:12px; font-weight:800; letter-spacing:.07em; text-transform:uppercase;
             color:var(--modelo); }
  .kc { display:grid; grid-template-columns:1.15fr 1fr 1fr; gap:6px; align-items:stretch; padding:7px 8px;
        background:var(--painel); border:1px solid var(--borda); border-radius:10px; margin-bottom:6px; height:92px; }
  .kc.stake { border-color:rgba(217,164,65,0.55); }
  .kn { display:flex; flex-direction:column; justify-content:center; min-width:0; }
  .kn b { font-size:14px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .kn .ln { color:var(--fraco); font-size:12px; margin-top:3px; }
  .kn .ln b { font-size:13px; color:var(--texto); }
  .kn .ou { color:var(--fraco); font-size:10.5px; margin-top:2px; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
  .ks { border:1px solid var(--linha); border-radius:8px; display:flex; flex-direction:column; align-items:center;
        justify-content:center; gap:1px; background:var(--cab); min-width:0; }
  .ks .lab { font-size:11px; color:var(--fraco); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; max-width:100%; }
  .ks .o { font-size:17px; font-weight:800; color:var(--fraco); }
  .ks.entra { box-shadow:inset 0 0 0 2px var(--modelo); }
  .ks.entra .o { color:var(--modelo); }
  .ks.forte .o::after { content:" ★"; font-size:12px; }
  .ks .cs { font-size:11px; color:var(--fraco); }
  .ks .cs b { color:var(--pin); }
  .ks.valor { background:var(--verde-fundo); box-shadow:inset 0 0 0 2px var(--verde-borda); }
  .ks .vv { font-size:10.5px; font-weight:800; color:var(--boa); }
  .ks .vv.dx { color:var(--pin); }
  .ks .vv.neg { color:var(--ruim); font-weight:700; }
  .duelo { display:grid; grid-template-columns:1fr 1fr; gap:6px; padding:7px 8px; background:var(--painel);
           border:1px solid var(--borda); border-radius:10px; height:78px; }
</style>"""


def _html_cartao(c: dict, merc: str) -> str:
    from html import escape
    lados = []
    for lado in ("Over", "Under"):
        x = c["lados"][lado]
        classe = "ks"
        if lado == c["entra"]:
            classe += " entra" + (" forte" if x["justa"] and x["justa"] < DESTAQUE else "")
        casa_txt = '<span class="cs">sem odd da casa</span>'
        if x["casa"]:
            nome_c, pag, v = x["casa"]
            casa_txt = f'<span class="cs">{escape(nome_c)} <b>{pag:.2f}</b></span>'
            if v is not None and v >= 0.01:
                classe += " valor"
                dx = 100 * v > DESCONFIA
                casa_txt += f'<span class="vv{" dx" if dx else ""}">{"⚠ " if dx else ""}+{100 * v:.0f}%</span>'
            elif v is not None and c["origem"] == "Stake":
                casa_txt += f'<span class="vv neg">{100 * v:+.0f}%</span>'
        elif c["so_linha"]:
            casa_txt = f'<span class="cs">{escape(", ".join(c["so_linha"]))} (sem odd)</span>'
        justa = f'{x["justa"]:.2f}' if x["justa"] else "—"
        lados.append(f'<div class="{classe}"><span class="lab">{lado} {c["linha"]:g}</span>'
                     f'<span class="o">{justa}</span>{casa_txt}</div>')
    ln = f'linha <b>{c["linha"]:g}</b>' + {"Stake": " · Stake", "casa": "", "modelo": " · justa do modelo"}[c["origem"]]
    ou = ("outras: " + ", ".join(c["outras"])) if c["outras"] else ("⚠ pouco dado" if c["pouco"] else merc)
    return (f'<div class="kc{" stake" if c["origem"] == "Stake" else ""}"><div class="kn"><b>{escape(c["jogador"])}</b>'
            f'<span class="ln">{ln}</span><span class="ou">{escape(ou)}</span></div>{"".join(lados)}</div>')


MERC_TXT = {1: "Kills por mapa (1, 2 ou 3)", 2: "Kills mapas 1-2", 3: "Kills mapas 1-3"}


def html_cartoes(times_cart: list, n_mapas: int) -> str:
    """Cartoes no visual do app (mesmo CSS do tela_cs)."""
    from html import escape
    import tela_cs as tl
    merc = MERC_TXT[n_mapas]
    cols = []
    for nome, cs in times_cart:
        cards = "".join(_html_cartao(c, merc) for c in cs)
        cols.append(f'<div class="kcol"><h3>{escape(nome)}</h3>{cards or "<div class=nada>sem elenco</div>"}</div>')
    nota = ('<div class="nota">Odd grande = <b>justa do modelo</b>; a de borda azul (a menor) é o lado que entra '
            '(★ abaixo de 1,72). Embaixo, a odd da casa (borda dourada = linha da Stake que você digitou); '
            '<b style="color:var(--boa)">verde</b> = a casa paga acima da justa. ⚠ = vantagem acima de 15%: confira '
            'a escalação antes. Modelo ainda não medido contra a linha da casa.</div>')
    return tl.pagina(CSS_K + '<div class="kt">' + "".join(cols) + "</div>" + nota)


def html_duelo(na: str, nb: str, ga: float, em: float, gb: float) -> str:
    """Duelo no mesmo visual: dois lados, a odd justa (sem o empate); a menor entra."""
    from html import escape
    import tela_cs as tl
    sem = ga + gb
    caixas = []
    for nome, p in ((na, ga / sem), (nb, gb / sem)):
        o = 1 / p if p > 0 else None
        entra = p >= 0.5
        caixas.append(f'<div class="ks{" entra" if entra else ""}{" forte" if entra and o and o < DESTAQUE else ""}">'
                      f'<span class="lab">{escape(nome)} mata mais</span><span class="o">{o:.2f}</span>'
                      f'<span class="cs">{100 * p:.0f}%</span></div>')
    return tl.pagina(CSS_K + f'<div class="duelo">{"".join(caixas)}</div><div class="nota">Empate em kills '
                     f'{100 * em:.1f}% (costuma devolver; as odds já tiram o empate). Os dois jogam os mesmos rounds.</div>')


def _estilo(st) -> None:
    """Os campos de digitar no visual dos cartoes (painel escuro, borda, topo dourado da Stake)."""
    st.markdown("""<style>
      div[class*="st-key-kstake_"], div[class*="st-key-kduelo_"] {
        background:rgba(255,255,255,0.035); border:1px solid rgba(255,255,255,0.12); border-radius:12px;
        padding:10px 12px 4px; }
      div[class*="st-key-kstake_"] { border-top:3px solid #d9a441; }
      div[class*="st-key-kduelo_"] { border-top:3px solid #2daac4; }
      div[class*="st-key-kstake_"] label p, div[class*="st-key-kduelo_"] label p { font-size:11.5px; opacity:.8; }
      .ktit { font-weight:800; letter-spacing:.07em; font-size:12px; text-transform:uppercase; margin:0 0 2px; }
    </style>""", unsafe_allow_html=True)


def render(st, casa: str | None = None, fora: str | None = None, chave: str = "k", inicio_utc=None,
           bo=None, nuvem: bool = False) -> None:
    """11/12/2026 (ele): "como se fosse uma casa mesmo" -- um cartao por jogador: nome, linha embaixo, Over e
    Under do lado com a odd justa; a MENOR e a que entra; embaixo, a odd da casa. A linha da Stake e o duelo
    ficam EM CIMA dos cartoes, no mesmo visual; a linha digitada vai para o cartao do jogador."""
    import streamlit.components.v1 as components
    aviso_nuvem = _preparar_nuvem(st) if nuvem else None
    df, m = _base_cache(st)
    if df is None:
        n = len(list(Path(cc.DETALHES).glob("*.jsonl"))) if Path(cc.DETALHES).is_dir() else 0
        st.info(f"Não achei jogadores da Cito ({n} arquivo(s)). "
                + (f"Na nuvem: {aviso_nuvem}." if nuvem else "Feche e abra o app pelo atalho Gabinete CS2."))
        return
    t = times(df)
    nomes = dict(zip(t["time_id"], t["time"]))
    ids = list(nomes)
    info = ler_props(pode_buscar=not nuvem)
    ia, ib = achar_time(df, casa), achar_time(df, fora)
    if (ia is None) != (ib is None):   # um so achou: o outro sai das linhas das casas (mesma partida)
        o = outro_time(info["props"], ia or ib, inicio_utc)
        if o in nomes:
            ia, ib = (ia, o) if ib is None else (o, ib)
    faltou = [n for n, i in ((casa, ia), (fora, ib)) if n and i is None]
    for n in faltou:
        st.warning(f"**{n}** não está na base da Cito (últimos 30 dias). Escolha o time abaixo, se for outro nome.")
    if faltou or not (casa and fora):
        c1, c2 = st.columns(2)
        with c1:
            ia = st.selectbox("Time A", ids, index=ids.index(ia) if ia in ids else 0, format_func=nomes.get,
                              key=f"{chave}_ta")
        with c2:
            ib = st.selectbox("Time B", ids, index=ids.index(ib) if ib in ids else min(1, len(ids) - 1),
                              format_func=nomes.get, key=f"{chave}_tb")
    # 11/12/2026 (ele): "as kills sao por mapa ... linha de 16.5, 17.5" -- a Stake da kills do mapa 1, 2 e 3.
    # O modelo nao distingue o mapa (a linha justa vale para qualquer um deles); as casas de pick'em que a
    # Cito traz so tem MAPAS 1-2 somados, entao so entram aqui se um dia derem a linha de um mapa.
    n_mapas = 1
    _estilo(st)
    ea, eb = elenco(df, ia), elenco(df, ib)
    manual = st.session_state.setdefault(f"{chave}_manual", {})
    c_st, c_du = st.columns([3, 2])
    with c_st, st.container(key=f"kstake_{chave}"):
        st.markdown('<div class="ktit" style="color:#d9a441">Linha da Stake</div>', unsafe_allow_html=True)
        todos = pd.concat([ea, eb], ignore_index=True)
        if not todos.empty:
            rot = dict(zip(todos["player_id"], todos["jogador"] + " (" + todos["time"] + ")"))
            c1, c2, c3, c4 = st.columns([2.2, 1, 1, 1])
            with c1:
                pid = st.selectbox("Jogador", list(rot), format_func=rot.get, key=f"{chave}_pid")
            ant = manual.get(pid) or (linha_justa(m, pid, n_mapas), 0.0, 0.0)
            # 21/12/2026: mexer SO na linha ja leva o cartao para ela (antes so trocava depois de digitar a odd)
            tocou = f"{chave}_Ltocou_{pid}"
            with c2:
                L = st.number_input("Linha (mapa)", min_value=0.5, max_value=79.5, step=1.0, value=float(ant[0]),
                                    key=f"{chave}_L_{pid}", on_change=_marcar, args=(st.session_state, tocou))
            with c3:
                oo = st.number_input("Odd over", min_value=0.0, value=float(ant[1]), step=0.01, key=f"{chave}_oo_{pid}")
            with c4:
                ou = st.number_input("Odd under", min_value=0.0, value=float(ant[2]), step=0.01, key=f"{chave}_ou_{pid}")
            if oo > 1 or ou > 1 or st.session_state.get(tocou):
                manual[pid] = (L, oo, ou)
            else:
                manual.pop(pid, None)
            st.caption("Mude a linha ou digite a odd: o cartão do jogador passa para a linha da Stake (borda dourada).")
    with c_du, st.container(key=f"kduelo_{chave}"):
        st.markdown('<div class="ktit" style="color:#2daac4">Duelo · quem mata mais</div>', unsafe_allow_html=True)
        if not (ea.empty or eb.empty):
            ra = dict(zip(ea["player_id"], ea["jogador"]))
            rb = dict(zip(eb["player_id"], eb["jogador"]))
            c1, c2 = st.columns(2)
            with c1:
                pa = st.selectbox(nomes[ia], list(ra), format_func=ra.get, key=f"{chave}_pa")
            with c2:
                pb = st.selectbox(nomes[ib], list(rb), format_func=rb.get, key=f"{chave}_pb")
            ga, em, gb = kj.p_duelo(m, pa, pb, n_mapas)
            components.html(html_duelo(ra[pa], rb[pb], ga, em, gb) + _AUTO, height=122, scrolling=False)

    ps = props_do_jogo(info["props"], {ia, ib}, inicio_utc)
    times_cart = [(nomes[tid], cartoes(m, df, tid, ps, n_mapas, manual)) for tid in (ia, ib)]
    n_lin = max([len(c) for _, c in times_cart] or [1])
    components.html(html_cartoes(times_cart, n_mapas) + _AUTO, height=70 + 104 * n_lin, scrolling=False)
    if info.get("erro"):
        st.caption(f"⚠ A Cito não deu as linhas das casas agora ({info['erro']}); o teste grátis ia até 13/12/2026.")
    else:
        st.caption("A linha justa vale para o mapa 1, 2 ou 3 (o modelo não diferencia o mapa). As casas de pick'em "
                   "(Underdog, Sleeper, PrizePicks) só têm mapas 1-2 somados, por isso não aparecem aqui.")


@__import__("functools").lru_cache(maxsize=1)
def _base_memo(v):
    return base(v)


def _base_cache(st):
    """Base guardada por versao dos arquivos. Leitura VAZIA nao fica guardada (11/12/2026: o app leu a pasta
    no meio de um git pull e ficou mostrando 'ainda nao ha dados' com os dados la)."""
    v = _versao()
    r = _base_memo(v)
    if r[0] is None:
        _base_memo.cache_clear()
    return r
