# -*- coding: utf-8 -*-
"""Celular (22/12/2026): blocos HTML com altura automatica e tabela de mapas compacta."""
import unittest

import auto_altura
import tela_cs as tl


def _jogo():
    f = {"parte": .4, "saldo10": 1.0, "w5": (3, 5), "w10": (5, 10), "w20": (9, 20), "ano": (20, 40)}
    return {"casa": "Time A", "fora": "Time B", "mapas": ({"Dust II": f, "Nuke": f}, {"Dust II": f}), "veto": {}}


class TestAutoAltura(unittest.TestCase):
    def test_pagina_leva_o_script(self):
        h = tl.pagina("<div>oi</div>")
        self.assertIn(auto_altura.SCRIPT, h)
        self.assertLess(h.index("<div>oi</div>"), h.index("<script>"))   # script depois do conteudo
        self.assertTrue(h.endswith("</body></html>"))

    def test_script_ajusta_iframe_e_caixa(self):
        s = auto_altura.SCRIPT
        for trecho in ("frameElement", "stElementContainer", "ResizeObserver", "p.style.flex"):
            self.assertIn(trecho, s)

    def test_kills_tambem(self):
        import inspect
        import tela_kills
        src = inspect.getsource(tela_kills.render)
        self.assertEqual(src.count("+ _AUTO"), 2)


class TestMapasCompacta(unittest.TestCase):
    def test_duas_tabelas_mesmos_mapas(self):
        h = tl.html_mapas(_jogo())
        self.assertIn('class="mapas m-cheia"', h)
        self.assertIn('class="mapas m-cel"', h)
        cheia, cel = h.split('class="mapas m-cel"')
        self.assertEqual(cheia.count('class="mapa"'), 2)
        self.assertEqual(cel.count('class="mapa"'), 2)
        # compacta: joga, ano, 5 de cada lado; sem 10/20
        self.assertNotIn("<th>20</th>", cel)
        self.assertNotIn("<th>10</th>", cel)
        self.assertIn("<th>ano</th>", cel)
        self.assertIn('colspan="3"', cel)            # time B sem o mapa Nuke: celula vazia ocupa 3 colunas
        self.assertIn('colspan="5"', cheia)

    def test_sem_dados(self):
        self.assertIn("Sem dados de mapa", tl.html_mapas({"casa": "a", "fora": "b", "mapas": ({}, {})}))


if __name__ == "__main__":
    unittest.main()
