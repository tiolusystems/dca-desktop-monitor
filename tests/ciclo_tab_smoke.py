import tempfile
from pathlib import Path
from unittest.mock import Mock,patch
import customtkinter as ctk
from backend.backend import DataManager,AnalysisEngine
from gui.janela_ciclica import JanelaCiclica
from tests.rpcr_tab_smoke import esperar

def main():
    with tempfile.TemporaryDirectory() as tmp:
        dm=DataManager(data_dir=Path(tmp)/"db",legacy_csv=Path(tmp)/"none.csv")
        for row in [["2025-01-01 10:00:00","USDT","compra","10000","5","10000","5"],
                    ["2025-01-02 10:00:00","BTC","compra","5000","50000",".1","5","0"]]:
            assert dm.salvar_operacao(row),dm.ultimo_erro
        px=Mock();px.precos_para_avaliacao.return_value={"BTC":40000}
        root=ctk.CTk();root.geometry("1000x720")
        try:
            tab=JanelaCiclica(root,dm,px,AnalysisEngine);tab.pack(fill="both",expand=True);root.update()
            with patch("gui.janela_ciclica.messagebox.askyesno",return_value=True):tab.confirmar()
            esperar(root,lambda:tab.sinal.cget("text")=="COMPRAR")
            assert tab.snapshot.nivel_compra==45
            px.precos_para_avaliacao.return_value={"BTC":120000}
            tab.atualizar();esperar(root,lambda:tab.sinal.cget("text")=="VENDER")
            assert tab.snapshot.nivel_venda==80
            assert tab.snapshot.btc_apos>=tab.snapshot.reserva_btc
            assert tab.rel["realizado"].cget("text")=="0,00"
            tab.preco_sim.insert(0,"30000");tab.simular();assert "8.000,00" in tab.sim_result.cget("text")
            px.precos_para_avaliacao.return_value={"BTC":150000}
            tab.atualizar();esperar(root,lambda:tab.snapshot is not None and tab.snapshot.nivel_venda==85)
            px.precos_para_avaliacao.return_value={}
            tab.atualizar();esperar(root,lambda:tab.sinal.cget("text")=="DADOS BLOQUEADOS")
        finally:root.destroy()
if __name__=="__main__":main()
