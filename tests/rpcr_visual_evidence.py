"""Real Tk screenshots with an isolated synthetic ledger (no internet)."""
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock
import customtkinter as ctk
from PIL import ImageGrab
from backend.backend import DataManager, AnalysisEngine
from gui.janela_rpcr import JanelaRPCR
from tests.rpcr_tab_smoke import esperar

def main():
    out=Path("rpcr-visual-evidence")
    out.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        dm=DataManager(data_dir=Path(tmp)/"db",legacy_csv=Path(tmp)/"none.csv")
        for row in [
            ["2025-01-01 10:00:00","USDT","compra","10000","5","10000","5"],
            ["2025-01-02 10:00:00","BTC","compra","6000","60000","0.1","5","9"],
        ]:
            assert dm.salvar_operacao(row),dm.ultimo_erro
        precos=Mock()
        precos.precos_para_avaliacao.return_value={"BTC":50000}
        ctk.set_appearance_mode("dark")
        root=ctk.CTk()
        root.geometry("1000x1000+15+15")
        root.title("DCA Monitor | Homologação visual RPCR • dados fictícios")
        try:
            tab=JanelaRPCR(root,dm,precos,AnalysisEngine)
            tab.pack(fill="both",expand=True)
            root.update()
            tab.regime.set("Bear")
            tab.salvar()
            def captura(nome):
                # Wait for Tk tab animation and window-manager repaint.
                fim=time.monotonic()+0.4
                while time.monotonic()<fim:
                    root.update_idletasks();root.update();time.sleep(.02)
                x,y=root.winfo_rootx(),root.winfo_rooty()
                ImageGrab.grab(bbox=(x,y,x+root.winfo_width(),y+root.winfo_height())).save(out/nome)
            esperar(root,lambda:tab.sinal.cget("text")=="VENDA DEFENSIVA")
            captura("01_bear_venda_defensiva.png")
            tab.regime.set("Lateral")
            tab.mudou("Lateral")
            esperar(root,lambda:tab.sinal.cget("text")=="BLOQUEADO")
            captura("02_lateral_venda_bloqueada.png")
            tab.regime.set("Bull")
            tab.mudou("Bull")
            esperar(root,lambda:tab.sinal.cget("text")=="COMPRAR")
            captura("03_bull_compra.png")
            tab.tabs.set("Parâmetros")
            captura("04_parametros.png")
            ctk.set_appearance_mode("light")
            tab.tabs.set("Decisão")
            captura("05_tema_claro.png")
            tab.tabs.set("Detalhes")
            captura("06_detalhes.png")
            tab.tabs.set("Decisão")
            p=dm._store.diretorio/"evidencias"
            p.mkdir(exist_ok=True)
            (p/"historico-ativo.json").write_text("{}")
            tab.atualizar()
            esperar(root,lambda:tab.sinal.cget("text")=="DADOS BLOQUEADOS")
            captura("07_marco_necessario.png")
            dialog=tab.confirmar_saldos()
            root.update()
            for k,v in dict(btc=".1",usdt="4000",pm="60000",custodia="Binance Spot",evidencia="Extrato fictício").items():
                dialog.campos_marco[k].insert(0,v)
            dialog.aceite_marco.select()
            root.update()
            x,y=dialog.winfo_rootx(),dialog.winfo_rooty()
            ImageGrab.grab(bbox=(x,y,x+dialog.winfo_width(),y+dialog.winfo_height())).save(out/"08_confirmar_saldos.png")
            dialog.btn_marco.invoke()
            esperar(root,lambda:"4.000,00" in tab.valores["caixa"].cget("text") and tab.sinal.winfo_viewable())
            captura("09_marco_operacional.png")
        finally:
            root.destroy()

if __name__=="__main__": main()
