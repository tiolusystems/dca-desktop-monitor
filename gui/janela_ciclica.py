"""Painel cíclico independente, com fontes e limites visíveis."""
from dataclasses import asdict
from tkinter import Misc, messagebox
import customtkinter as ctk
from backend.estrategia_ciclica import PoliticaCiclica, FASES, dec
from backend.ciclo_estado import ler_estado,salvar_estado,base_atual,transicao,calcular,registrar_avanco,reconciliar
from backend.ui_dispatch import UiDispatcher
from gui.janela_rpcr import fmt, MUTED, GREEN, RED, SURFACE, ACCENT

ABA="Gestão Cíclica"

class JanelaCiclica(ctk.CTkScrollableFrame):
    def __init__(self,parent,dm,precos,engine):
        super().__init__(parent,fg_color="transparent")
        self.dm,self.precos,self.engine=dm,precos,engine
        self.pasta=dm._store.diretorio
        self.tasks=UiDispatcher(self);self.geracao=0
        self.grid_columnconfigure(0,weight=1)
        self.snapshot=None
        self.referencias_editadas=False
        self.status=ctk.CTkLabel(self,text="Gestão Cíclica · experimental · execução manual",font=ctk.CTkFont(size=21,weight="bold"),anchor="w")
        self.status.grid(row=0,column=0,sticky="ew",padx=12,pady=4)
        self.nota=ctk.CTkLabel(self,text="Confirme a carteira na Estratégia BTC. Máximas e fase informadas pelo operador.",anchor="w",wraplength=850,justify="left",text_color=MUTED)
        self.nota.grid(row=1,column=0,sticky="ew",padx=12)
        f=ctk.CTkFrame(self,fg_color=SURFACE);f.grid(row=2,column=0,sticky="ew",padx=8,pady=5);f.grid_columnconfigure((0,1,2),weight=1)
        self.fase=ctk.CTkSegmentedButton(f,values=list(FASES),command=lambda _:self.invalidar())
        self.fase.grid(row=0,column=0,columnspan=3,sticky="ew",padx=8,pady=5)
        self.campos={}
        for i,(k,label) in enumerate((("max365","Máxima 365 dias · USDT/BTC"),("max_bull","Máxima do Bull · USDT/BTC"))):
            ctk.CTkLabel(f,text=label).grid(row=1,column=i,sticky="w",padx=8)
            e=ctk.CTkEntry(f);e.grid(row=2,column=i,sticky="ew",padx=8,pady=4);self.campos[k]=e
            e.bind("<KeyRelease>",lambda _:self.editar_referencias())
        ctk.CTkButton(f,text="Confirmar fase",command=self.confirmar,fg_color=ACCENT).grid(row=1,column=2,sticky="ew",padx=8,pady=3)
        ctk.CTkButton(f,text="Confirmar máximas / recalcular",command=self.confirmar_referencias,fg_color=ACCENT).grid(row=2,column=2,sticky="ew",padx=8,pady=3)
        ctk.CTkButton(f,text="Reconciliar ciclo",command=self.reconciliar_ciclo,fg_color=ACCENT).grid(row=3,column=2,sticky="ew",padx=8,pady=3)
        self.sinal=ctk.CTkLabel(self,text="SEM INDICAÇÃO",font=ctk.CTkFont(size=25,weight="bold"),anchor="w")
        self.sinal.grid(row=3,column=0,sticky="ew",padx=12)
        self.motivo=ctk.CTkLabel(self,text="",anchor="w",wraplength=850,justify="left");self.motivo.grid(row=4,column=0,sticky="ew",padx=12)
        cards=ctk.CTkFrame(self,fg_color=SURFACE);cards.grid(row=5,column=0,sticky="ew",padx=8,pady=5);cards.grid_columnconfigure((0,1,2),weight=1)
        self.labels={}
        for i,(k,t) in enumerate((("preco","Cotação BTC/USDT"),("bruto","Valor indicado · USDT"),("qtd","Quantidade BTC"),
                ("patrimonio","Patrimônio operacional"),("caixa","Caixa USDT"),("btc","BTC operacional"),
                ("pm","Preço médio BTC"),("queda","Queda 365 dias"),("recuo","Recuo do Bull"),
                ("ganho","Ganho na máxima Bull"),("nivel","Limite da escada"),("executado","Executado na fase"),
                ("limite","Limite acumulado"),("reserva","Reserva de caixa"),("proximo","Próximo nível de preço"),
                ("taxa","Taxa estimada"),("resultado","Resultado estimado de venda"))):
            cell=ctk.CTkFrame(cards,fg_color="transparent");cell.grid(row=i//3,column=i%3,sticky="ew",padx=10,pady=3)
            ctk.CTkLabel(cell,text=t,text_color=MUTED,anchor="w").pack(fill="x")
            lab=ctk.CTkLabel(cell,text="—",font=ctk.CTkFont(size=17,weight="bold"),anchor="w");lab.pack(fill="x")
            self.labels[k]=lab
        cfg=ctk.CTkFrame(self,fg_color=SURFACE);cfg.grid(row=6,column=0,sticky="ew",padx=8,pady=5);cfg.grid_columnconfigure((1,3),weight=1)
        ctk.CTkLabel(cfg,text="Parâmetros para o próximo ciclo · escadas cumulativas (;)").grid(row=0,column=0,columnspan=4,sticky="w",padx=8)
        self.param={}
        p=PoliticaCiclica()
        try:
            s=ler_estado(self.pasta)
            if s["historico"]:
                m=s["historico"][-1];p=PoliticaCiclica.ler(m["politica"])
                self.fase.set(m["fase"]);self.campos["max365"].insert(0,m["max365"])
                if m["max_bull"] is not None:self.campos["max_bull"].insert(0,m["max_bull"])
        except Exception as exc:self.nota.configure(text=str(exc))
        nomes=(("quedas","Quedas (%)"),("compras","Compras (%)"),("recuos","Recuos Bull (%)"),("vendas","Vendas (%)"),("ganhos","Ganhos mínimos (%)"),("taxa","Taxa (%)"),("reserva","Reserva USDT"),("reserva_pct","Reserva (%)"),("btc_protegido","BTC protegido"),("minimo","Ordem mínima USDT"),("minimo_pct","Mínimo (% patrim.)"),("maximo_pct","Teto (% patrim.)"))
        for i,(k,t) in enumerate(nomes):
            col=(i%2)*2;row=i//2+1
            ctk.CTkLabel(cfg,text=t).grid(row=row,column=col,sticky="w",padx=8)
            e=ctk.CTkEntry(cfg);e.grid(row=row,column=col+1,sticky="ew",padx=8,pady=3)
            v=getattr(p,k);e.insert(0,";".join(map(str,v)) if isinstance(v,tuple) else str(v));self.param[k]=e
        ctk.CTkLabel(self,text="Não envia ordens. Registre somente execuções reais no diário. Parâmetros congelados até novo ciclo; confirme máximas na sua fonte. Não é previsão nem garantia de lucro.",text_color=MUTED,wraplength=850,justify="left").grid(row=7,column=0,sticky="ew",padx=12,pady=5)
        Misc.bind(self,"<Map>",lambda _:self.atualizar(),add="+")
    def editar_referencias(self):
        self.referencias_editadas=True
        self.invalidar()

    def confirmar_referencias(self):
        self.atualizar(confirmar_ref=True)

    def reconciliar_ciclo(self):
        try:
            s=ler_estado(self.pasta)
            if not s["historico"]:raise ValueError("Nenhum ciclo ativo.")
            m=s["historico"][-1]
            if self.fase.get()!=m["fase"]:raise ValueError("Selecione a fase ativa antes de reconciliar.")
        except Exception as exc:self.invalidar();self.falha(self.geracao,str(exc));return
        dialog=ctk.CTkToplevel(self);dialog.title("Reconciliação do ciclo")
        dialog.geometry("650x360");dialog.transient(self.winfo_toplevel());dialog.grab_set()
        dialog.grid_columnconfigure(1,weight=1)
        ctk.CTkLabel(dialog,text="Confirme a carteira na Estratégia BTC antes de reconciliar.\nInforme totais acumulados reais, incluindo operações ainda não registradas.\nOs limites do ciclo NÃO são reiniciados.",justify="left",wraplength=615).grid(row=0,column=0,columnspan=2,padx=12,pady=12,sticky="ew")
        campos={}
        for i,(k,t,val) in enumerate((("comprado","Compras BTC + taxas (USDT)",m["comprado_base"]),("vendido","BTC vendido acumulado",m["vendido_base"]),("evidencia","Referência do extrato","")),1):
            ctk.CTkLabel(dialog,text=t).grid(row=i,column=0,padx=12,pady=5,sticky="w")
            e=ctk.CTkEntry(dialog);e.insert(0,val);e.grid(row=i,column=1,padx=12,pady=5,sticky="ew");campos[k]=e
        aceite=ctk.CTkCheckBox(dialog,text="Conferi todos os movimentos e totais reais.")
        aceite.grid(row=4,column=0,columnspan=2,padx=12,pady=8,sticky="w")
        erro=ctk.CTkLabel(dialog,text="",wraplength=610,text_color=RED)
        erro.grid(row=5,column=0,columnspan=2,padx=12,sticky="ew")
        def salvar():
            try:
                if not aceite.get():raise ValueError("Confirme a conferência.")
                cap,wallet=base_atual(self.dm,self.engine)
                novo=reconciliar(s,cap,wallet,**{k:e.get() for k,e in campos.items()})
                if ler_estado(self.pasta)!=s or base_atual(self.dm,self.engine)!=(cap,wallet):raise ValueError("Base mudou; reabra a conferência.")
                salvar_estado(self.pasta,novo);dialog.grab_release();dialog.destroy();self.atualizar()
            except Exception as exc:erro.configure(text=str(exc))
        ctk.CTkButton(dialog,text="Confirmar reconciliação",command=salvar).grid(row=6,column=0,columnspan=2,padx=12,pady=8,sticky="ew")

    def invalidar(self):
        self.geracao+=1;self.snapshot=None
        self.sinal.configure(text="SEM INDICAÇÃO",text_color=MUTED)
        self.motivo.configure(text="Confirme a fase ou recalcule.")
        for lab in self.labels.values():lab.configure(text="—")
    def falha(self,g,msg):
        if g!=self.geracao:return
        self.sinal.configure(text="DADOS BLOQUEADOS",text_color=RED);self.motivo.configure(text=msg)
    def confirmar(self):
        try:
            fase=self.fase.get()
            p=PoliticaCiclica.ler({k:e.get() for k,e in self.param.items()})
            a=self.campos["max365"].get();b=self.campos["max_bull"].get()
            s=ler_estado(self.pasta)
            if s["historico"] and fase==s["historico"][-1]["fase"]:raise ValueError("Fase já ativa. Use Recalcular.")
            if not messagebox.askyesno("Confirmar fase","Confirma a fase, as referências e a carteira atual? Um novo Bear após Bull abre novo orçamento. Não repita ciclos artificialmente.",parent=self):return
            self.invalidar();g=self.geracao
            def job():
                try:
                    captura,carteira=base_atual(self.dm,self.engine);px=self.precos.precos_para_avaliacao().get("BTC")
                    if px is None:raise ValueError("Cotação indisponível ou vencida.")
                    novo=transicao(s,fase=fase,politica=p,max365=a,max_bull=b,captura=captura,carteira=carteira,preco=px)
                    self.tasks.post(lambda:self.gravar_fase(g,s,novo,captura,carteira))
                except Exception as exc:self.tasks.post(lambda msg=str(exc):self.falha(g,msg))
            self.tasks.run(job)
        except Exception as exc:self.invalidar();self.falha(self.geracao,str(exc))
    def gravar_fase(self,g,anterior,novo,captura,carteira):
        if g!=self.geracao:return
        try:
            if ler_estado(self.pasta)!=anterior or base_atual(self.dm,self.engine)!=(captura,carteira):raise ValueError("Base mudou. Confirme novamente.")
            salvar_estado(self.pasta,novo);self.referencias_editadas=False;self.atualizar()
        except Exception as exc:self.falha(g,str(exc))
    def atualizar(self,confirmar_ref=False):
        if not self.winfo_ismapped():return
        if self.referencias_editadas and not confirmar_ref:return
        self.invalidar();g=self.geracao
        fase=self.fase.get();a=self.campos["max365"].get();b=self.campos["max_bull"].get()
        def job():
            try:
                s=ler_estado(self.pasta)
                if not s["historico"] or s["historico"][-1]["fase"]!=fase:raise ValueError("Confirme a fase antes de calcular.")
                captura,carteira=base_atual(self.dm,self.engine);px=self.precos.precos_para_avaliacao().get("BTC")
                if px is None:raise ValueError("Cotação BTC/USDT indisponível ou vencida.")
                d,m365,mb=calcular(s,captura,carteira,px,max365=(a or None) if confirmar_ref else None,max_bull=(b or None) if confirmar_ref else None)
                self.tasks.post(lambda:self.publicar(g,s,captura,carteira,px,d,m365,mb))
            except Exception as exc:self.tasks.post(lambda msg=str(exc):self.falha(g,msg))
        self.tasks.run(job)
    def publicar(self,g,s,captura,carteira,px,d,m365,mb):
        if g!=self.geracao:return
        try:
            if self.precos.precos_para_avaliacao().get("BTC")!=px or ler_estado(self.pasta)!=s or base_atual(self.dm,self.engine)!=(captura,carteira):raise ValueError("Base mudou durante cálculo. Recalcule.")
            m=s["historico"][-1]
            novo=registrar_avanco(s,captura,carteira,m365,mb)
            if novo!=s:salvar_estado(self.pasta,novo)
            self.referencias_editadas=False
            for k,v in (("max365",m365),("max_bull",mb)):
                if v is not None:self.campos[k].delete(0,"end");self.campos[k].insert(0,str(v))
            self.snapshot=d
            self.sinal.configure(text=d.lado.upper(),text_color=GREEN if d.lado=="Comprar" else RED if d.lado=="Vender" else MUTED)
            self.motivo.configure(text=d.motivo)
            self.nota.configure(text=f"Fase: {m['fase']} · base: {m['origem']['tipo']} · orçamento congelado · revise máximas diariamente")
            unidade=" BTC" if m["fase"]=="Bull" else " USDT"
            casas=8 if unidade==" BTC" else 2
            vals=dict(preco=fmt(px),bruto=fmt(d.bruto),qtd=fmt(d.quantidade,8),patrimonio=fmt(d.patrimonio),
                caixa=fmt(d.caixa),btc=fmt(d.btc,8),pm=fmt(d.pm),queda=fmt(d.queda)+"%",
                recuo=fmt(d.recuo)+("%" if d.recuo is not None else ""),ganho=fmt(d.ganho_max)+("%" if d.ganho_max is not None else ""),
                nivel=fmt(d.nivel)+"%",executado=fmt(d.executado,casas)+unidade,limite=fmt(d.limite,casas)+unidade,
                reserva=fmt(d.reserva),proximo=fmt(d.proximo),taxa=fmt(d.taxa),resultado=fmt(d.resultado))
            for k,v in vals.items():self.labels[k].configure(text=v)
        except Exception as exc:self.falha(g,str(exc))
