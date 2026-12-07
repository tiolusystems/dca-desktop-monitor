import tempfile
import unittest
from decimal import Decimal as D
from pathlib import Path
from types import SimpleNamespace
from backend.rpcr_marco import capturar,salvar_marco,calcular_marco,carregar_marcos,MARCO_RPCR
from backend.rpcr_estado import carteira_rpcr
from backend.backend import DataManager,AnalysisEngine
from backend.recovery_bundle import exportar_pacote,recuperar_pacote

def op(moeda,tipo,valor,preco,qtd,taxa="0",data="2025-12-02 10:00:00"):
    return dict(Data=data,Moeda=moeda,Operacao=tipo,Valor_USDT=valor,Preco=preco,Quantidade=qtd,Taxa_BRL="5",Taxa_Corretagem_USDT=taxa)

class MarcoTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.pasta=Path(tmp.name)
        self.ops=[op("DOGE","compra","999","1","2",data="2025-01-01 10:00:00")]
        self.ext=[]
        self.dm=SimpleNamespace(_store=SimpleNamespace(diretorio=self.pasta),
            carregar_operacoes_precisas=lambda:list(self.ops),carregar_posicoes_iniciais=lambda:[],
            carregar_posicoes_externas=lambda:list(self.ext),carregar_movimentos_custodia=lambda:[])

    def salvar(self,dm=None,**kw):
        dm=dm or self.dm
        dados=dict(btc=".1",usdt="4000",pm="60000",custodia="Binance Spot",
                   evidencia="Extrato e custo documentados",captura_confirmada=capturar(dm))
        dados.update(kw)
        return salvar_marco(dm,**dados)

    def test_historico_ativo_exige_marco(self):
        p=self.pasta/"evidencias";p.mkdir()
        (p/"historico-ativo.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"Confirmar"):
            carteira_rpcr(self.dm,AnalysisEngine)
        self.salvar()
        self.assertEqual(carteira_rpcr(self.dm,AnalysisEngine),(D(".1"),D(4000),D(60000)))
        self.assertEqual(len(self.ops),1)

    def test_replay_exato(self):
        item=self.salvar(); item["data_local"]="2025-12-01 00:00:00"
        self.ops.extend([op("ETH","venda","500","500","1","2"),
                         op("BTC","compra","1000","50000",".02","1"),
                         op("BTC","venda","600","60000",".01","1")])
        q,c,pm=calcular_marco(item,capturar(self.dm))
        self.assertEqual(q,D(".11"))
        self.assertEqual(c,D(4096))
        self.assertAlmostEqual(pm,D(7001)/D(".12"),places=20)

    def test_edicao_retroatividade_e_custodia(self):
        item=self.salvar()
        self.ops.append(op("BTC","compra","50","50000",".001",data="2025-01-02 00:00:00"))
        with self.assertRaisesRegex(ValueError,"anterior ou simultânea"):
            calcular_marco(item,capturar(self.dm))
        self.ops.pop()
        self.ext.append({"Moeda":"BTC"})
        with self.assertRaisesRegex(ValueError,"custódias"):
            calcular_marco(item,capturar(self.dm))
        self.ext.clear()
        self.ops[0]=dict(self.ops[0],Valor_USDT="998")
        with self.assertRaisesRegex(ValueError,"editado"):
            calcular_marco(item,capturar(self.dm))

    def test_sem_dados_inventados(self):
        for dados in ({"pm":""},{"usdt":"-1"},{"btc":"NaN"},{"evidencia":""}):
            with self.subTest(dados=dados),self.assertRaises(ValueError): self.salvar(**dados)
        item=self.salvar()
        with self.assertRaisesRegex(ValueError,"Desative"):
            carteira_rpcr(self.dm,AnalysisEngine,True)
        item["data_local"]="2025-12-01 00:00:00"
        self.ops.append(op("BTC","venda","10000","50000",".2"))
        with self.assertRaisesRegex(ValueError,"supera"):
            calcular_marco(item,capturar(self.dm))
        self.ops[-1]=op("ETH","venda","500","500","1",None)
        with self.assertRaisesRegex(ValueError,"taxa USDT"):
            calcular_marco(item,capturar(self.dm))

    def test_reconfirmacao_e_backup(self):
        dm=DataManager(data_dir=self.pasta/"db",auto_import_legacy=False)
        original=dm.arquivo_db.read_bytes()
        self.salvar(dm);self.salvar(dm,usdt="4500")
        self.assertEqual(dm.arquivo_db.read_bytes(),original)
        target=self.pasta/"restore"
        exportar_pacote(dm.arquivo_db,self.pasta/"backup.zip")
        recuperar_pacote(self.pasta/"backup.zip",target)
        history=carregar_marcos(target)
        self.assertEqual(len(history),2)
        self.assertEqual(history[-1]["usdt"],"4500")
        self.assertEqual((target/MARCO_RPCR).read_bytes(),(dm.arquivo_db.parent/MARCO_RPCR).read_bytes())
