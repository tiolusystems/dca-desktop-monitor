"""Estado de escadas PM: contabiliza execuções reais, não indicações."""
from dataclasses import asdict
from datetime import datetime,timezone
from pathlib import Path
from decimal import Decimal as D
import json
from backend.estrategia_monitor import gravar_json
from backend.estrategia_ciclica import PoliticaCiclica,dec,avaliar
from backend.rpcr_estado import carteira_rpcr,serializar
from backend.rpcr_marco import capturar,hash_dados,DATA
from backend.operation_integrity import validar_campos
from backend.trading_fees import taxa_da_operacao,taxa_informada
from backend import gpo_gestao

ARQUIVO_CICLO="estrategia-ciclica-v1.json"
FORMATO="PM-ESCADAS-1"; Z=D(0)

def ler_estado(pasta):
    path=Path(pasta)/ARQUIVO_CICLO
    if path.is_symlink():raise ValueError("Arquivo de estratégia inválido.")
    try:s=json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:return {"formato":FORMATO,"historico":[]}
    if not isinstance(s,dict) or s.get("formato")!=FORMATO or not isinstance(s.get("historico"),list):
        raise ValueError("Arquivo de estratégia incompatível.")
    for i,m in enumerate(s["historico"],1):
        if m["revisao"]!=i:raise ValueError("Revisão inválida.")
        PoliticaCiclica.ler(m["politica"])
        gpo_gestao.validar(m["gestao"])
        if min(dec(m["pm_compra"]),dec(m["pm_venda"]))<=Z or min(dec(m["comprado"]),dec(m["vendido"]))<Z:
            raise ValueError("Âncoras ou execuções inválidas.")
        if type(m["n"]) is not int or m["n"]<0 or not isinstance(m["origem"],dict):raise ValueError("Base inválida.")
        for k in ("hash","outros"):
            if len(m[k])!=64 or any(ch not in "0123456789abcdef" for ch in m[k]):raise ValueError("Hash inválido.")
        datetime.strptime(m["data_local"],DATA)
        if datetime.fromisoformat(m["utc"]).tzinfo is None:raise ValueError("Data inválida.")
    return s

def salvar_estado(pasta,s):
    gravar_json(Path(pasta)/ARQUIVO_CICLO,serializar(s))

def base_atual(dm,engine):
    a=capturar(dm)
    q,c,pm,origem=carteira_rpcr(dm,engine,com_origem=True)
    if capturar(dm)!=a:raise ValueError("Diário alterado durante leitura.")
    return a,(dec(q),dec(c),None if pm is None else dec(pm),origem)

def carteira_valida(carteira):
    q,c,pm,_=carteira
    if min(q,c)<Z or (q and (pm is None or pm<=Z)):raise ValueError("Carteira não conciliada.")
    return q,c,pm

def anexar(s,m,captura,carteira,evento,*,corte=None):
    ops,outros=captura
    now=datetime.now().astimezone()
    if any(op["Data"]>now.strftime(DATA) for op in ops):raise ValueError("Diário com operação futura.")
    item=dict(m,revisao=len(s["historico"])+1,n=len(ops),hash=hash_dados(ops),outros=outros,
        origem=carteira[3],data_local=corte or now.strftime(DATA),utc=now.astimezone(timezone.utc).isoformat(),evento=evento)
    return {"formato":FORMATO,"historico":s["historico"]+[serializar(item)]}

def inicializar(s,p,captura,carteira):
    if s["historico"]:raise ValueError("Plano já iniciado; não reinicie limites.")
    q,c,pm=carteira_valida(carteira)
    if not q or pm is None:raise ValueError("Para iniciar, confirme posição BTC com preço médio documentado.")
    p=PoliticaCiclica.ler(asdict(p))
    if p.alvo<=pm*(1+p.lucro_minimo/D(100))/(1-p.taxa/D(100)):raise ValueError("Alvo deve superar PM e lucro mínimo líquido.")
    return anexar(s,dict(politica=asdict(p),pm_compra=pm,pm_venda=pm,comprado=Z,vendido=Z,gestao=gpo_gestao.iniciar(carteira)),captura,carteira,"inicio")

def novos(m,captura,origem,*,reconciliar=False):
    ops,outros=captura;n=m["n"]
    if not reconciliar and (outros!=m["outros"] or origem!=m["origem"]):
        raise ValueError("Carteira/custódia mudou. Reconcile o plano sem zerar limites.")
    if len(ops)<n or hash_dados(ops[:n])!=m["hash"]:
        if reconciliar:return None
        raise ValueError("Diário já confirmado mudou. Reconcile o plano.")
    b=v=Z;direcoes=set()
    for i,op in enumerate(ops[n:],n+1):
        validar_campos(op,i)
        if not reconciliar and not m["data_local"]<op["Data"]<=datetime.now().strftime(DATA):
            raise ValueError("Lançamento retroativo, simultâneo ou futuro. Reconcile.")
        if op["Moeda"]!="BTC":continue
        if not taxa_informada(op):raise ValueError("Informe a taxa efetiva BTC, inclusive zero.")
        if op["Operacao"]=="compra":
            b+=dec(op["Valor_USDT"])+taxa_da_operacao(op);direcoes.add("compra")
        else:v+=dec(op["Quantidade"]);direcoes.add("venda")
    return b,v,direcoes

def atualizar(s,captura,carteira):
    if not s["historico"]:raise ValueError("Confirme o plano inicial.")
    q,c,pm=carteira_valida(carteira)
    m=s["historico"][-1];ops,_=captura
    b,v,dirs=novos(m,captura,carteira[3])
    if len(dirs)>1:raise ValueError("Compras e vendas desde a última conferência. Reconcile os acumulados antes de nova indicação.")
    if len(ops)==m["n"]:
        g=m["gestao"]
        if (q,c,pm)!=(dec(g["btc_ultimo"]),dec(g["caixa_ultimo"]),None if g["pm_ultimo"] is None else dec(g["pm_ultimo"])):
            raise ValueError("Saldos mudaram sem registro. Reconcile o plano.")
        return s
    novo=dict(m,comprado=dec(m["comprado"])+b,vendido=dec(m["vendido"])+v,
              gestao=gpo_gestao.avancar(m["gestao"],ops[m["n"]:],carteira))
    # Only an actual opposite execution rearms that ladder.
    if dirs=={"compra"}:
        novo.update(pm_venda=pm,vendido=Z)
    elif dirs=={"venda"}:
        novo.update(pm_compra=pm if pm is not None else dec(m["pm_venda"]),comprado=Z)
    corte=max([m["data_local"]]+[op["Data"] for op in ops[m["n"]:]])
    return anexar(s,novo,captura,carteira,"execucao_observada",corte=corte)

def aplicar(s,p,captura,carteira):
    p=PoliticaCiclica.ler(asdict(p))
    if not s["historico"]:return inicializar(s,p,captura,carteira)
    s=atualizar(s,captura,carteira);m=s["historico"][-1]
    # Config changes never reset execution counters or anchors.
    if p.alvo<=dec(m["pm_venda"])/(1-p.taxa/D(100)):raise ValueError("Alvo deve superar o equilíbrio de referência.")
    if serializar(asdict(p))==m["politica"]:return s
    return anexar(s,dict(m,politica=asdict(p)),captura,carteira,"parametros",corte=m["data_local"])

def calcular(s,captura,carteira,preco):
    s=atualizar(s,captura,carteira);m=s["historico"][-1]
    q,c,pm=carteira_valida(carteira)
    d=avaliar(PoliticaCiclica.ler(m["politica"]),btc=q,caixa=c,preco=preco,medio=pm,
              pm_compra=m["pm_compra"],pm_venda=m["pm_venda"],comprado=m["comprado"],vendido=m["vendido"],
              caixa_inicial=m["gestao"]["caixa_inicial"],btc_inicial=m["gestao"]["btc_inicial"])
    return s,d

def reconciliar(s,captura,carteira,*,comprado,vendido,evidencia):
    if not s["historico"]:raise ValueError("Nenhum plano ativo.")
    carteira_valida(carteira);m=s["historico"][-1]
    b,v=dec(comprado),dec(vendido)
    minimo_b,minimo_v=dec(m["comprado"]),dec(m["vendido"])
    ext=novos(m,captura,carteira[3],reconciliar=True)
    if ext is not None:minimo_b+=ext[0];minimo_v+=ext[1]
    if b<minimo_b or v<minimo_v:raise ValueError("Totais não podem ser menores que execuções já observadas.")
    if not 8<=len(evidencia.strip())<=500:raise ValueError("Informe referência de evidência.")
    return anexar(s,dict(m,comprado=b,vendido=v,evidencia=evidencia.strip(),gestao=gpo_gestao.invalidar(m["gestao"],carteira)),captura,carteira,"reconciliacao")
