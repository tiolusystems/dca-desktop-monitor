import json
import tempfile
import unittest
from dataclasses import asdict, replace
from decimal import Decimal as D
from pathlib import Path
from unittest.mock import patch
from io import BytesIO

from backend.backend import AnalysisEngine, DataManager
from backend.estrategia_btc import Politica, avaliar, faixa
from backend.estrategia_monitor import Mercado4h, PERIODO, carteira


class EstrategiaTests(unittest.TestCase):
    def sinal(self, politica, preco, **campos):
        base = dict(btc=1, caixa=300, medio=1000, referencia=1000, preco=preco,
                    fechamento=preco, banda=2)
        return avaliar(politica, **(base | campos))

    def test_reserva_inclui_taxa_e_cap_por_compra(self):
        p = replace(Politica(), reserva=D(250), compra_pct=D(75))
        lado, qtd, *_ = self.sinal(p, 500)
        self.assertEqual(lado, "Comprar")
        gasto = qtd*500*D("1.001")
        self.assertLessEqual(gasto, D("37.5"))
        self.assertLess(D("37.499"), gasto)
        self.assertEqual(self.sinal(p, 500, caixa=250)[0], "Aguardar")

    def test_venda_protege_saldo_e_confirma_fechamento(self):
        p = replace(Politica(), btc_protegido=D(".9"), venda_pct=D(25))
        self.assertEqual(self.sinal(p, 2000)[:2], ("Vender", D(".025")))
        self.assertEqual(self.sinal(p, 2000, fechamento=1000)[0], "Aguardar")
        self.assertEqual(self.sinal(p, 2000, btc=".9")[0], "Aguardar")

    def test_api_usa_cache_apenas_no_mesmo_periodo_e_rejeita_lacunas(self):
        m = Mercado4h()
        rows = [[i*PERIODO, 0, 0, 0, "100"] for i in range(17, 30)]
        with patch("backend.estrategia_monitor.time.time", return_value=30*PERIODO/1000), patch(
            "backend.estrategia_monitor.urlopen", return_value=BytesIO(json.dumps(rows).encode())
        ) as api:
            self.assertEqual(m.fechamentos(2), m.fechamentos(2))
            api.assert_called_once()
        with patch("backend.estrategia_monitor.time.time", return_value=31*PERIODO/1000), patch(
            "backend.estrategia_monitor.urlopen", return_value=BytesIO(json.dumps(rows).encode())
        ), self.assertRaises(ValueError):
            m.fechamentos(2)

    def test_configuracao_faixa_fixa_e_volatil(self):
        p = Politica.ler(asdict(Politica()) | {"dias": "2", "faixa_min": "1,25"})
        self.assertEqual(faixa(p, [100]*13), D("1.25"))
        self.assertGreater(faixa(p, [100, 113]*7), 10)
        for nome, invalido in [("reserva", "NaN"), ("dias", "2.5"), ("peso_alta", 99)]:
            with self.subTest(nome=nome), self.assertRaises(ValueError):
                Politica.ler(asdict(p) | {nome: invalido})

    def test_diario_venda_de_eth_e_caixa_externo(self):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = Path(tmp)
            dm = DataManager(data_dir=pasta/"db", legacy_csv=pasta/"nenhum.csv")
            def registrar(dia, moeda, tipo, valor, preco, qtd, taxa):
                row = [f"2025-01-{dia:02} 10:00:00", moeda, tipo, valor, preco, qtd, "5", taxa]
                self.assertTrue(dm.salvar_operacao(row), dm.ultimo_erro)
            registrar(1, "USDT", "compra", "2000", "5", "2000", "")
            registrar(2, "BTC", "compra", "1000", "1000", "1", "0")
            registrar(3, "ETH", "compra", "400", "400", "1", "0")
            pre = carteira(dm, AnalysisEngine)
            registrar(4, "ETH", "venda", "450", "450", "1", "2")
            pos = carteira(dm, AnalysisEngine)
            self.assertEqual(pos[1]-pre[1], 448)
            self.assertEqual(pos[2:], pre[2:])
            self.assertEqual(carteira(dm, AnalysisEngine), pos)
            dm.registrar_posicao_externa(moeda="BTC", quantidade="1", custodia="A",
                custo_total_usdt="200", data_posicao="2025-01-05", confirmacao_independente=True)
            dm.registrar_movimento_custodia(tipo="venda", moeda="BTC", origem="A", destino="A",
                quantidade=".5", data_utc="2025-02-01", taxa_ativo="0", receita_usdt="300",
                taxa_usdt="1", observacao="Venda externa documentada")
            externo = carteira(dm, AnalysisEngine, True)
            self.assertEqual(externo[1]-pos[1], 299)
            self.assertEqual(externo[0], pos[0])
            self.assertEqual(carteira(dm, AnalysisEngine), pos)
