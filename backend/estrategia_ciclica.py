"""Gestão cíclica experimental. Motor puro, sem ordens nem alterações financeiras."""
from dataclasses import dataclass, asdict
from decimal import Decimal as D, ROUND_DOWN
from backend.estrategia_btc import numero

Z=D(0)
H=D(100)
SAT=D(".00000001")
FASES=("Bear","Recuperação","Bull")

def dec(v):
    return numero(v)

def lista(v):
    return tuple(dec(x) for x in (v.split(";") if isinstance(v,str) else v))

@dataclass(frozen=True)
class PoliticaCiclica:
    quedas: tuple=(D(15),D(25),D(35),D(45),D(55))
    compras: tuple=(D(10),D(25),D(45),D(65),D(80))
    recuos: tuple=(D(8),D(12),D(16),D(20),D(25))
    vendas: tuple=(D(10),D(25),D(45),D(65),D(80))
    ganhos: tuple=(D(50),D(75),D(100),D(150),D(200))
    taxa: D=D(".15")
    reserva: D=D(0)
    reserva_pct: D=D(20)
    btc_protegido: D=D(0)
    minimo: D=D(10)
    minimo_pct: D=D(1)
    maximo_pct: D=D(15)

    @classmethod
    def ler(cls,dados):
        modelo=asdict(cls())
        if set(dados)!=set(modelo): raise ValueError("Parâmetros incompletos.")
        p=cls(**{k:lista(dados[k]) if isinstance(v,tuple) else dec(dados[k]) for k,v in modelo.items()})
        for seq in (p.quedas,p.compras,p.recuos,p.vendas,p.ganhos):
            if len(seq)!=5 or not Z<seq[0] or any(a>=b for a,b in zip(seq,seq[1:])):
                raise ValueError("Cada escada precisa de cinco valores positivos crescentes, separados por ponto e vírgula.")
        if max(p.quedas[-1],p.recuos[-1])>=H or p.compras[-1]>H or p.vendas[-1]>H:
            raise ValueError("Escadas percentuais inválidas.")
        if not Z<=p.reserva_pct<=H or not Z<=p.taxa<H or not Z<p.maximo_pct<=H or not Z<=p.minimo_pct<=H:
            raise ValueError("Taxa, reserva ou limite percentual inválido.")
        if min(p.reserva,p.btc_protegido)<Z or p.minimo<=Z: raise ValueError("Reservas e mínimo inválidos.")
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
    queda: D
    recuo: D|None
    ganho_max: D|None
    nivel: D
    executado: D
    limite: D
    reserva: D
    resultado: D|None
    proximo: D|None

def avaliar(p,*,fase,btc,caixa,preco,medio,max365,caixa_base,comprado,
            btc_base,vendido,pm_bull=None,max_bull=None):
    p=PoliticaCiclica.ler(asdict(p))
    if fase not in FASES: raise ValueError("Fase não confirmada.")
    q,c,px,m,cb,used,qb,sold=map(dec,(btc,caixa,preco,max365,caixa_base,comprado,btc_base,vendido))
    pm=None if medio is None else dec(medio)
    if min(q,c,cb,used,qb,sold)<Z or min(px,m)<=Z or (q>0 and (pm is None or pm<=Z)):
        raise ValueError("Saldos, referência ou preço médio inválidos.")
    v=q*px+c
    if v<=Z: raise ValueError("Patrimônio vazio.")
    f=p.taxa/H
    queda=max(Z,H*(1-px/m))
    reserva=max(p.reserva,cb*p.reserva_pct/H)
    recuo=ganho=None
    nivel=limite=executado=bruto=Z
    lado="Aguardar"; motivo="Recuperação: manter posição e preservar caixa."
    prox=None
    if fase=="Bear":
        nivel=etapa(queda,p.quedas,p.compras)
        limite=min(cb*nivel/H,max(Z,cb-reserva))
        executado=used
        bruto=min(max(Z,limite-used)/(1+f),max(Z,c-reserva)/(1+f),v*p.maximo_pct/H/(1+f))
        lado="Comprar"; motivo="Acumulação progressiva; limite acumulado do caixa inicial."
        prox=next((m*(1-x/H) for x in p.quedas if x>queda),None)
    elif fase=="Bull":
        executado=sold
        if not qb:
            motivo="Sem BTC de referência para venda."
        else:
            mb,pmb=map(dec,(max_bull,pm_bull))
            if min(mb,pmb)<=Z: raise ValueError("Máxima ou preço médio de referência do Bull inválido.")
            mb=max(mb,px)
            recuo=max(Z,H*(1-px/mb))
            ganho=H*(mb*(1-f)/pmb-1)
            nivel=min(etapa(recuo,p.recuos,p.vendas),etapa(ganho,p.ganhos,p.vendas))
            limite=qb*nivel/H
            prox=next((mb*(1-x/H) for x in p.recuos if x>recuo),None)
            if q and pm is not None and px*(1-f)>=pm:
                bruto=min(max(Z,limite-sold)*px,max(Z,q-p.btc_protegido)*px,v*p.maximo_pct/H)
                lado="Vender"; motivo="Realização parcial após valorização e recuo do Bull."
            else: motivo="Venda indisponível: sem posição ou preço líquido abaixo do custo atual."
    qtd=(max(Z,bruto)/px).quantize(SAT,rounding=ROUND_DOWN)
    bruto=qtd*px
    if bruto<max(p.minimo,v*p.minimo_pct/H):
        if lado!="Aguardar": motivo+=" Sem ordem: gatilho, reserva, execução acumulada ou mínimo."
        lado="Aguardar"; bruto=qtd=Z
    taxa=bruto*f
    resultado=qtd*(px*(1-f)-pm) if lado=="Vender" else None
    return Indicacao(lado,motivo,bruto,qtd,taxa,v,c,q,pm,queda,recuo,ganho,nivel,executado,limite,reserva,resultado,prox)
