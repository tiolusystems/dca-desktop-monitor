"""Prévia de rebalanceamento baseada no diário operacional."""
import json
from dataclasses import asdict
from pathlib import Path
from tkinter import Misc

import customtkinter as ctk

from backend.estrategia_btc import Politica, avaliar, faixa, numero
from backend.estrategia_monitor import Mercado4h, carteira, gravar_json
from backend.ui_dispatch import UiDispatcher


ABA = "Estratégia BTC"
CAMPOS = {
    "reserva": "Caixa protegido (USDT)",
    "btc_protegido": "Saldo mínimo a manter (BTC)",
    "compra_pct": "Máximo por compra (% do caixa livre)",
    "venda_pct": "Máximo por venda (% dos BTC livres)",
    "peso_base": "Alvo em BTC no preço médio (%)",
    "multiplo": "Múltiplo do preço médio na alta",
    "peso_alta": "Alvo em BTC nesse múltiplo (%)",
    "faixa_min": "Faixa mínima de preço (%)",
    "fator_vol": "Fator de volatilidade (0 = faixa fixa)",
    "dias": "Janela de volatilidade (dias)",
    "taxa": "Corretagem estimada por lado (%)",
    "minimo": "Ordem mínima (USDT)",
}


class JanelaEstrategia(ctk.CTkScrollableFrame):
    def __init__(self, parent, dm, precos, engine):
        super().__init__(parent)
        self.dm, self.precos, self.engine = dm, precos, engine
        self.arquivo = Path(dm._store.diretorio) / "estrategia-btc-v1.json"
        self.banda = self.arquivo.with_name("estrategia-btc-faixa-v1.json")
        self.mercado = Mercado4h()
        self.tasks = UiDispatcher(self)
        self.politica = None
        self.peso_atual = None
        aviso = "Revise os parâmetros e salve para calcular a indicação."
        try:
            self.politica = Politica.ler(json.loads(self.arquivo.read_text(encoding="utf-8")))
            aviso = "Usando parâmetros salvos."
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as exc:
            aviso = f"Configuração indisponível: {exc}"

        self.grid_columnconfigure(0, weight=1)
        self.resumo = ctk.CTkLabel(self, text="Lendo BTC e USDT do diário operacional…", anchor="w")
        self.resumo.grid(row=0, column=0, sticky="ew", padx=16, pady=6)
        self.sinal = ctk.CTkLabel(self, text="", anchor="w", justify="left", wraplength=810)
        self.sinal.grid(row=1, column=0, sticky="ew", padx=16)
        form = ctk.CTkFrame(self)
        form.grid(row=2, column=0, sticky="ew", padx=12, pady=8)
        self.entradas = {}
        valores = asdict(self.politica or Politica())
        for i, nome in enumerate(CAMPOS):
            valor = valores[nome]
            linha, col = divmod(i, 2)
            ctk.CTkLabel(form, text=CAMPOS[nome], anchor="w").grid(
                row=linha, column=col*2, sticky="w", padx=8, pady=3)
            entrada = ctk.CTkEntry(form, width=90)
            entrada.insert(0, str(valor))
            entrada.grid(row=linha, column=col*2+1, padx=6, pady=3)
            self.entradas[nome] = entrada

        self.externo = ctk.CTkCheckBox(form, text="Disponibilizar também o USDT de custódias externas declaradas")
        self.externo.grid(row=6, column=0, columnspan=4, sticky="w", padx=8, pady=8)
        if valores["caixa_externo"]:
            self.externo.select()

        barra = ctk.CTkFrame(self)
        barra.grid(row=3, column=0, sticky="ew", padx=12)
        ctk.CTkButton(barra, text="Usar proporção do diário no PM",
                      command=self.usar_peso).pack(side="left", padx=6, pady=6)
        ctk.CTkButton(barra, text="Salvar parâmetros", command=self.salvar).pack(side="left", padx=6)
        self.aviso = ctk.CTkLabel(self, text=aviso, anchor="w", justify="left", wraplength=810)
        self.aviso.grid(row=4, column=0, sticky="ew", padx=16)
        ctk.CTkLabel(self, anchor="w", justify="left", wraplength=810,
                     text="Prévia sobre o diário operacional e posições iniciais. Registre as execuções "
                     "em Registrar Operação. BTC em custódia externa fica fora das vendas."
                     ).grid(row=5, column=0, sticky="ew", padx=16, pady=6)
        Misc.bind(self, "<Map>", lambda _e: self.atualizar(), add="+")

    def usar_peso(self):
        if self.peso_atual is None:
            self.aviso.configure(text="É preciso ter BTC com custo conhecido e saldo USDT positivo.")
            return
        entrada = self.entradas["peso_base"]
        entrada.delete(0, "end")
        entrada.insert(0, f"{self.peso_atual:.6f}")
        self.aviso.configure(text="Proporção preenchida. Salve para aplicar.")

    def salvar(self):
        dados = {k: e.get() for k, e in self.entradas.items()}
        dados["caixa_externo"] = bool(self.externo.get())
        try:
            politica = Politica.ler(dados)
            gravar_json(self.arquivo, dados)
        except (ValueError, OSError) as exc:
            self.aviso.configure(text=str(exc))
            return
        self.politica = politica
        self.sinal.configure(text="Recalculando com os parâmetros salvos…")
        self.aviso.configure(text="Parâmetros salvos.")
        self.atualizar()

    def atualizar(self):
        if self.winfo_ismapped():
            politica = self.politica
            self.tasks.run(lambda: self._consultar(politica))

    def _consultar(self, p):
        resumo, peso = "Saldos indisponíveis.", None
        try:
            btc, caixa, medio, ref, chave = carteira(self.dm, self.engine, p.caixa_externo if p else False)
            resumo = f"Diário operacional   •   {btc:.8f} BTC   •   {caixa:.2f} USDT"
            if p and p.caixa_externo:
                resumo += " (inclui USDT externo)"
            if medio is None or ref is None or numero(medio) <= 0:
                raise ValueError("Preço médio de BTC indisponível. Confira os lançamentos e posições iniciais.")
            medio = numero(medio)
            if btc > 0 and caixa > 0:
                peso = 100*btc*medio/(btc*medio+caixa)
            resumo += f"   •   PM {medio:.2f} USDT"
            sinal = self._indicar(p, btc, caixa, medio, ref, chave) if p else "Sem configuração ativa."
        except Exception as exc:
            sinal = f"Indicação indisponível: {exc}"

        def mostrar():
            if self.politica is p:
                self.peso_atual = peso
                self.resumo.configure(text=resumo)
                self.sinal.configure(text=sinal)
        self.tasks.post(mostrar)

    def _indicar(self, p, btc, caixa, medio, ref, chave):
        serie = self.mercado.fechamentos(p.dias if p.fator_vol else 2)
        cotacao = self.precos.precos_para_avaliacao().get("BTC")
        if cotacao is None:
            raise ValueError("Aguardando cotação BTC/USDT válida.")
        chave += [str(p.faixa_min), str(p.fator_vol), str(p.dias)]
        try:
            memoria = json.loads(self.banda.read_text(encoding="utf-8"))
        except FileNotFoundError:
            memoria = {}
        if memoria.get("chave") == chave:
            banda = numero(memoria["banda"])
        else:
            banda = faixa(p, serie)
            gravar_json(self.banda, {"chave": chave, "banda": str(banda)})
        lado, qtd, alvo, piso, teto, motivo = avaliar(
            p, btc=btc, caixa=caixa, medio=medio, referencia=ref, preco=cotacao,
            fechamento=serie[-1], banda=banda)
        preco = numero(cotacao)
        return (f"{lado}   •   {qtd:.8f} BTC   •   {qtd*preco:.2f} USDT antes da taxa\n"
                f"Caixa acima do piso: {max(0, caixa-p.reserva):.2f} USDT   •   Alvo BTC: {alvo:.2f}%\n"
                f"Referência: {numero(ref):.2f}   •   Faixa: {banda:.2f}%   •   "
                f"Compra ≤ {piso:.2f}   |   Venda ≥ {teto:.2f}\n"
                f"Fechamento 4h: {serie[-1]:.2f}   •   Cotação: {preco:.2f}   •   {motivo}")
