# -*- coding: utf-8 -*-
"""Rede que pisca nao derruba a coleta; resposta do site (429, 5xx) nunca e repetida."""
import unittest
import urllib.error
from unittest import mock

import liquipedia as lq


class _Resp:
    headers = {"Content-Encoding": "gzip"}
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read(self): return b"ok"


class TestRede(unittest.TestCase):
    def _abrir(self, efeitos, esperas=(1, 2)):
        with mock.patch.object(lq, "ESPERAS_REDE_S", esperas), mock.patch.object(lq.time, "sleep") as dormiu, \
                mock.patch.object(lq.urllib.request, "urlopen", side_effect=efeitos) as abriu:
            try:
                return lq._abrir(object()), abriu.call_count, dormiu.call_count
            except Exception as e:  # noqa: BLE001
                return e, abriu.call_count, dormiu.call_count

    def test_tenta_de_novo_e_segue(self):
        rede = urllib.error.URLError(OSError(101, "Network is unreachable"))
        self.assertEqual(self._abrir([rede, TimeoutError(), _Resp()]), ((b"ok", "gzip"), 3, 2))

    def test_desiste_no_fim(self):
        rede = urllib.error.URLError("x")
        r, n, _ = self._abrir([rede] * 3)
        self.assertIs(r, rede); self.assertEqual(n, 3)

    def test_429_nao_repete(self):
        e429 = urllib.error.HTTPError("u", 429, "x", {}, None)
        r, n, d = self._abrir([e429])
        self.assertIs(r, e429); self.assertEqual((n, d), (1, 0))

    def test_app_nao_espera(self):
        self.assertEqual(lq.ESPERAS_REDE_S, ())


if __name__ == "__main__":
    unittest.main()
