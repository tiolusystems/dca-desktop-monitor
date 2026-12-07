"""Indicadores de gestão BTC/USDT desde o início, não contabilidade fiscal."""
from decimal import Decimal as D
from backend.estrategia_btc import numero as dec
from backend.trading_fees import taxa_da_operacao,taxa_informada
Z=D(0)

def iniciar(carteira):
    q,c,pm,_=carteira
    return dict(btc_inicial=q,caixa_inicial=c,pm_inicial=pm,btc_ultimo=q,
        caixa_ultimo=c,pm_ultimo=pm,realizado=Z,taxas=Z,fluxo_externo=Z,validado=True)

def validar(g):
    if type(g["validado"]) is not bool:raise ValueError("Status gerencial inválido.")
    for k in ("btc_inicial","caixa_inicial","pm_inicial","btc_ultimo","caixa_ultimo","taxas"):
        if dec(g[k])<Z:raise ValueError("Indicador gerencial inválido.")
    if dec(g["pm_inicial"])<=Z:raise ValueError("PM inicial inválido.")
    if g["pm_ultimo"] is not None and dec(g["pm_ultimo"])<=Z:raise ValueError("PM último inválido.")
    if dec(g["btc_ultimo"])>Z and g["pm_ultimo"] is None:raise ValueError("PM último ausente.")
    for k in ("realizado","fluxo_externo"):dec(g[k])
    return g

def avancar(g,ops,carteira):
    validar(g)
    q,c,pm,_=carteira
    anterior_q=dec(g["btc_ultimo"]);anterior_c=dec(g["caixa_ultimo"])
    anterior_pm=None if g["pm_ultimo"] is None else dec(g["pm_ultimo"])
    if not g["validado"]:
        return dict(g,btc_ultimo=q,caixa_ultimo=c,pm_ultimo=pm)
    qtd=anterior_q;custo=anterior_q*(anterior_pm or Z)
    realizado=dec(g["realizado"]);taxas=dec(g["taxas"]);fluxo_btc=Z
    for op in sorted(ops,key=lambda op:op["Data"]):
        if op["Moeda"]!="BTC":continue
        if not taxa_informada(op):raise ValueError("Taxa BTC necessária para indicadores.")
        valor,volume=dec(op["Valor_USDT"]),dec(op["Quantidade"]);taxa=taxa_da_operacao(op)
        taxas+=taxa
        if op["Operacao"]=="compra":
            qtd+=volume;custo+=valor+taxa;fluxo_btc-=valor+taxa
        else:
            if not qtd or volume>qtd:raise ValueError("Venda supera estoque gerencial.")
            custo_venda=volume*custo/qtd
            qtd-=volume;custo-=custo_venda
            realizado+=valor-taxa-custo_venda;fluxo_btc+=valor-taxa
    pm_calc=custo/qtd if qtd else None
    if abs(qtd-q)>D(".00000001") or (pm_calc is None)!=(pm is None) or (pm is not None and abs(pm_calc-pm)>D(".05")):
        raise ValueError("BTC/PM diverge da movimentação observada; reconcilie a base.")
    return dict(g,btc_ultimo=q,caixa_ultimo=c,pm_ultimo=pm,realizado=realizado,taxas=taxas,
                fluxo_externo=dec(g["fluxo_externo"])+c-anterior_c-fluxo_btc)

def invalidar(g,carteira):
    q,c,pm,_=carteira
    return dict(g,validado=False,btc_ultimo=q,caixa_ultimo=c,pm_ultimo=pm)

def indicadores(g,preco,carteira):
    validar(g);q,c,pm,_=carteira;px=dec(preco);v=q*px+c
    if px<=Z or v<=Z:raise ValueError("Patrimônio ou preço inválido.")
    passivo=dec(g["btc_inicial"])*px+dec(g["caixa_inicial"])+dec(g["fluxo_externo"])
    return dict(pm_inicial=dec(g["pm_inicial"]),reducao_pm=None if pm is None else 100*(1-pm/dec(g["pm_inicial"])),
        nao_realizado=q*(px-pm) if pm is not None else Z,
        peso_btc=100*q*px/v,peso_caixa=100*c/v,
        realizado=dec(g["realizado"]) if g["validado"] else None,
        taxas=dec(g["taxas"]) if g["validado"] else None,
        fluxo_externo=dec(g["fluxo_externo"]) if g["validado"] else None,
        passivo=passivo if g["validado"] else None,
        excedente=v-passivo if g["validado"] else None)

def cenarios(btc,caixa,precos):
    q,c=dec(btc),dec(caixa)
    if min(q,c)<Z:raise ValueError("Saldos inválidos.")
    out=[]
    for p in precos:
        p=dec(p)
        if p<=Z:raise ValueError("Cotação simulada deve ser positiva.")
        out.append((p,q*p+c))
    return tuple(out)
