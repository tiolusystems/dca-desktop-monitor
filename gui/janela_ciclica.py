"""Gestão por preço médio; sem seleção obrigatória de regimes."""
from dataclasses import asdict
from tkinter import Misc,messagebox
import customtkinter as ctk
from backend.estrategia_ciclica import PoliticaCiclica,dec
from backend.ciclo_estado import ler_estado,salvar_estado,base_atual,aplicar,calcular,reconciliar
from backend.ui_dispatch import UiDispatcher
from backend.gpo_gestao import indicadores,cenarios
from gui.janela_rpcr import fmt,MUTED,GREEN,RED,SURFACE,ACCENT
ABA="GPO · Gestão por Oscilação"

class JanelaCiclica(ctk.CTkScrollableFrame):
    def __init__(self,parent,dm,precos,engine):
        super().__init__(parent,fg_color="transparent")
        self.dm,self.precos,self.engine=dm,precos,engine;self.pasta=dm._store.diretorio
        self.tasks=UiDispatcher(self);self.geracao=0;self.snapshot=None
        self.grid_columnconfigure(0,weight=1)
        ctk.CTkLabel(self,text="GPO · Escadas por preço médio",font=ctk.CTkFont(size=21,weight="bold"),anchor="w").grid(row=0,column=0,sticky="ew",padx=12,pady=4)
        self.nota=ctk.CTkLabel(self,text="Sem previsão de fundos/topos. Confirme os saldos na Estratégia BTC.",anchor="w",wraplength=850,justify="left",text_color=MUTED)
        self.nota.grid(row=1,column=0,sticky="ew",padx=12)
        bar=ctk.CTkFrame(self,fg_color="transparent");bar.grid(row=2,column=0,sticky="ew",padx=8,pady=5);bar.grid_columnconfigure((0,1,2),weight=1)
        for i,(t,cmd) in enumerate((("Aplicar parâmetros",self.confirmar),("Recalcular",self.atualizar),("Reconciliar plano",self.reconciliar_plano))):
            ctk.CTkButton(bar,text=t,command=cmd,fg_color=ACCENT).grid(row=0,column=i,sticky="ew",padx=4)
        self.sinal=ctk.CTkLabel(self,text="SEM INDICAÇÃO",font=ctk.CTkFont(size=25,weight="bold"),anchor="w")
        self.sinal.grid(row=3,column=0,sticky="ew",padx=12)
        self.motivo=ctk.CTkLabel(self,text="",anchor="w",wraplength=850,justify="left");self.motivo.grid(row=4,column=0,sticky="ew",padx=12)
        cards=ctk.CTkFrame(self,fg_color=SURFACE);cards.grid(row=5,column=0,sticky="ew",padx=8,pady=5);cards.grid_columnconfigure((0,1,2),weight=1)
        self.labels={}
        for i,(k,t) in enumerate((("preco","Cotação BTC/USDT"),("pm","Preço médio atual"),("retorno","Retorno líquido sobre PM"),
            ("bruto","Valor indicado · USDT"),("qtd","Quantidade BTC"),("resultado","Lucro estimado USDT"),
            ("patrimonio","Patrimônio"),("caixa","Caixa USDT"),("btc","BTC operacional"),
            ("pm_apos","PM após operação"),("reserva","Reserva de caixa"),("taxa","Taxa estimada"),
            ("pm_compra","Âncora da compra"),("pm_venda","Âncora da venda"),("avanco","Avanço até alvo"),
            ("comprado","Compras acumuladas USDT"),("vendido","Vendas acumuladas BTC"),("caixa_base","Base dinâmica USDT"),("reserva_btc","Reserva BTC"),("btc_apos","BTC após indicação"),("caixa_apos","USDT após indicação"))):
            cell=ctk.CTkFrame(cards,fg_color="transparent");cell.grid(row=i//3,column=i%3,sticky="ew",padx=10,pady=3)
            ctk.CTkLabel(cell,text=t,text_color=MUTED,anchor="w").pack(fill="x")
            lab=ctk.CTkLabel(cell,text="—",font=ctk.CTkFont(size=17,weight="bold"),anchor="w");lab.pack(fill="x");self.labels[k]=lab
        ladd=ctk.CTkFrame(self,fg_color=SURFACE);ladd.grid(row=6,column=0,sticky="ew",padx=8,pady=5);ladd.grid_columnconfigure((0,1),weight=1)
        self.escadas=[]
        for col,t in enumerate(("COMPRAS · preço / % caixa acumulado","VENDAS · preço / % BTC acumulado")):
            ctk.CTkLabel(ladd,text=t,font=ctk.CTkFont(weight="bold")).grid(row=0,column=col,sticky="w",padx=8)
            lab=ctk.CTkLabel(ladd,text="—",justify="left",anchor="w");lab.grid(row=1,column=col,sticky="ew",padx=8,pady=4);self.escadas.append(lab)
        cfg=ctk.CTkFrame(self,fg_color=SURFACE);cfg.grid(row=9,column=0,sticky="ew",padx=8,pady=5);cfg.grid_columnconfigure((1,3),weight=1)
        ctk.CTkLabel(cfg,text="Parâmetros · escadas separadas por ; · valores experimentais").grid(row=0,column=0,columnspan=4,sticky="w",padx=8)
        rel=ctk.CTkFrame(self,fg_color=SURFACE);rel.grid(row=7,column=0,sticky="ew",padx=8,pady=5);rel.grid_columnconfigure((0,1,2),weight=1)
        ctk.CTkLabel(rel,text="Gestão patrimonial · desde a ativação · BTC e USDT",font=ctk.CTkFont(weight="bold")).grid(row=0,column=0,columnspan=3,sticky="w",padx=8)
        self.rel={}
        for i,(k,t) in enumerate((("realizado","Lucro realizado BTC"),("nao_realizado","Resultado não realizado BTC"),("taxas","Taxas BTC acumuladas"),("pm_inicial","PM inicial"),("reducao_pm","Redução do PM (%)"),("fluxo_externo","Fluxo líquido externo ao BTC"),("peso_btc","Exposição BTC (%)"),("peso_caixa","Exposição USDT (%)"),("passivo","Carteira passiva equivalente"),("excedente","Diferença vs. passivo"))):
            cell=ctk.CTkFrame(rel,fg_color="transparent");cell.grid(row=1+i//3,column=i%3,sticky="ew",padx=8)
            ctk.CTkLabel(cell,text=t,text_color=MUTED,anchor="w").pack(fill="x")
            lab=ctk.CTkLabel(cell,text="—",font=ctk.CTkFont(size=17,weight="bold"),anchor="w");lab.pack(fill="x");self.rel[k]=lab
        self.rel_nota=ctk.CTkLabel(rel,text="",text_color=MUTED,wraplength=830,justify="left",anchor="w");self.rel_nota.grid(row=5,column=0,columnspan=3,sticky="ew",padx=8)
        risk=ctk.CTkFrame(self,fg_color=SURFACE);risk.grid(row=8,column=0,sticky="ew",padx=8,pady=5);risk.grid_columnconfigure(0,weight=1)
        ctk.CTkLabel(risk,text="Simulador estático de patrimônio · sem novas ordens").grid(row=0,column=0,sticky="w",padx=8)
        self.risco=ctk.CTkLabel(risk,text="—",anchor="w",justify="left",wraplength=820);self.risco.grid(row=1,column=0,columnspan=2,sticky="ew",padx=8)
        self.preco_sim=ctk.CTkEntry(risk,placeholder_text="Cotação personalizada USDT");self.preco_sim.grid(row=2,column=0,sticky="ew",padx=8,pady=4)
        ctk.CTkButton(risk,text="Simular",command=self.simular).grid(row=2,column=1,padx=8,pady=4)
        self.sim_result=ctk.CTkLabel(risk,text="—",anchor="w");self.sim_result.grid(row=3,column=0,columnspan=2,sticky="ew",padx=8)
        p=PoliticaCiclica();self.param={}
        try:
            s=ler_estado(self.pasta)
            if s["historico"]:p=PoliticaCiclica.ler(s["historico"][-1]["politica"])
        except Exception as exc:self.nota.configure(text=str(exc))
        nomes=(("alvo","Alvo absoluto USDT"),("lucro_minimo","Lucro líquido mínimo (%)"),("quedas","Descontos da âncora (%)"),("compras","Compras acumuladas (%)"),("avancos","Avanço até alvo (%)"),("vendas","Vendas acumuladas (%)"),("altas_extras","Altas acima do alvo (2; %)"),("vendas_extras","Vendas extras (2; %)"),("taxa","Taxa (%)"),("reserva_pct","Reserva caixa (%)"),("reserva","Reserva USDT"),("btc_protegido","BTC protegido absoluto"),("btc_reserva_pct","Reserva BTC (%)"),("minimo","Ordem mínima USDT"),("minimo_pct","Mínimo (% patrim.)"),("maximo_pct","Teto (% patrim.)"))
        for i,(k,t) in enumerate(nomes):
            col=i%2*2;row=i//2+1
            ctk.CTkLabel(cfg,text=t).grid(row=row,column=col,sticky="w",padx=8)
            e=ctk.CTkEntry(cfg);e.grid(row=row,column=col+1,sticky="ew",padx=8,pady=3)
            v=getattr(p,k);e.insert(0,";".join(map(str,v)) if isinstance(v,tuple) else str(v));self.param[k]=e
        ctk.CTkLabel(self,text="Experimental. Execução manual; registre operações reais com taxas. Uma execução oposta rearma a outra escada, não a indicação. Parâmetros não zeram os acumulados. Não use sinais conflitantes do RPCR.",text_color=MUTED,wraplength=850,justify="left").grid(row=10,column=0,sticky="ew",padx=12,pady=5)
        Misc.bind(self,"<Map>",lambda _:self.atualizar(),add="+")
    def simular(self):
        try:
            if self.snapshot is None:raise ValueError("Calcule a carteira antes de simular.")
            d=self.snapshot;px,v=cenarios(d.btc,d.caixa,[self.preco_sim.get()])[0]
            self.sim_result.configure(text=f"BTC a {fmt(px)} → patrimônio {fmt(v)} USDT")
        except Exception as exc:self.sim_result.configure(text=str(exc))
    def invalidar(self):
        self.geracao+=1;self.snapshot=None;self.sinal.configure(text="SEM INDICAÇÃO",text_color=MUTED);self.motivo.configure(text="Calculando ou aguardando confirmação.")
        for lab in self.labels.values():lab.configure(text="—")
        for lab in self.escadas:lab.configure(text="—")
        for lab in self.rel.values():lab.configure(text="—")
        self.rel_nota.configure(text="");self.risco.configure(text="—");self.sim_result.configure(text="—")
    def falha(self,g,msg):
        if g!=self.geracao:return
        self.invalidar();self.sinal.configure(text="DADOS BLOQUEADOS",text_color=RED);self.motivo.configure(text=msg)
    def confirmar(self):
        try:
            p=PoliticaCiclica.ler({k:e.get() for k,e in self.param.items()})
            if not messagebox.askyesno("Confirmar parâmetros","Confirma alvo e escadas? A revisão não zera operações acumuladas. Os parâmetros são experimentais.",parent=self):return
            self.atualizar(politica=p)
        except Exception as exc:self.invalidar();self.falha(self.geracao,str(exc))
    def atualizar(self,politica=None):
        if not self.winfo_ismapped():return
        self.invalidar();g=self.geracao
        def job():
            try:
                s=ler_estado(self.pasta);cap,wallet=base_atual(self.dm,self.engine)
                px=self.precos.precos_para_avaliacao().get("BTC")
                if px is None:raise ValueError("Cotação BTC/USDT indisponível ou vencida.")
                novo=aplicar(s,politica,cap,wallet) if politica is not None else s
                novo,d=calcular(novo,cap,wallet,px)
                self.tasks.post(lambda:self.publicar(g,s,novo,cap,wallet,px,d))
            except Exception as exc:self.tasks.post(lambda msg=str(exc):self.falha(g,msg))
        self.tasks.run(job)
    def publicar(self,g,s,novo,cap,wallet,px,d):
        if g!=self.geracao:return
        try:
            if self.precos.precos_para_avaliacao().get("BTC")!=px or ler_estado(self.pasta)!=s or base_atual(self.dm,self.engine)!=(cap,wallet):raise ValueError("Dados mudaram. Recalcule.")
            if novo!=s:salvar_estado(self.pasta,novo)
            m=novo["historico"][-1];rel=indicadores(m["gestao"],px,wallet)
            for k,v in rel.items():self.rel[k].configure(text=fmt(v)+("%" if k in ("reducao_pm","peso_btc","peso_caixa") and v is not None else ""))
            self.rel_nota.configure(text=("Passivo: BTC inicial mantido + caixa inicial e fluxos líquidos externos; sem impostos." if m["gestao"]["validado"] else "Reconciliação sem trilha completa: lucro acumulado, taxas e comparação passiva indisponíveis."))
            self.risco.configure(text="   |   ".join(f"{fmt(p,0)} → {fmt(v,0)}" for p,v in cenarios(d.btc,d.caixa,[30000,50000,81000,100000,120000,150000,200000])))
            m=novo["historico"][-1];self.nota.configure(text=f"Revisão {m['revisao']} · {m['origem']['tipo']} · parâmetros vigentes; alvo {fmt(dec(m['politica']['alvo']))} USDT")
            vals=dict(preco=px,pm=d.pm,retorno=d.retorno,bruto=d.bruto,qtd=d.quantidade,resultado=d.resultado,patrimonio=d.patrimonio,caixa=d.caixa,btc=d.btc,pm_apos=d.pm_apos,reserva=d.reserva,taxa=d.taxa,pm_compra=d.pm_compra,pm_venda=d.pm_venda,avanco=d.avanco,comprado=d.comprado,vendido=d.vendido,caixa_base=d.caixa_base,reserva_btc=d.reserva_btc,btc_apos=d.btc_apos,caixa_apos=d.caixa_apos)
            for k,v in vals.items():
                self.labels[k].configure(text=fmt(v,8 if k in ("qtd","btc","vendido","reserva_btc","btc_apos") else 2)+("%" if k in ("retorno","avanco") and v is not None else ""))
            for lab,esc in zip(self.escadas,(d.escada_compra,d.escada_venda)):
                lab.configure(text="\n".join(f"{fmt(px)} USDT   →   {fmt(n,1)}%" for px,n in esc) or "Alvo inválido")
            self.snapshot=d
            self.sinal.configure(text=d.lado.upper(),text_color=GREEN if d.lado=="Comprar" else RED if d.lado=="Vender" else MUTED)
            self.motivo.configure(text=d.motivo)
        except Exception as exc:self.falha(g,str(exc))
    def reconciliar_plano(self):
        try:
            s=ler_estado(self.pasta)
            if not s["historico"]:raise ValueError("Inicie o plano antes de reconciliar.")
            m=s["historico"][-1]
        except Exception as exc:self.invalidar();self.falha(self.geracao,str(exc));return
        win=ctk.CTkToplevel(self);win.title("Reconciliar escadas");win.geometry("650x370");win.transient(self.winfo_toplevel());win.grab_set();win.grid_columnconfigure(1,weight=1)
        ctk.CTkLabel(win,text="Confirme os saldos no RPCR. Informe acumulados reais incluindo taxas.\nA reconciliação conserva as âncoras e não rearma limites.",justify="left").grid(row=0,column=0,columnspan=2,padx=12,pady=12)
        campos={}
        for i,(k,t,v) in enumerate((("comprado","Compras + taxas (USDT)",m["comprado"]),("vendido","Vendas acumuladas (BTC)",m["vendido"]),("evidencia","Referência do extrato","")),1):
            ctk.CTkLabel(win,text=t).grid(row=i,column=0,padx=12,pady=5,sticky="w")
            e=ctk.CTkEntry(win);e.insert(0,v);e.grid(row=i,column=1,padx=12,pady=5,sticky="ew");campos[k]=e
        check=ctk.CTkCheckBox(win,text="Conferi todas as execuções reais.");check.grid(row=4,column=0,columnspan=2,padx=12,pady=5)
        err=ctk.CTkLabel(win,text="",text_color=RED,wraplength=610);err.grid(row=5,column=0,columnspan=2,padx=12,pady=5)
        def salvar():
            try:
                if not check.get():raise ValueError("Confirme a conferência.")
                cap,wallet=base_atual(self.dm,self.engine);novo=reconciliar(s,cap,wallet,**{k:e.get() for k,e in campos.items()})
                if ler_estado(self.pasta)!=s or base_atual(self.dm,self.engine)!=(cap,wallet):raise ValueError("Base mudou.")
                salvar_estado(self.pasta,novo);win.grab_release();win.destroy();self.atualizar()
            except Exception as exc:err.configure(text=str(exc))
        ctk.CTkButton(win,text="Confirmar reconciliação",command=salvar).grid(row=6,column=0,columnspan=2,padx=12,pady=8,sticky="ew")
