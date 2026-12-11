# -*- coding: utf-8 -*-
"""Coletor da Cito (10/12/2026): kills, mortes, ADR... de CADA JOGADOR em CADA MAPA do CS2.

Para o modelo de kills (over/under) e duelos de jogadores. A Liquipedia nao tem esse dado; HLTV e
bo3.gg ficam atras de bloqueio (nao se contorna). A Cito tem, com chave propria dele, plano gratis.

PLANO GRATIS (medido em 10/12): 500 chamadas/mes, so os ULTIMOS 30 DIAS (mais velho da 429).
Por isso o coletor GUARDA tudo aqui no PC: a base cresce so com o tempo.
  - lista:  GET /cs2/matches/past  -> ate 200 series por chamada, com torneio, tier e VETO (quem pickou)
  - jogadores: GET /cs2/matches?ids=a,..&expand=full -> 10 series por chamada, cada mapa com playerStats
  ~28 series/dia => ~4 chamadas/dia (~120/mes). A carga inicial dos 30 dias custa ~90.

TERMOS DA CITO: proibido revender ou redistribuir os dados -> dados_cito/ NUNCA vai para o GitHub
(o repositorio e publico; esta no .gitignore). Os dados moram no repositorio PRIVADO
gabinete-cs-dados, onde o robo diario (GitHub Actions) roda e grava. A chave fica so no .streamlit/secrets.toml e nunca e
impressa.

REGRA ABSOLUTA (jogo nunca falta): dados_cito/status.json diz quantas series a lista trouxe, quantas
ja tem jogadores, e o MOTIVO de cada uma que falta (ainda nao indexada, W.O., fora da janela de 30 dias).

Uso: python coletor_cito.py            (rodada normal; o robo do gabinete-cs-dados chama 1x por dia)
     python coletor_cito.py --max 20   (teto de chamadas nesta rodada)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
# dados_cito/ e um clone do repositorio PRIVADO BOLINAKT/gabinete-cs-dados (o robo roda la todo dia);
# no GitHub Actions a pasta vem por CITO_DADOS.
DADOS = Path(os.environ.get("CITO_DADOS") or (RAIZ / "dados_cito"))
# Um arquivo POR MES (so o do mes corrente muda no git; arquivo nenhum chega perto dos 100 MB do GitHub)
SERIES = DADOS / "series"                # series/AAAA-MM.jsonl: 1 linha por serie (a da lista)
DETALHES = DADOS / "detalhes"            # detalhes/AAAA-MM.jsonl: serie + mapas + playerStats (expand=full)
JOGADORES = DADOS / "jogadores_mapas.csv"  # achatado, refeito a cada rodada (derivado: fora do git)
STATUS = DADOS / "status.json"
BASE = "https://api.citoapi.com/api/v1"
JANELA_DIAS = 30         # historico do plano gratis
LOTE = 10                # ids por chamada (cobrado ceil(ids/10))
RESERVA = 40             # chamadas que nunca gasta (sobra para o mes)
PAUSA_S = 6.5            # limite do plano: 10 chamadas/minuto
COLUNAS = ["match_id", "map_id", "data", "torneio", "tier", "bo", "map_number", "mapa", "pick_time_id",
           "rounds", "time_id", "time", "adversario_id", "adversario", "placar_time", "placar_adv",
           "venceu_mapa", "player_id", "jogador", "kills", "deaths", "assists", "adr", "kast", "rating",
           "headshots", "first_kills", "first_deaths", "forfeit"]


# ----------------------------------------------------------------- puras (testadas)
_SERIE = ("id", "startsAt", "endsAt", "bestOf", "status", "resultType", "isForfeit", "forfeitedMaps", "eventId",
          "eventName", "stageName", "team1Id", "team2Id", "team1Name", "team2Name", "team1Score", "team2Score",
          "winnerTeamId", "vetoStatus")
_EVENTO = ("id", "name", "tier", "prestigeScore", "prizePool", "region", "isLan", "startsAt", "endsAt", "teamCount")
_VETO = ("map", "order", "action", "teamId", "mapNumber", "played")
_MAPA = ("id", "mapNumber", "mapName", "mapNameCanonical", "status", "team1Score", "team2Score", "team1Halves",
         "team2Halves", "winnerTeamId", "roundsPlayed", "durationRounds", "pickTeamId", "resultType",
         "forfeitStage", "isForfeit", "statsEligible", "unavailableReason")
_JOGADOR = ("playerId", "playerName", "teamId", "teamName", "kills", "deaths", "assists", "plusMinus", "adr", "kast",
            "rating", "ratingVersion", "headshots", "headshotPercent", "firstKills", "firstDeaths", "ctKills",
            "tKills", "ctDeaths", "tDeaths", "ctAdr", "tAdr", "ctKast", "tKast", "ctRating", "tRating",
            "sideDataAvailable", "roundsPlayed")


def enxugar(x: dict) -> dict:
    """So o que o modelo usa (o bruto da Cito e ~5x maior: imagens, links, skins). Pura."""
    def so(d, campos):
        return {k: d[k] for k in campos if k in d}
    out = so(x, _SERIE)
    if isinstance(x.get("event"), dict):
        out["event"] = so(x["event"], _EVENTO)
    out["vetoOrder"] = [so(v, _VETO) for v in x.get("vetoOrder") or []]
    out["maps"] = []
    for m in x.get("maps") or []:
        mm = so(m, _MAPA)
        mm["playerStats"] = [so(p, _JOGADOR) for p in m.get("playerStats") or []]
        out["maps"].append(mm)
    return out


def precisa_detalhe(serie: dict, detalhe: dict | None) -> bool:
    """A serie ainda precisa ser buscada com jogadores? Pura."""
    if serie.get("status") != "completed":
        return False
    if serie.get("isForfeit") and not any(m.get("status") == "completed" and m.get("resultType") != "forfeit"
                                          for m in (serie.get("maps") or [])):
        return False                       # W.O. sem mapa jogado: nao ha jogador para pegar
    if detalhe is None:
        return True
    return bool(mapas_sem_jogadores(detalhe))


def mapas_sem_jogadores(detalhe: dict) -> list:
    """Mapas JOGADOS que vieram sem playerStats (a Cito ainda nao indexou). Pura."""
    falta = []
    for m in detalhe.get("maps") or []:
        jogado = m.get("status") == "completed" and m.get("forfeitStage") != "before_start" \
            and m.get("resultType") != "forfeit"
        if jogado and not m.get("playerStats"):
            falta.append(m.get("id"))
    return falta


def na_janela(serie: dict, agora: datetime, dias: int = JANELA_DIAS) -> bool:
    try:
        t = datetime.fromisoformat(str(serie.get("startsAt")).replace("Z", "+00:00"))
    except ValueError:
        return False
    return agora - t <= timedelta(days=dias - 1)   # 1 dia de folga antes de a Cito fechar


def fila(series: dict, detalhes: dict, agora: datetime) -> list:
    """Ids a buscar, os MAIS VELHOS primeiro (sao os que saem da janela de 30 dias antes). Pura."""
    ids = [s for s, x in series.items() if precisa_detalhe(x, detalhes.get(s)) and na_janela(x, agora)]
    return sorted(ids, key=lambda s: str(series[s].get("startsAt")))


def chamadas_permitidas(restantes: int | None, teto: int) -> int:
    """Quantas chamadas esta rodada pode gastar sem encostar na reserva do mes. Pura."""
    if restantes is None:
        return min(teto, 5)
    return max(0, min(teto, restantes - RESERVA))


def achatar(detalhe: dict, serie: dict | None = None) -> list:
    """1 linha por jogador por mapa. Pura."""
    s = serie or detalhe
    ev = s.get("event") or detalhe.get("event") or {}
    nomes = {detalhe.get("team1Id"): detalhe.get("team1Name"), detalhe.get("team2Id"): detalhe.get("team2Name")}
    out = []
    for m in detalhe.get("maps") or []:
        placar = {detalhe.get("team1Id"): m.get("team1Score"), detalhe.get("team2Id"): m.get("team2Score")}
        for p in m.get("playerStats") or []:
            tid = p.get("teamId")
            adv = next((t for t in nomes if t != tid), None)
            out.append({
                "match_id": detalhe.get("id"), "map_id": m.get("id"), "data": detalhe.get("startsAt"),
                "torneio": detalhe.get("eventName") or ev.get("name"), "tier": ev.get("tier"),
                "bo": detalhe.get("bestOf"), "map_number": m.get("mapNumber"),
                "mapa": m.get("mapNameCanonical") or m.get("mapName"), "pick_time_id": m.get("pickTeamId"),
                "rounds": m.get("roundsPlayed") or m.get("durationRounds"),
                "time_id": tid, "time": p.get("teamName") or nomes.get(tid),
                "adversario_id": adv, "adversario": nomes.get(adv),
                "placar_time": placar.get(tid), "placar_adv": placar.get(adv),
                "venceu_mapa": int(m.get("winnerTeamId") == tid) if m.get("winnerTeamId") else "",
                "player_id": p.get("playerId"), "jogador": p.get("playerName"),
                "kills": p.get("kills"), "deaths": p.get("deaths"), "assists": p.get("assists"),
                "adr": p.get("adr"), "kast": p.get("kast"), "rating": p.get("rating"),
                "headshots": p.get("headshots"), "first_kills": p.get("firstKills"),
                "first_deaths": p.get("firstDeaths"), "forfeit": int(bool(m.get("isForfeit"))),
            })
    return out


_PROP = ("provider", "market", "lineType", "line", "status", "matchId", "matchTitle", "startsAt", "opponentName",
         "updatedAt", "closedAt")


def enxugar_prop(x: dict, lido_em: str) -> dict:
    """Linha de jogador de uma casa (PrizePicks/Underdog/Sleeper) -- so o que a tela usa. Pura."""
    out = {k: x[k] for k in _PROP if k in x}
    out["lido_em"] = lido_em
    for lado in ("over", "under"):
        v = x.get(lado) or {}
        out[lado] = {"decimal": v.get("decimal"), "multiplier": v.get("multiplier")}
    out["player"] = {k: (x.get("player") or {}).get(k) for k in ("id", "ign")}
    out["team"] = {k: (x.get("team") or {}).get(k) for k in ("id", "name")}
    g = x.get("grading") or {}
    out["grading"] = {k: g.get(k) for k in ("mapNumbers", "stat", "l5Avg", "l10Avg")}
    return out


def gravar_props(pasta: Path, props: list, lido_em: str) -> None:
    """Acrescenta a leitura em props/AAAA-MM.jsonl (historico: para medir o modelo contra a linha real)."""
    pasta.mkdir(parents=True, exist_ok=True)
    with (pasta / f"{lido_em[:7]}.jsonl").open("a", encoding="utf-8") as f:
        for p in props:
            f.write(json.dumps(p, ensure_ascii=False, sort_keys=True) + "\n")


def motivo_falta(serie: dict, detalhe: dict | None, agora: datetime) -> str | None:
    """Por que esta serie nao tem (todos os) jogadores na base. None = completa. Pura."""
    if serie.get("status") != "completed":
        return None
    if not precisa_detalhe(serie, detalhe):
        if detalhe is None:
            return "W.O.: nenhum mapa jogado"
        return None
    if not na_janela(serie, agora):
        return "saiu da janela de 30 dias do plano gratis antes de a Cito indexar os jogadores"
    if detalhe is None:
        return "na fila: busca na proxima rodada"
    return f"a Cito ainda nao indexou {len(mapas_sem_jogadores(detalhe))} mapa(s): tenta de novo amanha"


# ----------------------------------------------------------------- disco e rede
def _ler_jsonl(pasta: Path) -> dict:
    out = {}
    for arq in sorted(pasta.glob("*.jsonl")) if pasta.is_dir() else []:
        for linha in arq.read_text(encoding="utf-8").splitlines():
            if linha.strip():
                x = json.loads(linha)
                out[x["id"]] = x
    return out


def _gravar_jsonl(pasta: Path, dados: dict) -> None:
    """Um arquivo por mes da serie; so reescreve o mes que mudou."""
    pasta.mkdir(parents=True, exist_ok=True)
    por_mes: dict = {}
    for k, x in dados.items():
        por_mes.setdefault(str(x.get("startsAt"))[:7], []).append(x)
    for mes, xs in por_mes.items():
        texto = "".join(json.dumps(x, ensure_ascii=False, sort_keys=True) + "\n"
                        for x in sorted(xs, key=lambda x: (str(x.get("startsAt")), x["id"])))
        arq = pasta / f"{mes}.jsonl"
        if arq.exists() and arq.read_text(encoding="utf-8") == texto:
            continue
        tmp = arq.with_suffix(".tmp")
        tmp.write_text(texto, encoding="utf-8")
        tmp.replace(arq)


def _chave() -> str:
    k = os.environ.get("CITO_API_KEY")
    if k:
        return k
    import tomllib
    arq = RAIZ / ".streamlit" / "secrets.toml"
    try:
        return tomllib.loads(arq.read_text(encoding="utf-8"))["CITO_API_KEY"]
    except (OSError, KeyError, ValueError):
        pass
    try:   # app na nuvem (Streamlit Cloud): a chave fica nos Secrets do app
        import streamlit as st
        k = st.secrets.get("CITO_API_KEY")
        if k:
            return str(k)
    except Exception:  # noqa: BLE001 -- sem streamlit (robo) ou sem secrets
        pass
    sys.exit("[cito] sem CITO_API_KEY no .streamlit/secrets.toml")


class Cito:
    def __init__(self, chave: str):
        self._k = chave
        self.restantes: int | None = None
        self.gastas = 0
        self._ultima = 0.0

    def get(self, caminho: str) -> dict:
        espera = PAUSA_S - (time.monotonic() - self._ultima)
        if espera > 0:
            time.sleep(espera)
        req = urllib.request.Request(BASE + caminho, headers={"x-api-key": self._k, "user-agent": "gabinete-cs"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                self._ultima = time.monotonic()
                self.gastas += 1
                rest = r.headers.get("X-RateLimit-Monthly-Remaining")
                self.restantes = int(rest) if rest is not None else self.restantes
                return json.load(r)
        except urllib.error.HTTPError as e:
            self._ultima = time.monotonic()
            try:   # a explicacao da Cito (sem a chave; corta curto)
                corpo = json.loads(e.read().decode("utf-8", "replace") or "{}")
                er = corpo.get("error") or corpo
                er = er if isinstance(er, dict) else {"message": er}
                expl = " ".join(str(er.get(k) or "") for k in ("code", "message")).strip()[:120]
            except Exception:  # noqa: BLE001
                expl = ""
            raise RuntimeError(f"HTTP {e.code} em {caminho.split('?')[0]}" + (f": {expl}" if expl else "")) from None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=60, help="teto de chamadas nesta rodada")
    a = ap.parse_args()
    DADOS.mkdir(exist_ok=True)
    agora = datetime.now(timezone.utc)
    series, detalhes = _ler_jsonl(SERIES), _ler_jsonl(DETALHES)
    api = Cito(_chave())
    erro = None
    try:
        # 1) lista: desde 2 dias antes da serie mais nova que ja temos (pega as que fecharam depois)
        if series:
            ult = max(str(x.get("startsAt")) for x in series.values())
            desde = (datetime.fromisoformat(ult.replace("Z", "+00:00")) - timedelta(days=2)).date()
            desde = max(desde, (agora - timedelta(days=JANELA_DIAS - 1)).date())
        else:
            desde = (agora - timedelta(days=JANELA_DIAS - 1)).date()
        pagina = 1
        while True:
            if api.gastas >= a.max or (api.restantes is not None and api.restantes <= RESERVA):
                break
            r = api.get(f"/cs2/matches/past?from={desde.isoformat()}&limit=200&page={pagina}")
            for x in r.get("data") or []:
                series[x["id"]] = enxugar(x)
            if not (r.get("meta") or {}).get("hasNext"):
                break
            pagina += 1
        _gravar_jsonl(SERIES, series)

        # 2) jogadores, 10 series por chamada, as mais velhas primeiro
        ids = fila(series, detalhes, agora)
        livres = chamadas_permitidas(api.restantes, a.max - api.gastas)
        for i in range(0, min(len(ids), livres * LOTE), LOTE):
            lote = ids[i:i + LOTE]
            r = api.get(f"/cs2/matches?ids={','.join(lote)}&expand=full")
            for x in r.get("data") or []:
                detalhes[x["id"]] = enxugar(x)
            _gravar_jsonl(DETALHES, detalhes)
    except (RuntimeError, OSError, ValueError) as e:
        erro = str(e)

    # 3) linhas de jogador das casas (11/12/2026): 1 chamada traz todas. Falhar aqui NAO derruba a rodada
    # (o teste gratis das linhas acaba em 13/12/2026; depois disso a Cito deve recusar).
    props_info = None
    if erro is None and (api.restantes is None or api.restantes > RESERVA) and api.gastas < a.max:
        try:
            r = api.get("/cs2/props?limit=500")
            lido = agora.isoformat(timespec="seconds")
            ps = [enxugar_prop(x, lido) for x in ((r.get("data") or {}).get("props") or [])]
            gravar_props(DADOS / "props", ps, lido)
            props_info = {"ok": True, "linhas": len(ps), "teste_ate": (r.get("oddsTrial") or {}).get("endsAt")}
        except (RuntimeError, OSError, ValueError) as e:
            props_info = {"ok": False, "erro": str(e)}

    # 3) tabela achatada + status (sempre, mesmo com erro: o que ja veio fica)
    linhas = [ln for k, d in detalhes.items() for ln in achatar(d, series.get(k))]
    tmp = JOGADORES.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUNAS)
        w.writeheader()
        w.writerows(sorted(linhas, key=lambda x: (str(x["data"]), str(x["map_id"]), str(x["player_id"]))))
    tmp.replace(JOGADORES)
    faltas = {}
    for k, s in series.items():
        m = motivo_falta(s, detalhes.get(k), agora)
        if m:
            faltas[k] = {"data": s.get("startsAt"), "jogo": f"{s.get('team1Name')} x {s.get('team2Name')}",
                         "torneio": s.get("eventName"), "motivo": m}
    st = {"quando": agora.isoformat(timespec="seconds"), "ok": erro is None, "erro": erro,
          "chamadas_nesta_rodada": api.gastas, "chamadas_restantes_no_mes": api.restantes,
          "series_na_lista": len(series), "series_com_jogadores": len(detalhes) - sum(
              1 for d in detalhes.values() if mapas_sem_jogadores(d)),
          "linhas_jogador_mapa": len(linhas), "linhas_das_casas": props_info, "faltando": faltas}
    STATUS.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[cito] {api.gastas} chamadas (restam {api.restantes} no mes); {len(series)} series na lista, "
          f"{st['series_com_jogadores']} com jogadores, {len(linhas)} linhas jogador x mapa, "
          f"{len(faltas)} faltando{' -- ERRO: ' + erro if erro else ''}")
    return 0 if erro is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
