"""Exercise the actual RPCR screen using an isolated, synthetic ledger."""
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock
import customtkinter as ctk
from backend.backend import DataManager, AnalysisEngine
from gui.janela_rpcr import JanelaRPCR

def esperar(root,pred):
    fim=time.monotonic()+8
    while time.monotonic()<fim:
        root.update()
        if pred(): return
        time.sleep(.02)
    raise AssertionError("RPCR: resultado esperado não apareceu")

def main():
    with tempfile.TemporaryDirectory() as tmp:
        dm=DataManager(data_dir=Path(tmp)/"db",legacy_csv=Path(tmp)/"none.csv")
        for row in [
            ["2025-01-01 10:00:00","USDT","compra","2000","5","2000","5"],
            ["2025-01-02 10:00:00","BTC","compra","1000","1000","1","5"],
            ["2025-01-03 10:00:00","ETH","compra","400","400","1","5"],
        ]:
            assert dm.salvar_operacao(row),dm.ultimo_erro
        precos=Mock()
        precos.precos_para_avaliacao.return_value={"BTC":900}
        root=ctk.CTk()
        root.geometry("960x610")
        try:
            def abrir():
                tab=JanelaRPCR(root,dm,precos,AnalysisEngine)
                tab.pack(fill="both",expand=True)
                root.update()
                return tab
            tab=abrir()
            assert tab.estado.regime is None
            tab.regime.set("Bear")
            tab.salvar()
            esperar(root,lambda:tab.sinal.cget("text")=="VENDA DEFENSIVA")
            assert tab.confirmar.cget("state")=="normal"
            assert "600,00" in tab.valores["caixa"].cget("text")
            tab.regime.set("Lateral")
            tab.mudou("Lateral")
            # 60% BTC > 55% and 900 < cost basis.
            esperar(root,lambda:tab.sinal.cget("text")=="BLOQUEADO")
            assert dm.salvar_operacao(["2025-01-04 10:00:00","ETH","venda","450","450","1","5","2"])
            tab.atualizar()
            esperar(root,lambda:"1.048,00" in tab.valores["caixa"].cget("text"))
            assert tab.sinal.cget("text")=="AGUARDAR"
            precos.precos_para_avaliacao.return_value={}
            tab.atualizar()
            esperar(root,lambda:"indisponível" in tab.motivo.cget("text").lower())
            tab.destroy()
            tab=abrir()
            assert tab.estado.regime=="Lateral"
            assert len(tab.estado.historico)==2
            from backend.rpcr_marco import carregar_marcos
            precos.precos_para_avaliacao.return_value={"BTC":50000}
            p=dm._store.diretorio/"evidencias"
            p.mkdir(exist_ok=True)
            (p/"historico-ativo.json").write_text("{}")
            tab.atualizar()
            esperar(root,lambda:"Histórico integral" in tab.motivo.cget("text"))
            dialog=tab.confirmar_saldos()
            root.update()
            for k,v in dict(btc=".1",usdt="4000",pm="60000",custodia="Binance Spot",evidencia="Extrato de teste").items():
                dialog.campos_marco[k].insert(0,v)
            dialog.btn_marco.invoke()
            assert not carregar_marcos(dm._store.diretorio)
            dialog.aceite_marco.select()
            dialog.btn_marco.invoke()
            esperar(root,lambda:"4.000,00" in tab.valores["caixa"].cget("text") and tab.sinal.winfo_viewable())
            assert tab.snapshot[1]["origem"]["tipo"]=="marco_declarado"
        finally:
            root.destroy()

if __name__=="__main__":
    main()
