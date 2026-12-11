# -*- coding: utf-8 -*-
"""Veto pela Cito (11/12/2026): FURIA x Spirit, quartas do PGL Major, que a Liquipedia nao dava."""
import unittest

import veto_cs as vc

PARTIDA = {"id": "cs2-match-2400792", "team1Id": "cs2-team-8297", "team2Id": "cs2-team-7020",
           "team1Name": "FURIA", "team2Name": "Spirit", "startsAt": "2026-12-11T12:10:00.000Z", "vetoStatus": "complete",
           "maps": [{"mapNumber": 2, "mapName": "Dust2", "status": "upcoming"},
                    {"mapNumber": 1, "mapName": "Ancient", "status": "completed", "winnerTeamId": "cs2-team-7020"},
                    {"mapNumber": 3, "mapName": "Mirage", "status": "upcoming"}]}


class TestVetoCito(unittest.TestCase):
    def test_acha_a_partida_nos_dois_sentidos_e_no_horario(self):
        self.assertEqual(vc.achar_partida_cito([PARTIDA], "FURIA", "Team Spirit", "2026-12-11T12:00:00Z"),
                         ("cs2-match-2400792", True))
        self.assertEqual(vc.achar_partida_cito([PARTIDA], "Team Spirit", "FURIA Esports", "2026-12-11 12:00"),
                         ("cs2-match-2400792", False))
        self.assertEqual(vc.achar_partida_cito([PARTIDA], "FURIA", "Spirit", "2026-12-12T12:00:00Z"), (None, None))
        self.assertEqual(vc.achar_partida_cito([PARTIDA], "FURIA", "Vitality"), (None, None))

    def test_mapas_em_ordem_com_nome_da_liquipedia_e_vencedor(self):
        ms = vc.mapas_da_cito(PARTIDA, casa_e_time1=True)
        self.assertEqual([m["mapa"] for m in ms], ["Ancient", "Dust II", "Mirage"])
        self.assertEqual(ms[0]["vencedor_a"], 0)            # Spirit ganhou; casa = FURIA
        self.assertEqual(vc.mapas_da_cito(PARTIDA, casa_e_time1=False)[0]["vencedor_a"], 1)
        self.assertFalse(ms[1]["terminado"])

    def test_veto_cito_guarda_o_id_e_gasta_pouco(self):
        chamadas = []

        class Api:
            def get(self, caminho):
                chamadas.append(caminho)
                return {"data": [PARTIDA]}
        vc._IDS_CITO.clear()
        v = vc.veto_cito("FURIA", "Spirit", "2026-12-11T12:00:00Z", api=Api())
        self.assertEqual(len(v["mapas"]), 3)
        vc.veto_cito("FURIA", "Spirit", "2026-12-11T12:00:00Z", api=Api())
        self.assertEqual(len(chamadas), 3)                  # live + detalhe, depois so o detalhe


if __name__ == "__main__":
    unittest.main()
