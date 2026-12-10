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


if __name__ == "__main__":
    unittest.main()
