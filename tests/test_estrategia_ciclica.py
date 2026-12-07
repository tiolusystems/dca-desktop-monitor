import unittest,tempfile
from dataclasses import replace
from decimal import Decimal as D
from datetime import datetime,timedelta
from backend.estrategia_ciclica import PoliticaCiclica,avaliar
from backend.ciclo_estado import inicializar,atualizar,aplicar,calcular,reconciliar,salvar_estado,ler_estado,FORMATO
from backend.rpcr_marco import hash_dados
from backend.gpo_gestao import indicadores,cenarios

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

    def test_dupla_reserva_e_acima_alvo(self):
        d=self.d(preco=150000)
        self.assertEqual(d.nivel_venda,D(85))
        self.assertGreaterEqual(d.btc_apos,D(".015"))
        self.assertEqual(self.d(preco=150000,btc=".015",vendido=".085").lado,"Aguardar")
        d=self.d(preco=30000,caixa=5000,caixa_inicial=10000)
        self.assertGreaterEqual(d.caixa_apos,D(2000))
        self.assertEqual(self.d(preco=150000,btc=".01",btc_inicial=".1").lado,"Aguardar")
        self.assertEqual(self.d(preco=30000,caixa=1000,caixa_inicial=10000).lado,"Aguardar")
        for p in (replace(PoliticaCiclica(),reserva_pct=D(0)),replace(PoliticaCiclica(),btc_reserva_pct=D(0))):
            with self.assertRaises(ValueError):PoliticaCiclica.ler(__import__("dataclasses").asdict(p))
    def test_gestao(self):
        from backend.gpo_gestao import iniciar,avancar,invalidar
        origem={"tipo":"diario_operacional"}
        w=(D(".1"),D(5000),D(81000),origem);g=iniciar(w)
        b=dict(Data="2025-01-01 10:00:00",Moeda="BTC",Operacao="compra",Valor_USDT="700",Quantidade=".01",Taxa_Corretagem_USDT="1")
        w1=(D(".11"),D(4299),D(8801)/D(".11"),origem);g=avancar(g,[b],w1)
        self.assertEqual(g["fluxo_externo"],0);self.assertEqual(g["taxas"],1)
        s=dict(Data="2025-01-02 10:00:00",Moeda="BTC",Operacao="venda",Valor_USDT="1000",Quantidade=".01",Taxa_Corretagem_USDT="1")
        w2=(D(".1"),D(6298),w1[2],origem);g=avancar(g,[s],w2)
        a=indicadores(g,100000,w2)
        self.assertEqual(g["fluxo_externo"],D(1000));self.assertEqual(a["taxas"],2)
        self.assertAlmostEqual(a["realizado"],D(999)-D(".01")*w1[2])
        self.assertEqual(a["excedente"],D(298))
        self.assertEqual(cenarios(".1",6298,[30000])[0][1],9298)
        self.assertIsNone(indicadores(invalidar(g,w2),100000,w2)["realizado"])
