import unittest,tempfile
from dataclasses import replace
from decimal import Decimal as D
from datetime import datetime,timedelta
from backend.estrategia_ciclica import PoliticaCiclica,avaliar
from backend.ciclo_estado import inicializar,atualizar,aplicar,calcular,reconciliar,salvar_estado,ler_estado,FORMATO
from backend.rpcr_marco import hash_dados

class EscadasTest(unittest.TestCase):
    def d(self,**kw):
        args=dict(btc=".1",caixa=5000,preco=72900,medio=81000,pm_compra=81000,pm_venda=81000,comprado=0,vendido=0)
        args.update(kw)
        return avaliar(PoliticaCiclica(),**args)
    def test_compra(self):
        d=self.d()
        self.assertEqual(d.lado,"Comprar");self.assertEqual(d.nivel_compra,D(25))
        self.assertLess(d.pm_apos,D(81000))
        self.assertLessEqual(d.bruto+d.taxa,D(1250))
        self.assertEqual(self.d(caixa=3750,comprado=1250).lado,"Aguardar")
        self.assertEqual(self.d(preco=80999).lado,"Aguardar")
    def test_venda(self):
        for px,pct in ((89100,5),(97200,15),(105300,30),(120000,80)):
            d=self.d(preco=px);self.assertEqual(d.lado,"Vender");self.assertEqual(d.nivel_venda,D(pct))
            self.assertGreater(d.resultado,0);self.assertEqual(d.pm_apos,D(81000))
        self.assertEqual(self.d(preco=120000,btc=".02",vendido=".08").lado,"Aguardar")
        self.assertEqual(self.d(preco=85000).lado,"Aguardar")
    def test_pm_movel_e_caixa(self):
        self.assertEqual(self.d(preco=77000,medio=70000,pm_venda=70000).nivel_venda,D(5))
        self.assertEqual(self.d(preco=100000,medio=70000,pm_venda=70000).nivel_venda,D(30))
        self.assertGreater(self.d(caixa=10000).bruto,self.d().bruto)
        self.assertEqual(self.d(preco=70000,medio=69000).lado,"Aguardar")
    def test_sequencia(self):
        p=PoliticaCiclica();origem={"tipo":"diario_operacional"}
        cap=([],hash_dados([]));w=(D(".1"),D(5000),D(81000),origem)
        s=inicializar({"formato":FORMATO,"historico":[]},p,cap,w)
        s["historico"][-1]["data_local"]=(datetime.now()-timedelta(days=3)).strftime("%Y-%m-%d %H:%M:%S")
        def op(d,t,valor,qtd):
            return dict(Data=(datetime.now()-timedelta(days=d)).strftime("%Y-%m-%d %H:%M:%S"),Moeda="BTC",Operacao=t,Valor_USDT=str(valor),Preco=str(D(valor)/D(qtd)),Quantidade=qtd,Taxa_BRL="5",Taxa_Corretagem_USDT="1")
        buy=op(2,"compra",700,".01");cap1=([buy],cap[1]);w1=(D(".11"),D(4299),D(8801)/D(".11"),origem)
        s1,d=calcular(s,cap1,w1,70000)
        m=s1["historico"][-1]
        self.assertEqual(m["comprado"],"701");self.assertEqual(D(m["pm_compra"]),D(81000));self.assertEqual(D(m["pm_venda"]),w1[2])
        self.assertEqual(atualizar(s1,cap1,w1),s1)
        s2=aplicar(s1,replace(p,alvo=D(130000)),cap1,w1);self.assertEqual(s2["historico"][-1]["comprado"],"701")
        sell=op(1,"venda",1000,".01");cap2=([buy,sell],cap[1]);w2=(D(".1"),D(5298),w1[2],origem)
        s3=atualizar(s2,cap2,w2);m=s3["historico"][-1]
        self.assertEqual(m["comprado"],"0");self.assertEqual(m["vendido"],"0.01");self.assertEqual(D(m["pm_compra"]),w1[2])
        with self.assertRaises(ValueError):atualizar(s3,cap1,w1)
        with self.assertRaises(ValueError):atualizar(s,cap2,w2)
        with self.assertRaises(ValueError):reconciliar(s3,cap2,w2,comprado=0,vendido=0,evidencia="Extrato real conferido")
        with tempfile.TemporaryDirectory() as tmp:
            salvar_estado(tmp,s3);self.assertEqual(ler_estado(tmp),s3)
