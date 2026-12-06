import unittest
import tempfile
from dataclasses import replace
from decimal import Decimal as D
from backend.estrategia_rpcr import PoliticaRPCR, avaliar_rpcr
from backend.rpcr_estado import EstadoRPCR

class RPCRTests(unittest.TestCase):
    def sinal(self, p=None, regime="Bear", **kwargs):
        dados=dict(btc="0.23457",caixa=2860,preco=43000,medio=81000)
        return avaliar_rpcr(p or PoliticaRPCR(),regime,**(dados|kwargs))

    def test_defensiva_e_bloqueio(self):
        d=self.sinal()
        self.assertTrue(d.defensiva)
        self.assertEqual(d.lado,"Vender")
        self.assertLess(d.resultado,0)
        self.assertAlmostEqual(float(d.exposicao_apos),30,places=5)
        self.assertEqual(self.sinal(regime="Lateral").lado,"Bloqueado")
        self.assertEqual(self.sinal(replace(PoliticaRPCR(),politica="Conservadora")).lado,"Bloqueado")
        self.assertEqual(self.sinal(replace(PoliticaRPCR(),politica="Livre"),"Lateral").lado,"Vender")

    def test_aviso_residual_arredondamento(self):
        d=self.sinal(btc=".1",caixa=3991,preco=50000,medio=60090)
        self.assertEqual(d.lado,"Vender")
        self.assertNotIn("ainda fora",d.motivo)
        limitado=self.sinal(replace(PoliticaRPCR(),maximo_pct=D(5)),
                            btc=".1",caixa=3991,preco=50000,medio=60090)
        self.assertIn("ainda fora",limitado.motivo)

    def test_intervalos_indicativos(self):
        from backend.estrategia_rpcr import limites_indicativos
        p=PoliticaRPCR()
        for regime in ("Bear","Lateral","Bull"):
            compra,venda=limites_indicativos(p,regime,btc=".1",caixa=3991,medio=60090)
            for preco in (1000,10000,25000,50000,70000,150000,300000):
                d=self.sinal(p,regime,btc=".1",caixa=3991,preco=preco,medio=60090)
                for lado,intervalo in (("Comprar",compra),("Vender",venda)):
                    dentro=intervalo is not None and intervalo[0]<preco and (intervalo[1] is None or preco<intervalo[1])
                    self.assertEqual(d.lado==lado,dentro,(regime,preco,lado,intervalo,d))
        self.assertIsNone(limites_indicativos(replace(p,reserva=D(4000)),"Bull",btc=".1",caixa=3991,medio=60090)[0])

    def test_compra_sem_btc(self):
        d=self.sinal(regime="Bull",btc=0,medio=None)
        self.assertEqual(d.lado,"Comprar")
        self.assertGreaterEqual(d.caixa_apos,0)
        self.assertAlmostEqual(float(d.exposicao_apos),75,places=4)

    def test_reservas_taxa_teto(self):
        p=replace(PoliticaRPCR(),reserva=D(950),maximo_pct=D(10),minimo_pct=D(0))
        d=self.sinal(p,"Bull",btc=0,caixa=1000,medio=None)
        self.assertGreaterEqual(d.caixa_apos,950)
        self.assertLessEqual(d.bruto+d.custo,100)
        d=self.sinal(replace(PoliticaRPCR(),btc_protegido=D(".23"),minimo_pct=D(0)))
        self.assertGreaterEqual(d.btc_apos,D(".23"))

    def test_gatilhos_e_equilibrio(self):
        d=self.sinal(regime="Lateral",btc=1,caixa=1000,preco=1000,medio=1000)
        self.assertEqual(d.lado,"Aguardar")
        self.assertAlmostEqual(float(d.gatilho_compra),818.181818,places=4)
        self.assertAlmostEqual(float(d.gatilho_venda),1222.222222,places=4)
        self.assertGreater(d.equilibrio,1000)

    def test_invalidos(self):
        for dados in ({"btc":1,"medio":None},{"caixa":-1},{"preco":"NaN"},{"preco":0}):
            with self.subTest(dados=dados), self.assertRaises(ValueError):
                self.sinal(**dados)

    def test_minimo_e_destino(self):
        d=self.sinal(replace(PoliticaRPCR(),minimo=D(999999)))
        self.assertEqual(d.quantidade,0)
        self.assertEqual(d.lado,"Aguardar")
        d=self.sinal(replace(PoliticaRPCR(),destino="Centro"))
        self.assertAlmostEqual(float(d.exposicao_apos),25,places=5)

    def test_estado_versionado_e_auditoria(self):
        with tempfile.TemporaryDirectory() as pasta:
            e=EstadoRPCR(pasta)
            self.assertIsNone(e.regime)
            e.salvar(PoliticaRPCR(),"Bear")
            e.salvar(PoliticaRPCR(),"Bull")
            d=self.sinal()
            e.registrar(2,{"preco":43000},d)
            e.registrar(2,{"preco":43000},d)
            self.assertEqual(len(e.auditoria.read_text().splitlines()),1)
            e2=EstadoRPCR(pasta)
            self.assertEqual(e2.regime,"Bull")
            self.assertEqual(len(e2.historico),2)
