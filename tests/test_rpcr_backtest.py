import unittest
from backend.rpcr_backtest import replay
from backend.estrategia_rpcr import PoliticaRPCR

class ReplayTests(unittest.TestCase):
    def test_sinal_anterior_sem_lookahead(self):
        rows=[
            dict(date_utc="2025-01-01",open="100",close="100",regime="Bull"),
            dict(date_utc="2025-01-02",open="100",close="100",regime="Bear"),
            dict(date_utc="2025-01-03",open="100",close="100",regime="Lateral"),
        ]
        x=replay(rows,PoliticaRPCR())
        self.assertEqual([r["regime"] for r in x["curva"]],["Bull","Bear"])
        self.assertEqual(x["curva"][0]["lado"],"Aguardar")
        self.assertEqual(x["curva"][1]["lado"],"Vender")
        self.assertEqual(x["vendas_prejuizo"],1)
        rows[2]["date_utc"]="2025-01-04"
        with self.assertRaises(ValueError): replay(rows,PoliticaRPCR())
