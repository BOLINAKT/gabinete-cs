# -*- coding: utf-8 -*-
"""21/12/2026: escolher os times na Pesquisar, ir em Jogos e voltar apagava os dois times."""
import os
import tempfile
import textwrap
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent
# o AppTest 1.52 nao reenvia segmented_control/pills; no TESTE eles viram radio/multiselect equivalentes
EMBRULHO = textwrap.dedent('''
    import os, sys
    R = {raiz!r}
    sys.path.insert(0, R); os.chdir(R)
    import streamlit as st
    def _seg(label, options, default=None, format_func=str, key=None, **k):
        ops = list(options)
        return st.radio(label, ops, index=ops.index(default) if default in ops else 0, format_func=format_func,
                        key=key, horizontal=True)
    def _pills(label, options, selection_mode="single", default=None, format_func=str, key=None, **k):
        return st.multiselect(label, list(options), default=list(default or []), format_func=format_func, key=key)
    st.segmented_control = _seg
    st.pills = _pills
    src = open(os.path.join(R, "app_cs.py"), encoding="utf-8").read()
    exec(compile(src, os.path.join(R, "app_cs.py"), "exec"), {{"__name__": "__main__", "__file__": os.path.join(R, "app_cs.py")}})
''')


class TestPesquisaVolta(unittest.TestCase):
    def test_ir_em_jogos_e_voltar_mantem_os_times(self):
        from streamlit.testing.v1 import AppTest
        os.environ["GABINETE_VIEWER"] = "1"
        with tempfile.TemporaryDirectory() as d:
            arq = Path(d) / "app.py"
            arq.write_text(EMBRULHO.format(raiz=str(RAIZ)), encoding="utf-8")
            at = AppTest.from_file(str(arq), default_timeout=600)
            at.run()
            at.radio(key="cs_tela").set_value("Pesquisar").run()
            a = at.selectbox(key="pq_a")
            va = list(a.options)[0]
            vb = list(a.options)[1]
            a.set_value(va).run()
            at.selectbox(key="pq_b").set_value(vb).run()
            at.radio(key="cs_tela").set_value("Jogos").run()
            at.radio(key="cs_tela").set_value("Pesquisar").run()
            self.assertFalse(at.exception)
            self.assertEqual((at.selectbox(key="pq_a").value, at.selectbox(key="pq_b").value), (va, vb))
            at.selectbox(key="pq_b").set_value(None).run()          # limpar um lado continua limpo
            at.radio(key="cs_tela").set_value("Jogos").run()
            at.radio(key="cs_tela").set_value("Pesquisar").run()
            self.assertEqual((at.selectbox(key="pq_a").value, at.selectbox(key="pq_b").value), (va, None))


if __name__ == "__main__":
    unittest.main()
