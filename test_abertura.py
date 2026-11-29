# -*- coding: utf-8 -*-
"""Bot de abertura da Polymarket em modo registro (29/11/2026)."""
import unittest

import abertura_cs as ab


class TestAbertura(unittest.TestCase):
    def test_alerta_com_valor(self):
        r = ab.avaliar(0.60, 0.45, 0.02)          # compra A a 0,46 -> valor 30%
        self.assertEqual(r["alerta"], "a")
        self.assertAlmostEqual(r["compra_a"], 0.46)

    def test_sem_valor_sem_alerta(self):
        self.assertIsNone(ab.avaliar(0.50, 0.50, 0.02)["alerta"])

    def test_livro_vazio_nao_avalia(self):
        r = ab.avaliar(0.60, 0.40, 0.57)
        self.assertTrue(r.get("livro_vazio"))
        self.assertIsNone(r["alerta"])

    def test_primeira_vez(self):
        h = [{"evento": "e", "coletado_em": "2026-11-02"}, {"evento": "e", "coletado_em": "2026-11-01"}]
        self.assertEqual(ab.primeira_vez(h)["e"], "2026-11-01")


if __name__ == "__main__":
    unittest.main()
