# -*- coding: utf-8 -*-
"""Modelo de kills (10/12/2026): probabilidades coerentes, encolhimento e duelo simetrico."""
import unittest

import numpy as np
import pandas as pd

import kills_jogador as kj
import tela_kills as tk


def _base():
    rng = np.random.default_rng(1)
    linhas = []
    for i in range(60):
        r = int(rng.choice([19, 21, 24, 30]))
        for p, kpr in (("forte", 0.85), ("fraco", 0.55), ("novo", 0.9)):
            if p == "novo" and i > 0:
                continue
            linhas.append({"data": pd.Timestamp("2026-11-15", tz="UTC") + pd.Timedelta(hours=i), "map_id": f"m{i}",
                           "player_id": p, "adversario_id": "x", "rounds": r, "kills": int(rng.poisson(kpr * r))})
    return pd.DataFrame(linhas)


class TestKills(unittest.TestCase):
    def setUp(self):
        self.m = kj.ajustar(_base(), **tk.PARAMS)

    def test_pmf_soma_1_e_over_cai_com_a_linha(self):
        for n in (1, 2):
            self.assertAlmostEqual(kj.pmf_mapas(self.m, "forte", n).sum(), 1.0, places=4)
        ps = [kj.p_over_mapas(self.m, "forte", L) for L in (10.5, 15.5, 20.5)]
        self.assertTrue(ps[0] > ps[1] > ps[2])

    def test_encolhimento_um_mapa_so_fica_perto_da_media(self):
        self.assertLess(abs(self.m.kpr["novo"] - self.m.kpr_media), abs(0.9 - self.m.kpr_media))
        self.assertGreater(self.m.kpr["forte"], self.m.kpr["fraco"])

    def test_duelo_soma_1_e_simetrico(self):
        a, e, b = kj.p_duelo(self.m, "forte", "fraco", 2)
        self.assertAlmostEqual(a + e + b, 1.0, places=4)
        self.assertGreater(a, b)
        b2, e2, a2 = kj.p_duelo(self.m, "fraco", "forte", 2)
        self.assertAlmostEqual(a, a2, places=6)

    def test_linha_justa_fica_perto_de_50_50(self):
        L = tk.linha_justa(self.m, "forte", 1)
        self.assertEqual(L % 1, 0.5)
        self.assertLess(abs(kj.p_over_mapas(self.m, "forte", L) - 0.5), 0.1)

    def test_odd_marca_justa_abaixo_de_172(self):
        self.assertEqual(tk.odd(0.6), "1.67 ★")
        self.assertEqual(tk.odd(0.5), "2.00")

    def test_acha_time_com_nome_diferente(self):
        df = pd.DataFrame({"time_id": ["a", "b"], "time": ["Spirit", "Natus Vincere"],
                           "data": pd.to_datetime(["2026-12-01", "2026-12-02"], utc=True)})
        self.assertEqual(tk.achar_time(df, "Team Spirit"), "a")
        self.assertEqual(tk.achar_time(df, "natus vincere"), "b")
        self.assertIsNone(tk.achar_time(df, "Vitality"))


def _prop(prov, pid, tid, linha, over=None, under=None, mercado="kills_maps_1_2", match="mA",
          ini="2026-12-11T12:00:00Z", lido="2026-12-11T10:00:00+00:00"):
    return {"provider": prov, "market": mercado, "line": linha, "matchId": match, "startsAt": ini, "lido_em": lido,
            "over": over or {}, "under": under or {}, "player": {"id": pid, "ign": pid}, "team": {"id": tid, "name": tid}}


class TestLinhasDasCasas(unittest.TestCase):
    def setUp(self):
        self.m = kj.ajustar(_base(), **tk.PARAMS)

    def test_lados_somam_1_e_linha_inteira_devolve(self):
        po, pd_, pu = tk.p_lados(self.m, "forte", 30.5, 2)
        self.assertEqual(pd_, 0.0)
        self.assertAlmostEqual(po + pu, 1.0, places=6)
        po, pd_, pu = tk.p_lados(self.m, "forte", 30, 2)
        self.assertGreater(pd_, 0)
        self.assertAlmostEqual(po + pd_ + pu, 1.0, places=6)

    def test_vantagem_e_pagamento(self):
        self.assertAlmostEqual(tk.vantagem(0.6, 0, 2.0), 0.2)
        self.assertAlmostEqual(tk.vantagem(0.5, 0.1, 1.9), 0.5 * 1.9 + 0.1 - 1)
        self.assertIsNone(tk.vantagem(0.6, 0, None))
        self.assertEqual(tk.pagamento({"over": {"decimal": 1.9}}, "over"), (1.9, False))
        self.assertEqual(tk.pagamento({"over": {"multiplier": 1.6}}, "over"), (1.6, False))
        self.assertEqual(tk.pagamento({"provider": "prizepicks"}, "over"), (tk.PAG_PRIZEPICKS, True))

    def test_props_do_jogo_so_do_confronto_sem_repetir(self):
        ps = [_prop("sleeper", "forte", "T1", 30.5), _prop("sleeper", "fraco", "T2", 20.5),
              _prop("sleeper", "forte", "T1", 31.5, lido="2026-12-11T11:00:00+00:00"),   # mais nova: fica
              _prop("sleeper", "outro", "T1", 25.5, match="mB"),        # T1 noutra partida sem T2: fora
              _prop("sleeper", "x", "T3", 25.5),                        # time de fora
              _prop("sleeper", "forte", "T1", 12.5, mercado="headshots_maps_1_2"),   # headshot: fora
              _prop("underdog", "fraco", "T2", 20.5, ini="2026-12-13T12:00:00Z")]    # outro dia: fora
        r = tk.props_do_jogo(ps, {"T1", "T2"}, "2026-12-11T12:00:00Z")
        self.assertEqual(sorted((p["player"]["id"], p["line"]) for p in r), [("forte", 31.5), ("fraco", 20.5)])

    def test_analisar_aponta_lado_com_vantagem(self):
        L = tk.linha_justa(self.m, "forte", 2)
        ps = [_prop("sleeper", "forte", "T1", L - 6, over={"multiplier": 1.8}, under={"multiplier": 1.8}),
              _prop("sleeper", "ninguem", "T1", 20.5)]
        t = tk.analisar(self.m, ps, {"forte", "fraco"})
        self.assertTrue(t.iloc[0]["Melhor lado"].startswith("Over"))
        self.assertGreater(t.iloc[0]["Vantagem"], 0)
        self.assertEqual(t.iloc[1]["Melhor lado"], "jogador fora da base")

    def test_cartao_linha_da_casa_com_odd_e_lado_que_entra(self):
        df = _base().assign(time_id="T1", time="T1", jogador=lambda d: d["player_id"])
        m = kj.ajustar(df, **tk.PARAMS)
        L = tk.linha_justa(m, "forte", 2)
        ps = [_prop("prizepicks", "forte", "T1", L + 1),                                  # so linha, sem odd
              _prop("sleeper", "forte", "T1", L - 4, over={"multiplier": 1.5}, under={"multiplier": 2.4})]
        c = next(x for x in tk.cartoes(m, df, "T1", ps, 2) if x["jogador"] == "forte")
        self.assertEqual(c["linha"], L - 4)                  # a linha que tem odd ganha da que so tem linha
        self.assertEqual(c["entra"], "Over")                 # linha baixa: over e o lado mais provavel
        self.assertEqual(c["lados"]["Over"]["casa"][:2], ("Sleeper", 1.5))
        self.assertLess(c["lados"]["Over"]["justa"], c["lados"]["Under"]["justa"])
        self.assertIn("PrizePicks", " ".join(c["outras"]))
        html = tk.html_cartoes([("T1", tk.cartoes(m, df, "T1", ps, 2))], 2)
        self.assertIn("Sleeper", html)

    def test_cartao_com_linha_da_stake_digitada(self):
        df = _base().assign(time_id="T1", time="T1", jogador=lambda d: d["player_id"])
        m = kj.ajustar(df, **tk.PARAMS)
        ps = [_prop("sleeper", "forte", "T1", 20.5, mercado="kills_map_1", over={"multiplier": 1.8})]
        c = next(x for x in tk.cartoes(m, df, "T1", ps, 1, {"forte": (14.5, 1.85, 0.0)}) if x["jogador"] == "forte")
        self.assertEqual((c["linha"], c["origem"]), (14.5, "Stake"))
        self.assertEqual(c["lados"]["Over"]["casa"][:2], ("Stake", 1.85))
        self.assertIsNone(c["lados"]["Under"]["casa"])
        self.assertIn("Stake", tk.html_cartoes([("T1", [c])], 1))
        self.assertIn("mata mais", tk.html_duelo("a", "b", 0.4, 0.1, 0.5))

    def test_outro_time_pelas_linhas(self):
        ps = [_prop("sleeper", "a", "T1", 20.5), _prop("sleeper", "b", "T2", 20.5),
              _prop("sleeper", "c", "T3", 20.5, match="mB")]
        self.assertEqual(tk.outro_time(ps, "T1", "2026-12-11T12:00:00Z"), "T2")
        self.assertIsNone(tk.outro_time(ps, "T9"))
        self.assertEqual(tk._norm("G2 Esports"), tk._norm("G2"))

    def test_ler_props_usa_cache_e_respeita_pausa_de_erro(self):
        import tempfile
        from datetime import datetime, timezone
        from pathlib import Path
        from unittest import mock
        d = Path(tempfile.mkdtemp())
        chamadas = []

        def falha():
            chamadas.append(1)
            raise RuntimeError("HTTP 403 em /cs2/props")
        agora = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        with mock.patch.object(tk, "PROPS_CACHE", d / "c.json"), mock.patch.object(tk.cc, "DADOS", d):
            r = tk.ler_props(agora, buscar=falha)
            self.assertIn("403", r["erro"])
            tk.ler_props(agora, buscar=falha)            # dentro da pausa: nao chama de novo
            self.assertEqual(len(chamadas), 1)
            ok = tk.ler_props(agora, forcar=True, buscar=lambda: {"data": {"props": [
                _prop("sleeper", "forte", "T1", 30.5)]}})
            self.assertEqual(ok["fonte"], "lida agora")
            self.assertEqual(len(ok["props"]), 1)
            self.assertEqual(tk.ler_props(agora, pode_buscar=False)["props"][0]["line"], 30.5)


class TestNuvem(unittest.TestCase):
    def test_baixa_detalhes_e_so_o_ultimo_props_uma_vez_por_hora(self):
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        pedidos = []

        def get(caminho, raw=False):
            pedidos.append(caminho)
            if not raw:
                return [{"name": "2026-11.jsonl"}, {"name": "2026-12.jsonl"}, {"name": "LEIA.md"}]
            return b'{"id": "x"}\n'
        self.assertEqual(tk.baixar_dados_nuvem("t", d, agora=1000.0, get=get), 3)   # 2 detalhes + 1 props
        self.assertTrue((d / "detalhes" / "2026-11.jsonl").exists())
        self.assertEqual(sorted(p.name for p in (d / "props").iterdir()), ["2026-12.jsonl"])
        self.assertEqual(tk.baixar_dados_nuvem("t", d, agora=1000.0 + 600, get=get), 0)   # fresco: nada
        self.assertEqual(tk.baixar_dados_nuvem("t", d, agora=1000.0 + 4000, get=get), 3)


class TestTierPorLiga(unittest.TestCase):
    def test_nome_igual_e_recente(self):
        import precos_core as pc
        pc._TORNEIOS = {"CCT/2026/Europe/Series 16": {"tier": "B", "inicio": "2026-12-01", "fim": "2026-12-20"},
                        "Velho Cup": {"tier": "A", "inicio": "2020-01-01", "fim": "2020-01-05"}}
        try:
            self.assertEqual(pc.tier_por_liga("CS2 - CCT 2026 Europe Series 16", "2026-12-11"), "B")
            self.assertIsNone(pc.tier_por_liga("Velho Cup", "2026-12-11"))
            self.assertIsNone(pc.tier_por_liga("", "2026-12-11"))
        finally:
            pc._TORNEIOS = None


if __name__ == "__main__":
    unittest.main()
