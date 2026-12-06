"""Central RPCR. Indicações informativas; não cria operações."""
from dataclasses import asdict
from tkinter import Misc, messagebox
import customtkinter as ctk
from backend.estrategia_rpcr import PoliticaRPCR, REGIMES, avaliar_rpcr
from backend.rpcr_estado import EstadoRPCR, carteira_rpcr
from backend.ui_dispatch import UiDispatcher

ABA = "Estratégia BTC"
MUTED = ("#566574", "#A5B2C0")
GREEN = ("#14664C", "#75C6A7")
RED = ("#A32B35", "#F0A0A6")
SURFACE = ("#F5F7FA", "#202833")

def fmt(n, casas=2):
    return "—" if n is None else f"{n:,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")

class JanelaRPCR(ctk.CTkScrollableFrame):
    def __init__(self, parent, dm, precos, engine):
        super().__init__(parent, fg_color="transparent")
        self.dm, self.precos, self.engine = dm, precos, engine
        self.tasks = UiDispatcher(self)
        self.geracao = 0
        self.snapshot = None
        self.estado = None
        erro = ""
        try:
            self.estado = EstadoRPCR(dm._store.diretorio)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            erro = f"Configuração local inválida: {exc}"
        p = self.estado.politica if self.estado and self.estado.politica else PoliticaRPCR()
        self.grid_columnconfigure(0, weight=1)
        cab = ctk.CTkFrame(self, fg_color="transparent")
        cab.grid(row=0,column=0,sticky="ew",padx=12,pady=(8,4))
        cab.grid_columnconfigure(0,weight=1)
        ctk.CTkLabel(cab,text="Estratégia BTC  /  RPCR 2.0",font=ctk.CTkFont(size=23,weight="bold"),anchor="w").grid(row=0,column=0,sticky="w")
        ctk.CTkLabel(cab,text="Rebalanceamento patrimonial • BTC / USDT • execução manual",text_color=MUTED,anchor="w").grid(row=1,column=0,sticky="w")
        self.status = ctk.CTkLabel(cab,text=erro or "Selecione o regime e aplique os parâmetros.",text_color=MUTED,anchor="w",wraplength=630,justify="left")
        self.status.grid(row=2,column=0,sticky="ew",pady=(5,0))
        self.regime = ctk.CTkSegmentedButton(cab,values=list(REGIMES),command=self.mudou,
                                            height=34, font=ctk.CTkFont(size=14,weight="bold"))
        self.regime.grid(row=3,column=0,sticky="ew",pady=(10,5))
        self.regime.set(self.estado.regime if self.estado and self.estado.regime else "")
        self.tabs = ctk.CTkTabview(self, height=420)
        self.tabs.grid(row=1,column=0,sticky="ew",padx=12,pady=(0,10))
        painel = self.tabs.add("Decisão")
        config = self.tabs.add("Parâmetros")
        painel.grid_columnconfigure((0,1),weight=1,uniform="col")
        self.valores = {}
        self.barras = {}
        for i,(chave,titulo) in enumerate((("patrimonio","Patrimônio operacional"),("exposicao","Exposição BTC"),
                                           ("btc","BTC operacional"),("caixa","Caixa USDT"))):
            self.cartao(painel,chave,titulo,i//2,i%2)
        ordem = ctk.CTkFrame(painel,fg_color=SURFACE,corner_radius=10)
        ordem.grid(row=2,column=0,columnspan=2,sticky="ew",padx=4,pady=5)
        ordem.grid_columnconfigure(0,weight=1)
        self.sinal=ctk.CTkLabel(ordem,text="AGUARDAR",font=ctk.CTkFont(size=22,weight="bold"),anchor="w")
        self.sinal.grid(row=0,column=0,sticky="ew",padx=14,pady=(10,0))
        self.volume=ctk.CTkLabel(ordem,text="—",font=ctk.CTkFont(size=17,weight="bold"),anchor="w")
        self.volume.grid(row=1,column=0,sticky="ew",padx=14)
        self.motivo=ctk.CTkLabel(ordem,text="Nenhuma indicação ativa.",anchor="w",justify="left",wraplength=620,text_color=MUTED)
        self.motivo.grid(row=2,column=0,sticky="ew",padx=14,pady=(2,9))
        self.confirmar=ctk.CTkButton(ordem,text="Reconhecer venda defensiva",command=self.reconhecer,state="disabled")
        self.confirmar.grid(row=3,column=0,sticky="w",padx=14,pady=(0,8))
        for i,(chave,titulo) in enumerate((("compra","Gatilho de compra • USDT/BTC"),("venda","Gatilho de venda • USDT/BTC"),
            ("equilibrio","Equilíbrio • USDT/BTC"),("faixa","Faixa desejada • BTC"),
            ("posicao","BTC / USDT após indicação"),("resultado","Custo e resultado estimados"))):
            self.cartao(painel,chave,titulo,3+i//2,i%2,compacto=True)
        self.detalhes=ctk.CTkLabel(painel,text="Gatilhos teóricos por alocação; taxas, PM, reservas e limites podem bloquear a operação. Sem ordens automáticas.",
                                   anchor="w",justify="left",wraplength=620,text_color=MUTED)
        self.detalhes.grid(row=6,column=0,columnspan=2,sticky="ew",padx=6,pady=5)
        ctk.CTkButton(painel,text="Recalcular",command=self.atualizar).grid(row=7,column=0,sticky="w",padx=6,pady=4)
        config.grid_columnconfigure((0,1),weight=1,uniform="cfg")
        self.entradas={}
        grupos=[("Alocação e tolerância",(("bear","Bear • BTC (%)"),("lateral","Lateral • BTC (%)"),("bull","Bull • BTC (%)"),("tolerancia","Tolerância (p.p.)"))),
                ("Custos e limites",(("taxa","Custo por lado (%)"),("minimo","Ordem mínima (USDT)"),("minimo_pct","Ordem mínima (% patrimônio)"),("maximo_pct","Teto por operação (% patrimônio)"),("reserva","Caixa protegido (USDT)"),("btc_protegido","BTC protegido")))]
        for col,(titulo,campos) in enumerate(grupos):
            frame=ctk.CTkFrame(config,fg_color=SURFACE)
            frame.grid(row=0,column=col,sticky="nsew",padx=5,pady=5)
            frame.grid_columnconfigure(0,weight=1)
            ctk.CTkLabel(frame,text=titulo,font=ctk.CTkFont(size=15,weight="bold"),anchor="w").grid(row=0,column=0,columnspan=2,sticky="ew",padx=10,pady=8)
            for i,(nome,rotulo) in enumerate(campos,1):
                ctk.CTkLabel(frame,text=rotulo,anchor="w").grid(row=i,column=0,sticky="w",padx=(10,3),pady=4)
                entrada=ctk.CTkEntry(frame,width=76)
                entrada.insert(0,str(getattr(p,nome)))
                entrada.grid(row=i,column=1,sticky="e",padx=(3,10),pady=4)
                self.entradas[nome]=entrada
        op=ctk.CTkFrame(config,fg_color=SURFACE)
        op.grid(row=1,column=0,columnspan=2,sticky="ew",padx=5,pady=5)
        op.grid_columnconfigure(1,weight=1)
        ctk.CTkLabel(op,text="Política de venda").grid(row=0,column=0,sticky="w",padx=10,pady=6)
        self.politica=ctk.CTkOptionMenu(op,values=["Defensiva","Conservadora","Livre"])
        self.politica.set(p.politica)
        self.politica.grid(row=0,column=1,sticky="ew",padx=10,pady=6)
        ctk.CTkLabel(op,text="Destino do rebalanceamento").grid(row=1,column=0,sticky="w",padx=10,pady=6)
        self.destino=ctk.CTkOptionMenu(op,values=["Fronteira","Intermediário","Centro"])
        self.destino.set(p.destino)
        self.destino.grid(row=1,column=1,sticky="ew",padx=10,pady=6)
        self.externo=ctk.CTkCheckBox(op,text="Incluir USDT externo declarado (exige disponibilidade real)")
        self.externo.grid(row=2,column=0,columnspan=2,sticky="w",padx=10,pady=8)
        if p.caixa_externo: self.externo.select()
        ctk.CTkLabel(config,text="BTC externo não é negociável. A política defensiva admite prejuízo apenas em Bear. Parâmetros experimentais.",wraplength=620,justify="left",text_color=MUTED).grid(row=2,column=0,columnspan=2,sticky="w",padx=8,pady=5)
        ctk.CTkButton(config,text="Aplicar parâmetros e regime",command=self.salvar).grid(row=3,column=0,columnspan=2,sticky="ew",padx=6,pady=8)
        Misc.bind(self,"<Map>",lambda _e:self.atualizar(),add="+")

    def cartao(self, pai, chave, titulo, row, col, compacto=False):
        card=ctk.CTkFrame(pai,fg_color=SURFACE,corner_radius=9)
        card.grid(row=row,column=col,sticky="nsew",padx=4,pady=4)
        ctk.CTkLabel(card,text=titulo,anchor="w",text_color=MUTED,font=ctk.CTkFont(size=12)).pack(fill="x",padx=12,pady=(7,0))
        self.valores[chave]=ctk.CTkLabel(card,text="—",anchor="w",justify="left",font=ctk.CTkFont(size=15 if compacto else 19,weight="bold"))
        self.valores[chave].pack(fill="x",padx=12,pady=(0,7))
        if chave == "exposicao":
            bar=ctk.CTkProgressBar(card,height=8,progress_color=("#B77722","#D6A254"))
            bar.pack(fill="x",padx=12,pady=(0,10))
            bar.set(0)
            self.barras[chave]=bar

    def limpar(self, texto):
        self.snapshot=None
        self.confirmar.configure(state="disabled")
        self.sinal.configure(text="AGUARDAR",text_color=MUTED)
        self.volume.configure(text="—")
        self.motivo.configure(text=texto)
        for label in self.valores.values(): label.configure(text="—")
        for bar in self.barras.values(): bar.set(0)

    def mudou(self, regime):
        self.geracao+=1
        self.limpar("Regime alterado. Aplique os parâmetros para confirmar.")
        if self.estado and self.estado.politica:
            try:
                self.estado.salvar(self.estado.politica,regime)
            except (OSError,ValueError) as exc:
                self.status.configure(text=f"Falha ao confirmar regime: {exc}")
                return
            self.status.configure(text=f"Regime confirmado: {regime} • revisão {len(self.estado.historico)}")
            self.atualizar()
        else:
            self.tabs.set("Parâmetros")

    def salvar(self):
        if self.estado is None: return
        try:
            dados={k:e.get() for k,e in self.entradas.items()}
            dados.update(politica=self.politica.get(),destino=self.destino.get(),caixa_externo=bool(self.externo.get()))
            self.estado.salvar(PoliticaRPCR.ler(dados),self.regime.get())
        except (ValueError,OSError) as exc:
            self.status.configure(text=str(exc))
            self.geracao+=1
            self.limpar("Configuração não aplicada.")
            return
        self.tabs.set("Decisão")
        self.atualizar()

    def atualizar(self):
        if not self.winfo_ismapped() or not self.estado or not self.estado.politica: return
        if self.regime.get()!=self.estado.regime: return
        self.geracao+=1
        g=self.geracao
        self.limpar("Atualizando diário e cotação…")
        p,r=self.estado.politica,self.estado.regime
        rev=len(self.estado.historico)
        def consultar():
            try:
                q,c,pm=carteira_rpcr(self.dm,self.engine,p.caixa_externo)
                px=self.precos.precos_para_avaliacao().get("BTC")
                if px is None: raise ValueError("Cotação BTC/USDT indisponível ou vencida.")
                entradas=dict(btc=q,caixa=c,preco=px,medio=pm)
                d=avaliar_rpcr(p,r,**entradas)
                self.tasks.post(lambda:self.publicar(g,rev,entradas,d))
            except Exception as exc:
                msg=str(exc)
                self.tasks.post(lambda:self.falha(g,msg))
        self.tasks.run(consultar)

    def falha(self,g,msg):
        if g==self.geracao:
            self.limpar("Indicação indisponível: "+msg)
            self.status.configure(text="Dados bloqueados",text_color=RED)

    def publicar(self,g,rev,e,d):
        if g!=self.geracao: return
        try:
            atual=self.precos.precos_para_avaliacao().get("BTC")
            if atual is None or str(atual)!=str(e["preco"]):
                raise ValueError("Cotação alterada durante o cálculo. Recalcule.")
            self.estado.registrar(rev,e,d)
        except (OSError,ValueError) as exc:
            self.falha(g,str(exc)); return
        self.snapshot=(rev,e,d)
        p=self.estado.politica
        self.status.configure(text=f"{self.estado.regime} • {p.politica} • revisão {rev} • cotação {fmt(e['preco'])} USDT",text_color=MUTED)
        valores=dict(patrimonio=fmt(d.patrimonio)+" USDT",exposicao=fmt(d.exposicao)+"%",
            btc=fmt(e["btc"],8),caixa=fmt(e["caixa"])+" USDT",compra=fmt(d.gatilho_compra),
            venda=fmt(d.gatilho_venda),equilibrio=fmt(d.equilibrio),
            faixa=f"{fmt(d.inferior,1)}% – {fmt(d.superior,1)}%",
            posicao=f"{fmt(d.btc_apos,8)} BTC\n{fmt(d.caixa_apos)} USDT • {fmt(d.exposicao_apos,1)}% BTC",
            resultado=f"Taxa {fmt(d.custo)} USDT\nP/L {fmt(d.resultado)} USDT")
        for k,v in valores.items(): self.valores[k].configure(text=v)
        self.barras["exposicao"].set(float(d.exposicao/100))
        titulo="VENDA DEFENSIVA" if d.defensiva else d.lado.upper()
        self.sinal.configure(text=titulo,text_color=GREEN if d.lado=="Comprar" else RED if d.lado in ("Vender","Bloqueado") else MUTED)
        self.volume.configure(text=f"{fmt(d.quantidade,8)} BTC  /  {fmt(d.bruto)} USDT")
        self.motivo.configure(text=d.motivo+f" Patrimônio após: {fmt(d.patrimonio_apos)} USDT.")
        self.confirmar.configure(state="normal" if d.defensiva else "disabled")

    def reconhecer(self):
        if not self.snapshot: return
        rev,e,d=self.snapshot
        if not d.defensiva: return
        if not messagebox.askyesno("Venda defensiva","Esta indicação realiza prejuízo. Reconhecer somente a indicação? Nenhuma ordem será enviada."): return
        try:
            if self.precos.precos_para_avaliacao().get("BTC")!=e["preco"]:
                raise ValueError("Cotação alterada.")
            if carteira_rpcr(self.dm,self.engine,self.estado.politica.caixa_externo)!=(e["btc"],e["caixa"],e["medio"]):
                raise ValueError("Diário alterado.")
            self.estado.registrar(rev,e,d,"reconhecimento_defensivo")
            self.confirmar.configure(state="disabled")
            self.status.configure(text="Indicação reconhecida; registre apenas a execução efetiva.")
        except (ValueError,OSError) as exc:
            self.falha(self.geracao,str(exc))
