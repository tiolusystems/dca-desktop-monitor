"""Central RPCR. Indicações informativas; não cria operações."""
from tkinter import Misc, messagebox
from datetime import datetime, timezone
from decimal import Decimal as D
import customtkinter as ctk
from backend.estrategia_rpcr import PoliticaRPCR, REGIMES, avaliar_rpcr, limites_indicativos
from backend.rpcr_estado import EstadoRPCR, carteira_rpcr
from backend.rpcr_marco import capturar, salvar_marco
from backend.ui_dispatch import UiDispatcher

ABA = "Estratégia BTC"
MUTED = ("#566574", "#A5B2C0")
GREEN = ("#14664C", "#75C6A7")
RED = ("#A32B35", "#F0A0A6")
SURFACE = ("#F5F7FA", "#202833")
BTC_COLOR = ("#A66B22", "#D6A254")
USDT_COLOR = ("#C3DDD3", "#365E54")
ACCENT = ("#31546F", "#365D7A")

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
        self.valores, self.barras = {}, {}
        cab=ctk.CTkFrame(self,fg_color="transparent")
        cab.grid(row=0,column=0,sticky="ew",padx=12,pady=(5,2))
        cab.grid_columnconfigure(0,weight=1)
        ctk.CTkLabel(cab,text="Estratégia BTC",font=ctk.CTkFont(size=24,weight="bold"),anchor="w").grid(row=0,column=0,sticky="w")
        ctk.CTkLabel(cab,text="RPCR 2.0 experimental · Execução manual",text_color=MUTED).grid(row=0,column=1,sticky="e")
        self.status=ctk.CTkLabel(cab,text=erro or "Selecione o regime e aplique os parâmetros.",text_color=MUTED,anchor="w",justify="left",wraplength=690)
        self.status.grid(row=1,column=0,columnspan=2,sticky="ew")
        ctk.CTkLabel(cab,text="Tendência informada",text_color=MUTED,anchor="w").grid(row=2,column=0,sticky="w")
        self.regime=ctk.CTkSegmentedButton(cab,values=list(REGIMES),command=self.mudou,height=34,selected_color=ACCENT,font=ctk.CTkFont(size=14,weight="bold"))
        self.regime.grid(row=3,column=0,columnspan=2,sticky="ew",pady=(0,3))
        self.btn_saldos=ctk.CTkButton(cab,text="Confirmar saldos",width=145,fg_color=ACCENT,command=self.confirmar_saldos)
        self.btn_saldos.grid(row=2,column=1,sticky="e",pady=3)
        self.regime.set(self.estado.regime if self.estado and self.estado.regime else "")
        self.tabs=ctk.CTkTabview(self,height=390,fg_color="transparent",segmented_button_selected_color=ACCENT)
        self.tabs.grid(row=1,column=0,sticky="ew",padx=8,pady=(0,5))
        painel=self.tabs.add("Decisão")
        config=self.tabs.add("Parâmetros")
        detalhes=self.tabs.add("Detalhes")
        painel.grid_columnconfigure(0,weight=1)
        ordem=self.secao(painel,0,"Decisão operacional")
        ordem.grid_columnconfigure((0,1),weight=1,uniform="ord")
        self.sinal=ctk.CTkLabel(ordem,text="SEM INDICAÇÃO",font=ctk.CTkFont(size=25,weight="bold"),anchor="w")
        self.sinal.grid(row=1,column=0,sticky="ew",padx=12)
        self.valor(ordem,"preco","Cotação atual · USDT/BTC",1,1,20)
        self.volume=ctk.CTkLabel(ordem,text="—",font=ctk.CTkFont(size=22,weight="bold"),anchor="w")
        self.volume.grid(row=2,column=0,columnspan=2,sticky="ew",padx=12)
        self.motivo=ctk.CTkLabel(ordem,text="Nenhuma indicação ativa.",anchor="w",justify="left",wraplength=690,text_color=MUTED)
        self.motivo.grid(row=3,column=0,columnspan=2,sticky="ew",padx=12)
        self.valor(ordem,"resultado","Resultado da venda · USDT",4,0,18)
        self.valor(ordem,"custo","Custo estimado · USDT",4,1,18)
        self.confirmar=ctk.CTkButton(ordem,text="Ciente do prejuízo",command=self.reconhecer,state="disabled",fg_color=ACCENT)
        self.confirmar.grid(row=5,column=0,columnspan=2,sticky="w",padx=12,pady=(0,6))
        self.confirmar.grid_remove()
        pxbox=self.secao(painel,1,"Preços condicionais de negociação · USDT/BTC")
        pxbox.grid_columnconfigure((0,1),weight=1,uniform="px")
        self.valor(pxbox,"compra","Compra · faixa estimada",1,0,19)
        self.valor(pxbox,"venda","Venda · faixa estimada",1,1,19)
        self.nota_precos=ctk.CTkLabel(pxbox,text="Estimativas, não ordens.",text_color=MUTED,anchor="w",justify="left",wraplength=690)
        self.nota_precos.grid(row=2,column=0,columnspan=2,sticky="ew",padx=12,pady=(0,4))
        wallet=self.secao(painel,2,"Carteira operacional")
        wallet.grid_columnconfigure((0,1,2),weight=1,uniform="wallet")
        for i,(k,t) in enumerate((("patrimonio","Patrimônio · USDT"),("caixa","Caixa livre · USDT"),("btc","BTC livre"))):
            self.valor(wallet,k,t,1,i,18)
        self.valor(wallet,"faixa","Faixa desejada em BTC",2,0,15)
        self.valor(wallet,"antes","Atual · BTC / USDT",2,1,15)
        self.valor(wallet,"depois","Projetado · BTC / USDT",2,2,15)
        for i,k in enumerate(("antes","depois"),1):
            bar=ctk.CTkProgressBar(wallet,height=10,progress_color=BTC_COLOR,fg_color=USDT_COLOR)
            bar.grid(row=3,column=i,sticky="ew",padx=12,pady=(0,7))
            bar.set(0)
            bar.grid_remove()
            self.barras[k]=bar
        rodape=ctk.CTkFrame(painel,fg_color="transparent")
        rodape.grid(row=3,column=0,sticky="ew",padx=5,pady=3)
        rodape.grid_columnconfigure(0,weight=1)
        self.detalhes=ctk.CTkLabel(rodape,text="BTC externo excluído. Execução manual.",text_color=MUTED,anchor="w",justify="left",wraplength=500)
        self.detalhes.grid(row=0,column=0,sticky="ew")
        ctk.CTkButton(rodape,text="Recalcular",width=110,fg_color=ACCENT,command=self.atualizar).grid(row=0,column=1,sticky="e")
        detalhes.grid_columnconfigure(0,weight=1)
        det=self.secao(detalhes,0,"Base de cálculo e auditoria")
        det.grid_columnconfigure((0,1),weight=1,uniform="det")
        for i,(k,t) in enumerate((("pm","Preço médio · USDT/BTC"),("equilibrio","Preço sem prejuízo · USDT/BTC"),
            ("teorico_compra","Fronteira de compra · USDT/BTC"),("teorico_venda","Fronteira de venda · USDT/BTC"),
            ("total_btc","BTC operacional total"),("total_caixa","USDT operacional total"),
            ("projetado_btc","BTC projetado"),("projetado_caixa","USDT projetado"),
            ("projetado_v","Patrimônio projetado · USDT"),("revisao","Revisão da política"),
            ("regime_data","Regime confirmado (UTC)"),("avaliacao_data","Avaliado (UTC)"))):
            self.valor(det,k,t,1+i//2,i%2,15)
        ctk.CTkLabel(detalhes,text="Fronteiras não são preços executáveis. Saldos livres descontam reservas, mas não comprovam saldo na corretora. Resultado antes de impostos.",text_color=MUTED,justify="left",wraplength=690,anchor="w").grid(row=1,column=0,sticky="ew",padx=12,pady=5)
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
        self.politica=ctk.CTkOptionMenu(op,values=["Defensiva","Conservadora","Livre"],command=self.explicar,fg_color=ACCENT,button_color=ACCENT)
        self.politica.set(p.politica)
        self.politica.grid(row=0,column=1,sticky="ew",padx=10,pady=6)
        ctk.CTkLabel(op,text="Destino do rebalanceamento").grid(row=2,column=0,sticky="w",padx=10,pady=6)
        self.destino=ctk.CTkOptionMenu(op,values=["Fronteira","Intermediário","Centro"],command=self.explicar,fg_color=ACCENT,button_color=ACCENT)
        self.destino.set(p.destino)
        self.destino.grid(row=2,column=1,sticky="ew",padx=10,pady=6)
        self.externo=ctk.CTkCheckBox(op,text="Incluir USDT externo declarado (exige disponibilidade real)")
        self.externo.grid(row=4,column=0,columnspan=2,sticky="w",padx=10,pady=8)
        self.explicacao=ctk.CTkLabel(op,text="",text_color=MUTED,anchor="w",wraplength=650,justify="left")
        self.explicacao.grid(row=1,column=0,columnspan=2,sticky="ew",padx=10)
        self.explicacao_destino=ctk.CTkLabel(op,text="",text_color=MUTED,anchor="w",wraplength=650,justify="left")
        self.explicacao_destino.grid(row=3,column=0,columnspan=2,sticky="ew",padx=10)
        self.explicar()
        if p.caixa_externo: self.externo.select()
        ctk.CTkLabel(config,text="BTC externo não é negociável. A política defensiva admite prejuízo apenas em Bear. Parâmetros experimentais.",wraplength=620,justify="left",text_color=MUTED).grid(row=2,column=0,columnspan=2,sticky="w",padx=8,pady=5)
        ctk.CTkButton(config,text="Aplicar parâmetros e regime",command=self.salvar).grid(row=3,column=0,columnspan=2,sticky="ew",padx=6,pady=8)
        Misc.bind(self,"<Map>",lambda _e:self.atualizar(),add="+")

    def secao(self,pai,row,titulo):
        frame=ctk.CTkFrame(pai,fg_color=SURFACE,corner_radius=7)
        frame.grid(row=row,column=0,sticky="ew",padx=4,pady=3)
        ctk.CTkLabel(frame,text=titulo,font=ctk.CTkFont(size=15,weight="bold"),anchor="w").grid(row=0,column=0,columnspan=3,sticky="ew",padx=12,pady=(5,0))
        return frame

    def valor(self,pai,chave,titulo,row,col,tamanho):
        cel=ctk.CTkFrame(pai,fg_color="transparent")
        cel.grid(row=row,column=col,sticky="nsew",padx=12,pady=(0,3))
        ctk.CTkLabel(cel,text=titulo,anchor="w",text_color=MUTED,font=ctk.CTkFont(size=12)).pack(fill="x")
        label=ctk.CTkLabel(cel,text="—",anchor="w",font=ctk.CTkFont(size=tamanho,weight="bold"))
        label.pack(fill="x")
        self.valores[chave]=label

    def explicar(self,*_):
        self.explicacao.configure(text={"Defensiva":"Admite prejuízo somente em Bear.","Conservadora":"Nunca vende com prejuízo, mesmo acima da faixa.","Livre":"Admite prejuízo em qualquer regime."}[self.politica.get()])
        self.explicacao_destino.configure(text={"Fronteira":"Ajuste mínimo para retornar à faixa.","Intermediário":"Ajuste até metade entre a fronteira e o alvo.","Centro":"Ajuste até a exposição-alvo."}[self.destino.get()])

    def limpar(self,texto):
        self.snapshot=None
        self.confirmar.configure(state="disabled")
        self.confirmar.grid_remove()
        self.sinal.configure(text="SEM INDICAÇÃO",text_color=MUTED)
        self.volume.configure(text="—")
        self.motivo.configure(text=texto)
        for label in self.valores.values(): label.configure(text="—",text_color=("#202833","#E5EDF3"))
        for bar in self.barras.values():
            bar.set(0)
            bar.grid_remove()
        self.nota_precos.configure(text="Aguardando cálculo.")
        self.detalhes.configure(text="Fonte operacional ainda não validada. Execução manual.")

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

    def confirmar_saldos(self):
        try:
            captura=capturar(self.dm)
        except Exception as exc:
            messagebox.showerror("Saldos operacionais",str(exc),parent=self)
            return
        janela=ctk.CTkToplevel(self)
        janela.title("Confirmar saldos operacionais RPCR")
        janela.geometry("660x540")
        janela.minsize(640,520)
        janela.transient(self.winfo_toplevel())
        janela.grab_set()
        janela.grid_columnconfigure(1,weight=1)
        ctk.CTkLabel(janela,text="Marco operacional · BTC / USDT",font=ctk.CTkFont(size=21,weight="bold")).grid(row=0,column=0,columnspan=2,sticky="w",padx=16,pady=10)
        aviso=("Confira a posição atual na corretora. Inclua somente BTC e USDT negociáveis; "
               "exclua autocustódia, valores bloqueados e caixa não destinado à estratégia. "
               "O marco substitui apenas a base RPCR; todos os lançamentos já existentes "
               "serão considerados incluídos nos saldos. Registre depois apenas operações das contas conciliadas neste marco.")
        ctk.CTkLabel(janela,text=aviso,wraplength=615,justify="left",anchor="w").grid(row=1,column=0,columnspan=2,sticky="ew",padx=16,pady=5)
        campos={}
        janela.campos_marco=campos
        for i,(k,t) in enumerate((("btc","BTC disponível"),("usdt","USDT disponível"),("pm","Preço médio · USDT/BTC"),("custodia","Corretora / conta"),("evidencia","Referência do extrato / custo")),2):
            ctk.CTkLabel(janela,text=t,anchor="w").grid(row=i,column=0,sticky="w",padx=16,pady=5)
            campo=ctk.CTkEntry(janela)
            campo.grid(row=i,column=1,sticky="ew",padx=16,pady=5)
            campos[k]=campo
        ctk.CTkLabel(janela,text="Preço médio obrigatório se houver BTC; deixe vazio se BTC = 0.",text_color=MUTED,anchor="w",wraplength=610).grid(row=7,column=0,columnspan=2,sticky="ew",padx=16)
        aceite=ctk.CTkCheckBox(janela,text="Conferi os valores e todas as operações até agora.")
        janela.aceite_marco=aceite
        aceite.grid(row=8,column=0,columnspan=2,sticky="w",padx=16,pady=12)
        erro=ctk.CTkLabel(janela,text="",text_color=RED,wraplength=610,justify="left")
        erro.grid(row=9,column=0,columnspan=2,sticky="ew",padx=16)
        def gravar():
            if not aceite.get():
                erro.configure(text="Confirme a conferência dos saldos.")
                return
            try:
                salvar_marco(self.dm,**{k:v.get() for k,v in campos.items()},captura_confirmada=captura)
            except Exception as exc:
                erro.configure(text=str(exc))
                return
            janela.grab_release()
            janela.destroy()
            self.tabs.set("Decisão")
            self.geracao+=1
            self.limpar("Marco confirmado. Aplique o regime e desative USDT externo, se necessário.")
            self.status.configure(text="Marco operacional confirmado.",text_color=MUTED)
            self.atualizar()
        janela.btn_marco=ctk.CTkButton(janela,text="Confirmar marco",command=gravar,fg_color=ACCENT)
        janela.btn_marco.grid(row=10,column=0,columnspan=2,sticky="ew",padx=16,pady=8)
        return janela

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
                q,c,pm,origem=carteira_rpcr(self.dm,self.engine,p.caixa_externo,com_origem=True)
                px=self.precos.precos_para_avaliacao().get("BTC")
                if px is None: raise ValueError("Cotação BTC/USDT indisponível ou vencida.")
                entradas=dict(btc=q,caixa=c,preco=px,medio=pm)
                d=avaliar_rpcr(p,r,**entradas)
                entradas["origem"]=origem
                self.tasks.post(lambda:self.publicar(g,rev,entradas,d))
            except Exception as exc:
                msg=str(exc)
                self.tasks.post(lambda:self.falha(g,msg))
        self.tasks.run(consultar)

    def falha(self,g,msg):
        if g==self.geracao:
            self.limpar("Indicação indisponível: "+msg)
            self.sinal.configure(text="DADOS BLOQUEADOS",text_color=RED)
            self.status.configure(text="Dados bloqueados",text_color=RED)

    def publicar(self,g,rev,e,d):
        if g!=self.geracao: return
        try:
            atual=self.precos.precos_para_avaliacao().get("BTC")
            if atual is None or str(atual)!=str(e["preco"]):
                raise ValueError("Cotação alterada durante o cálculo. Recalcule.")
            if carteira_rpcr(self.dm,self.engine,self.estado.politica.caixa_externo,com_origem=True)!=(e["btc"],e["caixa"],e["medio"],e["origem"]):
                raise ValueError("Base operacional alterada durante o cálculo. Recalcule.")
            self.estado.registrar(rev,e,d)
        except (OSError,ValueError,ArithmeticError) as exc:
            self.falha(g,str(exc)); return
        self.snapshot=(rev,e,d)
        p=self.estado.politica
        agora=datetime.now(timezone.utc).strftime("%d/%m/%Y %H:%M:%S")
        regime_data=datetime.fromisoformat(self.estado.historico[-1]["utc"]).astimezone(timezone.utc).strftime("%d/%m/%Y %H:%M")
        self.status.configure(text=f"{p.politica} · Regime: {regime_data} UTC · Avaliação: {agora} UTC",text_color=MUTED)
        limites=limites_indicativos(p,self.estado.regime,btc=e["btc"],caixa=e["caixa"],medio=e["medio"])
        def faixa_preco(intervalo):
            if intervalo is None: return "Indisponível"
            lo,hi=intervalo
            if hi is None: return f"≥ {fmt(lo)}" if lo else "Sem teto"
            if not lo: return f"≤ {fmt(hi)}"
            return f"{fmt(lo)} – {fmt(hi)}"
        valores=dict(preco=fmt(e["preco"]),patrimonio=fmt(d.patrimonio),
            btc=fmt(max(D(0),D(str(e["btc"]))-p.btc_protegido),8),
            caixa=fmt(max(D(0),D(str(e["caixa"]))-p.reserva)),
            compra=faixa_preco(limites[0]),venda=faixa_preco(limites[1]),
            equilibrio=fmt(d.equilibrio),pm=fmt(e["medio"]),
            teorico_compra=fmt(d.gatilho_compra),teorico_venda=fmt(d.gatilho_venda),
            faixa=f"{fmt(d.inferior,1)}% – {fmt(d.superior,1)}%",
            total_btc=fmt(e["btc"],8),total_caixa=fmt(e["caixa"]),
            projetado_btc=fmt(d.btc_apos,8),projetado_caixa=fmt(d.caixa_apos),
            projetado_v=fmt(d.patrimonio_apos),revisao=str(rev),
            regime_data=regime_data,avaliacao_data=agora,
            custo=fmt(d.custo),resultado=fmt(d.resultado),
            antes=f"{fmt(d.exposicao,1)}% / {fmt(100-d.exposicao,1)}%",
            depois=f"{fmt(d.exposicao_apos,1)}% / {fmt(100-d.exposicao_apos,1)}%")
        for k,v in valores.items(): self.valores[k].configure(text=v)
        self.valores["resultado"].configure(text_color=RED if d.resultado is not None and d.resultado<0 else GREEN if d.resultado is not None and d.resultado>0 else ("#202833","#E5EDF3"))
        for k,valor in (("antes",d.exposicao),("depois",d.exposicao_apos)):
            self.barras[k].set(float(valor/100))
            self.barras[k].grid()
        titulo="VENDA DEFENSIVA" if d.defensiva else d.lado.upper()
        self.sinal.configure(text=titulo,text_color=GREEN if d.lado=="Comprar" else RED if d.defensiva or d.lado=="Bloqueado" else ("#202833","#E5EDF3"))
        self.volume.configure(text=f"{fmt(d.bruto)} USDT  •  {fmt(d.quantidade,8)} BTC" if d.quantidade else "Sem ordem indicada")
        self.motivo.configure(text=d.motivo)
        self.nota_precos.configure(text="Saldos e regime atuais; custos e limites incluídos. Arredondamento pode alterar a fronteira.")
        origem=e["origem"]
        self.detalhes.configure(text=(f"Marco declarado #{origem['revisao']} · {origem['custodia']} · {origem['utc']} · Execução manual."
            if origem["tipo"]=="marco_declarado" else "Diário operacional · BTC externo excluído. USDT externo "+("incluído por opção." if p.caixa_externo else "excluído.")+" Execução manual."))
        self.confirmar.configure(state="normal" if d.defensiva else "disabled")
        if d.defensiva: self.confirmar.grid()
        else: self.confirmar.grid_remove()

    def reconhecer(self):
        if not self.snapshot: return
        rev,e,d=self.snapshot
        if not d.defensiva: return
        if not messagebox.askyesno("Venda defensiva","Esta indicação realiza prejuízo. Reconhecer somente a indicação? Nenhuma ordem será enviada."): return
        try:
            if self.precos.precos_para_avaliacao().get("BTC")!=e["preco"]:
                raise ValueError("Cotação alterada.")
            if carteira_rpcr(self.dm,self.engine,self.estado.politica.caixa_externo,com_origem=True)!=(e["btc"],e["caixa"],e["medio"],e["origem"]):
                raise ValueError("Diário alterado.")
            self.estado.registrar(rev,e,d,"reconhecimento_defensivo")
            self.confirmar.configure(state="disabled")
            self.status.configure(text="Indicação reconhecida; registre apenas a execução efetiva.")
        except (ValueError,OSError) as exc:
            self.falha(self.geracao,str(exc))
