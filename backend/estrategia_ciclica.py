"""Escadas de preço médio e alvo absoluto; indicativo, sem execução de ordens."""
from dataclasses import dataclass,asdict
from decimal import Decimal as D,ROUND_DOWN
from backend.estrategia_btc import numero as dec
Z=D(0); H=D(100); SAT=D(".00000001")

def lista(v):
    return tuple(dec(x) for x in (v.split(";") if isinstance(v,str) else v))

@dataclass(frozen=True)
class PoliticaCiclica:
    quedas: tuple=(D(5),D(10),D(20),D(30),D(40))
    compras: tuple=(D(10),D(25),D(45),D(65),D(80))
    avancos: tuple=(D(10),D(25),D(50),D(75),D(100))
    vendas: tuple=(D(5),D(15),D(30),D(50),D(80))
    altas_extras: tuple=(D(10),D(25))
    vendas_extras: tuple=(D("82.5"),D(85))
    alvo: D=D(120000)
    lucro_minimo: D=D(5)
    taxa: D=D(".15")
    reserva: D=Z
    reserva_pct: D=D(20)
    btc_protegido: D=Z
    btc_reserva_pct: D=D(15)
    minimo: D=D(10)
    minimo_pct: D=D(1)
    maximo_pct: D=D(100)

    @classmethod
    def ler(cls,dados):
        base=asdict(cls())
        if not isinstance(dados,dict) or set(base)!=set(dados):raise ValueError("Parâmetros incompletos.")
        p=cls(**{k:lista(dados[k]) if isinstance(v,tuple) else dec(dados[k]) for k,v in base.items()})
        for seq in (p.quedas,p.compras,p.avancos,p.vendas):
            if len(seq)!=5 or not Z<seq[0] or any(a>=b for a,b in zip(seq,seq[1:])) or seq[-1]>H:
                raise ValueError("Escadas: cinco valores crescentes positivos, separados por ponto e vírgula.")
        for seq in (p.altas_extras,p.vendas_extras):
            if len(seq)!=2 or not Z<seq[0]<seq[1] or seq[-1]>H:
                raise ValueError("Escadas acima do alvo: dois valores positivos crescentes.")
        if p.vendas_extras[0]<p.vendas[-1]:raise ValueError("Vendas extras não podem ser inferiores à venda no alvo.")
        if p.quedas[-1]>=H or p.avancos[-1]!=H:raise ValueError("Quedas abaixo de 100%; último avanço de venda igual a 100%.")
        if not Z<=p.taxa<H or not Z<p.lucro_minimo<H or not Z<p.reserva_pct<H or not Z<p.btc_reserva_pct<H:
            raise ValueError("Taxa, lucro mínimo ou reserva inválidos.")
        if not Z<p.maximo_pct<=H or not Z<=p.minimo_pct<=H or p.alvo<=Z or p.minimo<=Z or min(p.reserva,p.btc_protegido)<Z:
            raise ValueError("Alvo, limites ou reservas inválidos.")
        return p

def etapa(x,limites,percentuais):
    return max((p for l,p in zip(limites,percentuais) if x>=l),default=Z)

@dataclass(frozen=True)
class Indicacao:
    lado: str
    motivo: str
    bruto: D
    quantidade: D
    taxa: D
    patrimonio: D
    caixa: D
    btc: D
    pm: D|None
    pm_compra: D
    pm_venda: D
    retorno: D
    queda: D
    avanco: D|None
    nivel_compra: D
    nivel_venda: D
    comprado: D
    vendido: D
    caixa_base: D
    btc_base: D
    reserva: D
    resultado: D|None
    pm_apos: D|None
    escada_compra: tuple
    escada_venda: tuple
    reserva_btc: D
    btc_apos: D
    caixa_apos: D
    patrimonio_apos: D

def avaliar(p,*,btc,caixa,preco,medio,pm_compra,pm_venda,comprado,vendido,caixa_inicial=0,btc_inicial=0):
    p=PoliticaCiclica.ler(asdict(p))
    q,c,px,pc,pv,used,sold=map(dec,(btc,caixa,preco,pm_compra,pm_venda,comprado,vendido))
    pm=None if medio is None else dec(medio)
    if min(q,c,used,sold)<Z or min(px,pc,pv)<=Z or (q>0 and (pm is None or pm<=Z)):
        raise ValueError("Saldos, cotação ou preço médio inválidos.")
    v=q*px+c
    if v<=Z:raise ValueError("Patrimônio vazio.")
    f=p.taxa/H
    custo_atual=pm if q else pc
    retorno=H*(px*(1-f)/custo_atual-1)
    queda=max(Z,H*(1-px/pc))
    cb=c+used; qb=q+sold
    reserva=max(D(".01"),p.reserva,max(cb,dec(caixa_inicial))*p.reserva_pct/H)
    reserva_btc=max(SAT,p.btc_protegido,max(qb,dec(btc_inicial))*p.btc_reserva_pct/H)
    nc=etapa(queda,p.quedas,p.compras)
    limite_compra=min(cb*nc/H,max(Z,cb-reserva))
    eq=pv/(1-f)
    av=None;nv=Z;ev=()
    if p.alvo>eq:
        av=H*(px-eq)/(p.alvo-eq)
        nv=etapa(av,p.avancos,p.vendas)
        nv=max(nv,etapa(H*(px/p.alvo-1),p.altas_extras,p.vendas_extras))
        nv=min(nv,H-p.btc_reserva_pct)
        # Both frozen ladder and live PM profit gate must be met.
        piso=custo_atual*(1+p.lucro_minimo/H)/(1-f)
        ev=tuple((max(eq+(p.alvo-eq)*a/H,piso),min(n,H-p.btc_reserva_pct)) for a,n in zip(p.avancos,p.vendas))
        ev+=tuple((max(p.alvo*(1+a/H),piso),min(n,H-p.btc_reserva_pct)) for a,n in zip(p.altas_extras,p.vendas_extras))
    ec=tuple((min(pc*(1-a/H),custo_atual/(1+f)),min(n,H-p.reserva_pct)) for a,n in zip(p.quedas,p.compras))
    lado="Aguardar"; motivo="Entre gatilhos, ou faixa já executada."; bruto=Z
    if px*(1+f)<custo_atual:
        bruto=min(max(Z,limite_compra-used)/(1+f),max(Z,c-reserva)/(1+f),v*p.maximo_pct/H/(1+f))
        lado="Comprar";motivo="Desconto sobre referência de compra e custo efetivo inferior ao PM atual."
    elif q and retorno>=p.lucro_minimo:
        if p.alvo<=eq or p.alvo<custo_atual*(1+p.lucro_minimo/H)/(1-f):
            motivo="Alvo de realização incompatível com o lucro mínimo; revise o alvo."
        else:
            bruto=min(max(Z,qb*nv/H-sold)*px,max(Z,q-reserva_btc)*px,v*p.maximo_pct/H)
            lado="Vender";motivo="Realização escalonada entre equilíbrio e alvo absoluto."
    qtd=(max(Z,bruto)/px).quantize(SAT,rounding=ROUND_DOWN)
    bruto=qtd*px
    if bruto<max(p.minimo,v*p.minimo_pct/H):
        if lado!="Aguardar":motivo+=" Sem ordem: faixa executada, reserva, teto ou mínimo."
        lado="Aguardar";bruto=qtd=Z
    taxa=bruto*f
    resultado=qtd*(px*(1-f)-pm) if lado=="Vender" else None
    pm2=(q*(pm or Z)+bruto+taxa)/(q+qtd) if lado=="Comprar" else (None if lado=="Vender" and qtd==q else pm)
    q2=q+qtd if lado=="Comprar" else q-qtd
    c2=c-bruto-taxa if lado=="Comprar" else c+bruto-taxa
    if lado=="Comprar" and c2<reserva or lado=="Vender" and q2<reserva_btc:
        raise ValueError("Indicação violaria a dupla reserva.")
    return Indicacao(lado,motivo,bruto,qtd,taxa,v,c,q,pm,pc,pv,retorno,queda,av,nc,nv,used,sold,cb,qb,reserva,resultado,pm2,ec,ev,reserva_btc,q2,c2,q2*px+c2)
