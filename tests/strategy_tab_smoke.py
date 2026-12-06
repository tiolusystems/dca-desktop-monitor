"""Execute com display (xvfb-run -a python -m tests.strategy_tab_smoke)."""
import tempfile
import time
from pathlib import Path
from unittest.mock import Mock

import customtkinter as ctk
from backend.backend import DataManager, AnalysisEngine
from gui.janela_estrategia import JanelaEstrategia


def esperar(root, pred):
    fim = time.monotonic()+5
    while time.monotonic() < fim:
        root.update()
        if pred():
            return
        time.sleep(.01)
    raise AssertionError("A aba não apresentou o resultado esperado")


def main():
    with tempfile.TemporaryDirectory() as tmp:
        dm = DataManager(data_dir=Path(tmp)/"db", legacy_csv=Path(tmp)/"original.csv")
        ops = [
            ["2025-01-01 10:00:00", "USDT", "compra", "2000", "5", "2000", "5"],
            ["2025-01-02 10:00:00", "BTC", "compra", "1000", "1000", "1", "5"],
            ["2025-01-03 10:00:00", "ETH", "compra", "400", "400", "1", "5"],
        ]
        for row in ops:
            assert dm.salvar_operacao(row), dm.ultimo_erro
        root = ctk.CTk()
        root.geometry("960x540")
        try:
            precos = Mock()
            precos.precos_para_avaliacao.return_value = {"BTC": 900}
            def abrir():
                tab = JanelaEstrategia(root, dm, precos, AnalysisEngine)
                tab.mercado.fechamentos = lambda dias: [900]*(int(dias)*6+1)
                tab.pack(fill="both", expand=True)
                return tab
            tab = abrir()
            esperar(root, lambda: "600.00 USDT" in tab.resumo.cget("text"))
            tab.usar_peso()
            tab.salvar()
            esperar(root, lambda: "Comprar" in tab.sinal.cget("text"))
            assert dm.salvar_operacao(["2025-01-04 10:00:00", "ETH", "venda", "450", "450", "1", "5", "2"])
            tab.atualizar()
            esperar(root, lambda: "1048.00 USDT" in tab.resumo.cget("text"))
            precos.precos_para_avaliacao.return_value = {}
            tab.atualizar()
            esperar(root, lambda: "Indicação indisponível" in tab.sinal.cget("text"))
            tab.destroy()
            tab = abrir()
            esperar(root, lambda: "Indicação indisponível" in tab.sinal.cget("text"))
            assert tab.politica is not None
        finally:
            root.destroy()


if __name__ == "__main__":
    main()
