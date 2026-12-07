"""Ciclo persistente: fases explícitas e execuções reais do diário, nunca cliques em indicações."""
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
from decimal import Decimal as D
from pathlib import Path
import json
from backend.estrategia_monitor import gravar_json
from backend.estrategia_ciclica import PoliticaCiclica, FASES, dec, avaliar
from backend.rpcr_estado import carteira_rpcr, serializar
from backend.rpcr_marco import capturar, hash_dados, DATA
from backend.operation_integrity import validar_campos
from backend.trading_fees import taxa_da_operacao, taxa_informada

ARQUIVO_CICLO="estrategia-ciclica-v1.json"
FORMATO="CICLO-1"
Z=D(0)

def ler_estado(pasta):
    path=Path(pasta)/ARQUIVO_CICLO
    if path.is_symlink(): raise ValueError("Arquivo de ciclo inválido.")
    try: s=json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError: return {"formato":FORMATO,"historico":[]}
    if not isinstance(s,dict) or s.get("formato")!=FORMATO or not isinstance(s.get("historico"),list):
        raise ValueError("Estado cíclico inválido.")
    for i,m in enumerate(s["historico"],1):
        if m["revisao"]!=i or m["fase"] not in FASES: raise ValueError("Revisão de ciclo inválida.")
        PoliticaCiclica.ler(m["politica"])
        for k in ("max365","caixa_base","btc_base","comprado_base","vendido_base"):
            if dec(m[k])<Z: raise ValueError("Base inválida.")
        if dec(m["max365"])<=Z: raise ValueError("Máxima inválida.")
        if m["pm_bull"] is not None and dec(m["pm_bull"])<=Z: raise ValueError("PM inválido.")
        if m["max_bull"] is not None and dec(m["max_bull"])<=Z: raise ValueError("Máxima Bull inválida.")
        if type(m["n"]) is not int or m["n"]<0 or len(m["hash"])!=64 or len(m["outros"])!=64: raise ValueError("Identidade inválida.")
        datetime.strptime(m["data_local"],DATA)
        if datetime.fromisoformat(m["utc"]).tzinfo is None: raise ValueError("Data inválida.")
        if not isinstance(m["origem"],dict): raise ValueError("Origem inválida.")
    return s

def salvar_estado(pasta,s):
    gravar_json(Path(pasta)/ARQUIVO_CICLO,serializar(s))

def base_atual(dm,engine):
    a=capturar(dm)
    q,c,pm,origem=carteira_rpcr(dm,engine,com_origem=True)
    if capturar(dm)!=a: raise ValueError("Diário alterado durante leitura. Recalcule.")
    return a,(dec(q),dec(c),None if pm is None else dec(pm),origem)

def progresso(m,captura,origem):
    ops,outros=captura
    if outros!=m["outros"] or origem!=m["origem"]:
        raise ValueError("Base ou custódia alterada; reconciliação do ciclo necessária. Não reinicie para contornar limites.")
    n=m["n"]
    if len(ops)<n or hash_dados(ops[:n])!=m["hash"]:
        raise ValueError("Diário anterior à fase foi alterado. Reconcile o ciclo.")
    comprado,vendido=dec(m["comprado_base"]),dec(m["vendido_base"])
    for i,op in enumerate(ops[n:],n+1):
        validar_campos(op,i)
        if not m["data_local"]<op["Data"]<=datetime.now().strftime(DATA):
            raise ValueError(f"Operação {i} retroativa/simultânea ou futura. Reconcile o ciclo.")
        if op["Moeda"]!="BTC": continue
        if not taxa_informada(op): raise ValueError(f"Operação BTC {i}: informe a taxa efetiva, inclusive zero.")
        if op["Operacao"]=="compra": comprado+=dec(op["Valor_USDT"])+taxa_da_operacao(op)
        else: vendido+=dec(op["Quantidade"])
    return comprado,vendido

def transicao(s,*,fase,politica,max365,max_bull,captura,carteira,preco):
    """No reset on same phase, no backtracking to recycle budget. Policy frozen for each cycle."""
    if fase not in FASES: raise ValueError("Selecione a fase.")
    p=PoliticaCiclica.ler(asdict(politica))
    ops,outros=captura
    q,c,pm,origem=carteira
    px=dec(preco); m365=dec(max365)
    if min(px,m365)<=Z or m365<px: raise ValueError("Informe máxima de 365 dias não inferior à cotação atual.")
    if min(q,c)<Z or q*px+c<=Z: raise ValueError("Carteira operacional vazia ou inválida.")
    if q and (pm is None or pm<=Z): raise ValueError("PM de BTC não conciliado.")
    hist=s["historico"]; ant=hist[-1] if hist else None
    now=datetime.now().astimezone(); corte=now.strftime(DATA)
    if any(op["Data"]>corte for op in ops): raise ValueError("Diário com operação futura.")
    if ant:
        comprado,vendido=progresso(ant,captura,origem)
        if fase==ant["fase"]: raise ValueError("Fase já ativa; recalcular não reinicia limites.")
        if fase not in {"Bear":("Recuperação","Bull"),"Recuperação":("Bull","Bear"),"Bull":("Bear",)}[ant["fase"]]:
            raise ValueError("Transição inválida.")
        # Recuperação que falha volta a Bear sem reabrir o caixa inicial.
        novo=fase=="Bear" and ant["fase"]=="Bull"
        if not novo:
            p=PoliticaCiclica.ler(ant["politica"])
            cb=dec(ant["caixa_base"]); qb=dec(ant["btc_base"])
            if fase=="Bull": qb=q; vendido=Z
            pm_bull=pm if fase=="Bull" and q else None
        else: cb=c;qb=Z;comprado=vendido=Z;pm_bull=None
    else:
        cb=c;qb=q if fase=="Bull" else Z;comprado=vendido=Z;pm_bull=pm if qb else None
    mb=None
    if fase=="Bull":
        mb=dec(max_bull)
        if mb<px: raise ValueError("Máxima do Bull deve ser igual ou superior à cotação atual.")
    item=dict(revisao=len(hist)+1,fase=fase,politica=asdict(p),max365=m365,max_bull=mb,pm_bull=pm_bull,
              caixa_base=cb,btc_base=qb,comprado_base=comprado,vendido_base=vendido,
              n=len(ops),hash=hash_dados(ops),outros=outros,origem=origem,data_local=corte,
              utc=now.astimezone(timezone.utc).isoformat())
    return {"formato":FORMATO,"historico":hist+[serializar(item)]}

def calcular(s,captura,carteira,preco,*,max365=None,max_bull=None):
    if not s["historico"]: raise ValueError("Confirme a fase e as máximas para iniciar.")
    m=s["historico"][-1]
    q,c,pm,origem=carteira
    comprado,vendido=progresso(m,captura,origem)
    px=dec(preco)
    # Manual reference update never changes the base or the execution counters.
    m365=dec(m["max365"] if max365 is None else max365)
    if m365<px: m365=px
    mb=None
    if m["fase"]=="Bull":
        mb=max(dec(m["max_bull"]),px,dec(max_bull) if max_bull is not None else Z)
    d=avaliar(PoliticaCiclica.ler(m["politica"]),fase=m["fase"],btc=q,caixa=c,preco=px,medio=pm,
        max365=m365,caixa_base=m["caixa_base"],comprado=comprado,btc_base=m["btc_base"],
        vendido=vendido,pm_bull=m["pm_bull"],max_bull=mb)
    return d,m365,mb

def registrar_avanco(s,captura,carteira,m365,mb):
    """Seal every observed execution in the prefix; deletion cannot free budget."""
    m=s["historico"][-1];ops,outros=captura
    comprado,vendido=progresso(m,captura,carteira[3])
    n=len(ops)
    if (n==m["n"] and dec(m["max365"])==m365 and
            (mb is None or dec(m["max_bull"])==mb)):
        return s
    corte=max([m["data_local"]]+[op["Data"] for op in ops[m["n"]:]])
    item=dict(m,revisao=len(s["historico"])+1,max365=str(m365),
              max_bull=None if mb is None else str(mb),
              comprado_base=str(comprado),vendido_base=str(vendido),
              n=n,hash=hash_dados(ops),data_local=corte,
              utc=datetime.now(timezone.utc).isoformat(),evento="avanco")
    return {"formato":FORMATO,"historico":s["historico"]+[item]}

def reconciliar(s,captura,carteira,*,comprado,vendido,evidencia):
    """Explicit cumulative confirmation after a changed wallet/diary.
    Never reopens the cycle's cash budget or reduces observed execution totals.
    """
    if not s["historico"]: raise ValueError("Nenhum ciclo ativo.")
    m=s["historico"][-1];ops,outros=captura
    q,c,pm,origem=carteira
    b,v=dec(comprado),dec(vendido)
    if b<dec(m["comprado_base"]) or v<dec(m["vendido_base"]):
        raise ValueError("Totais não podem ser inferiores aos já confirmados.")
    if len(evidencia.strip())<8 or len(evidencia)>500: raise ValueError("Informe referência de extrato ou justificativa documentada.")
    if min(q,c)<Z or (q and (pm is None or pm<=Z)): raise ValueError("Carteira não conciliada.")
    now=datetime.now().astimezone();corte=now.strftime(DATA)
    if any(op["Data"]>corte for op in ops): raise ValueError("Diário com operação futura.")
    # If the old prefix is still present, observed subsequent BTC executions
    # must not be discarded even when the wallet origin has been reconfirmed.
    n=m["n"]
    if len(ops)>=n and hash_dados(ops[:n])==m["hash"]:
        for i,op in enumerate(ops[n:],n+1):
            validar_campos(op,i)
            if op["Moeda"]=="BTC" and not taxa_informada(op):
                raise ValueError("Taxa de BTC ausente; corrija o registro antes de reconciliar.")
        old_b,old_v=dec(m["comprado_base"]),dec(m["vendido_base"])
        for op in ops[n:]:
            if op["Moeda"]!="BTC": continue
            if op["Operacao"]=="compra": old_b+=dec(op["Valor_USDT"])+taxa_da_operacao(op)
            else: old_v+=dec(op["Quantidade"])
        if b<old_b or v<old_v: raise ValueError("Totais inferiores às execuções do diário.")
    item=dict(m,revisao=len(s["historico"])+1,comprado_base=str(b),vendido_base=str(v),
              n=len(ops),hash=hash_dados(ops),outros=outros,origem=origem,data_local=corte,
              utc=now.astimezone(timezone.utc).isoformat(),evento="reconciliacao",evidencia=evidencia.strip())
    return {"formato":FORMATO,"historico":s["historico"]+[item]}
