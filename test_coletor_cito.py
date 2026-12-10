# -*- coding: utf-8 -*-
"""Coletor da Cito (10/12/2026): fila, orcamento, achatamento e motivo de cada serie que falta."""
import unittest
from datetime import datetime, timezone

import coletor_cito as cc

AGORA = datetime(2026, 12, 10, 22, 0, tzinfo=timezone.utc)


def _mapa(i, jogado=True, stats=True, forfeit=None):
    m = {"id": f"m-{i}", "mapNumber": i, "mapName": "Ancient", "status": "completed" if jogado else "map_not_played",
         "team1Score": 13, "team2Score": 10, "winnerTeamId": "t1", "pickTeamId": "t2", "roundsPlayed": 23,
         "resultType": "forfeit" if forfeit == "before_start" else "played", "forfeitStage": forfeit,
         "isForfeit": bool(forfeit), "playerStats": []}
    if jogado and stats and forfeit != "before_start":
        m["playerStats"] = [{"playerId": f"p{j}", "playerName": f"P{j}", "teamId": "t1" if j < 5 else "t2",
                             "kills": 20 + j, "deaths": 15, "assists": 3, "adr": 80.0, "kast": 0.7,
                             "rating": 1.1, "headshots": 9, "firstKills": 2, "firstDeaths": 1} for j in range(10)]
    return m


def _serie(sid="s1", quando="2026-12-09T18:00:00.000Z", mapas=None, forfeit=False):
    return {"id": sid, "status": "completed", "startsAt": quando, "bestOf": 3, "isForfeit": forfeit,
            "team1Id": "t1", "team2Id": "t2", "team1Name": "Betclic", "team2Name": "ex-ASTRAL",
            "eventName": "CCT", "event": {"tier": "B"}, "maps": mapas if mapas is not None else [_mapa(1), _mapa(2)]}


class TestColetorCito(unittest.TestCase):
    def test_serie_nova_entra_na_fila_e_completa_sai(self):
        s = _serie()
        self.assertTrue(cc.precisa_detalhe(s, None))
        self.assertFalse(cc.precisa_detalhe(s, s))

    def test_mapa_jogado_sem_jogadores_volta_para_a_fila(self):
        d = _serie(mapas=[_mapa(1), _mapa(2, stats=False), _mapa(3, jogado=False)])
        self.assertEqual(cc.mapas_sem_jogadores(d), ["m-2"])      # mapa nao jogado nao conta
        self.assertTrue(cc.precisa_detalhe(d, d))
        self.assertIn("ainda nao indexou 1 mapa", cc.motivo_falta(d, d, AGORA))

    def test_wo_sem_mapa_jogado_nao_gasta_chamada_e_tem_motivo(self):
        s = _serie(mapas=[_mapa(1, forfeit="before_start")], forfeit=True)
        self.assertFalse(cc.precisa_detalhe(s, None))
        self.assertEqual(cc.motivo_falta(s, None, AGORA), "W.O.: nenhum mapa jogado")

    def test_fila_mais_velhas_primeiro_e_fora_da_janela_com_motivo(self):
        series = {"a": _serie("a", "2026-12-09T10:00:00Z"), "b": _serie("b", "2026-11-20T10:00:00Z"),
                  "c": _serie("c", "2026-11-05T10:00:00Z")}
        self.assertEqual(cc.fila(series, {}, AGORA), ["b", "a"])
        self.assertIn("janela de 30 dias", cc.motivo_falta(series["c"], None, AGORA))

    def test_orcamento_respeita_a_reserva(self):
        self.assertEqual(cc.chamadas_permitidas(497, 60), 60)
        self.assertEqual(cc.chamadas_permitidas(cc.RESERVA + 3, 60), 3)
        self.assertEqual(cc.chamadas_permitidas(10, 60), 0)
        self.assertEqual(cc.chamadas_permitidas(None, 60), 5)

    def test_achatar_uma_linha_por_jogador_por_mapa_com_adversario(self):
        ln = cc.achatar(_serie(mapas=[_mapa(1), _mapa(2, jogado=False)]))
        self.assertEqual(len(ln), 10)
        p0 = ln[0]
        self.assertEqual((p0["time"], p0["adversario"], p0["placar_time"], p0["placar_adv"], p0["venceu_mapa"]),
                         ("Betclic", "ex-ASTRAL", 13, 10, 1))
        p9 = ln[9]
        self.assertEqual((p9["time_id"], p9["adversario"], p9["placar_time"], p9["venceu_mapa"]), ("t2", "Betclic", 10, 0))
        self.assertEqual((p0["kills"], p0["tier"], p0["pick_time_id"]), (20, "B", "t2"))
        self.assertEqual(set(p0), set(cc.COLUNAS))


class TestEnxugar(unittest.TestCase):
    def test_guarda_o_que_o_modelo_usa_e_tira_imagens(self):
        bruto = _serie()
        bruto["eventLogoUrl"] = "x"
        bruto["event"] = {"tier": "S", "name": "Major", "logoUrl": "y"}
        bruto["maps"][0]["playerStats"][0]["player"] = {"imageUrl": "z"}
        e = cc.enxugar(bruto)
        self.assertNotIn("eventLogoUrl", e)
        self.assertEqual(e["event"], {"tier": "S", "name": "Major"})
        self.assertNotIn("player", e["maps"][0]["playerStats"][0])
        self.assertEqual(cc.achatar(e), cc.achatar(bruto))     # o achatado nao muda


if __name__ == "__main__":
    unittest.main()
