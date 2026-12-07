import unittest
import tempfile
from dataclasses import replace
from decimal import Decimal as D
from backend.estrategia_ciclica import PoliticaCiclica,avaliar
from backend.ciclo_estado import transicao,calcular,progresso,salvar_estado,ler_estado,registrar_avanco,reconciliar
from backend.rpcr_marco import hash_dados

class CicloTest(unittest.TestCase):
    def sinal(self,**kw):
        args=dict(fase="Bear",btc=".1",caixa="5000",preco="60000",medio="90000",max365="100000",
            caixa_base="5000",comprado=0,btc_base=0,vendido=0)
        args.update(kw)
        return avaliar(PoliticaCiclica(),**args)
    def test_compra_e_reserva(self):
        d=self.sinal()
        self.assertEqual(d.lado,"Comprar")
        self.assertEqual(d.nivel,D(45))
        self.assertEqual(d.limite,D(2250))
        self.assertLessEqual(d.bruto+d.taxa,d.patrimonio*D(".15"))
        self.assertEqual(self.sinal(comprado=2250).lado,"Aguardar")
        self.assertEqual(self.sinal(caixa=1000,preco=40000).lado,"Aguardar")
    def test_bull(self):
        kw=dict(fase="Bull",btc_base=".1",pm_bull="50000",max_bull="120000",preco="100000",medio="50000")
        d=self.sinal(**kw)
        self.assertEqual(d.lado,"Vender")
        self.assertEqual(d.nivel,D(45))
        self.assertGreater(d.resultado,0)
        self.assertEqual(self.sinal(**(kw|{"preco":"120000"})).lado,"Aguardar")
        self.assertEqual(self.sinal(**(kw|{"medio":"110000"})).lado,"Aguardar")
        self.assertEqual(self.sinal(**(kw|{"vendido":".045"})).lado,"Aguardar")
    def test_recuperacao(self):
        self.assertEqual(self.sinal(fase="Recuperação").lado,"Aguardar")
    def test_transicao_sem_reset(self):
        p=PoliticaCiclica();origem={"tipo":"diario_operacional"}
        cap=([],hash_dados([]));wallet=(D(".1"),D(5000),D(90000),origem)
        def fase(s,f):return transicao(s,fase=f,politica=p,max365=100000,max_bull=100000,captura=cap,carteira=wallet,preco=60000)
        s=fase({"formato":"CICLO-1","historico":[]},"Bear")
        with self.assertRaises(ValueError):fase(s,"Bear")
        # Confirmed expenditure is carried into a failed recovery.
        s["historico"][-1]["comprado_base"]="2000"
        s=fase(fase(s,"Recuperação"),"Bear")
        self.assertEqual(s["historico"][-1]["comprado_base"],"2000")
        self.assertEqual(s["historico"][-1]["caixa_base"],"5000")
        d,_,_=calcular(s,cap,wallet,60000)
        self.assertEqual(d.executado,D(2000))
        with self.assertRaises(ValueError):progresso(s["historico"][-1],cap,{"tipo":"alterado"})
        with tempfile.TemporaryDirectory() as tmp:
            salvar_estado(tmp,s);self.assertEqual(ler_estado(tmp),s)
    def test_novo_ciclo(self):
        p=PoliticaCiclica();cap=([],hash_dados([]));wallet=(D(".1"),D(5000),D(90000),{})
        def f(s,fase):return transicao(s,fase=fase,politica=p,max365=100000,max_bull=100000,captura=cap,carteira=wallet,preco=60000)
        s=f({"historico":[]},"Bear");s=f(s,"Bull");s=f(s,"Bear")
        self.assertEqual(s["historico"][-1]["comprado_base"],"0")

    def test_avanco_selado_e_reconciliacao(self):
        from datetime import datetime,timedelta
        p=PoliticaCiclica();origem={"tipo":"diario_operacional"}
        cap=([],hash_dados([]));wallet=(D(".1"),D(5000),D(90000),origem)
        s=transicao({"historico":[]},fase="Bear",politica=p,max365=100000,max_bull="",captura=cap,carteira=wallet,preco=60000)
        s["historico"][-1]["data_local"]=(datetime.now()-timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
        op=dict(Data=(datetime.now()-timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S"),Moeda="BTC",Operacao="compra",
                Valor_USDT="600",Preco="60000",Quantidade=".01",Taxa_BRL="5",Taxa_Corretagem_USDT="1")
        newcap=([op],cap[1])
        wallet2=(D(".11"),D(4399),D(9601)/D(".11"),origem)
        s=registrar_avanco(s,newcap,wallet2,D(100000),None)
        self.assertEqual(s["historico"][-1]["comprado_base"],"601")
        with self.assertRaises(ValueError):progresso(s["historico"][-1],cap,origem)
        wallet3=(D(".11"),D(4300),D(9601)/D(".11"),{"tipo":"marco_declarado","revisao":2})
        with self.assertRaises(ValueError):reconciliar(s,newcap,wallet3,comprado=600,vendido=0,evidencia="Extrato real conferido")
        novo=reconciliar(s,newcap,wallet3,comprado=700,vendido=0,evidencia="Extrato real conferido")
        self.assertEqual(novo["historico"][-1]["caixa_base"],"5000")
        d,_,_=calcular(novo,newcap,wallet3,60000)
        self.assertEqual(d.executado,D(700))
