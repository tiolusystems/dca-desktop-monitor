"""RPCR v2: motor indicativo, sem I/O e sem transmissão de ordens."""
from dataclasses import dataclass, asdict
from decimal import Decimal as D, ROUND_DOWN
from backend.estrategia_btc import numero

ZERO, ONE, HUNDRED = D(0), D(1), D(100)
REGIMES = ("Bear", "Lateral", "Bull")
VERSAO = "RPCR-2.0"

@dataclass(frozen=True)
class PoliticaRPCR:
    bear: D = D(25)
    lateral: D = D(50)
    bull: D = D(80)
    tolerancia: D = D(5)
    taxa: D = D(".15")
    minimo: D = D(10)
    minimo_pct: D = D(1)
    maximo_pct: D = D(100)
    reserva: D = ZERO
    btc_protegido: D = ZERO
    politica: str = "Defensiva"
    destino: str = "Fronteira"
    caixa_externo: bool = False

    @classmethod
    def ler(cls, dados):
        modelo = asdict(cls())
        if not isinstance(dados, dict) or set(dados) != set(modelo):
            raise ValueError("Configuração incompleta ou incompatível.")
        for k, v in modelo.items():
            if isinstance(v, D):
                modelo[k] = numero(dados[k])
            elif type(dados[k]) is not type(v):
                raise ValueError("Parâmetro inválido: " + k)
            else:
                modelo[k] = dados[k]
        p = cls(**modelo)
        if not ZERO < p.bear < p.lateral < p.bull < HUNDRED:
            raise ValueError("Exposições devem obedecer 0 < Bear < Lateral < Bull < 100.")
        if not ZERO < p.tolerancia <= 25 or not ZERO <= p.taxa < 100:
            raise ValueError("Tolerância (0–25 p.p.) ou custo inválido.")
        if not ZERO <= p.minimo_pct <= 100 or not ZERO < p.maximo_pct <= 100:
            raise ValueError("Limites percentuais inválidos.")
        if p.minimo <= 0 or min(p.reserva, p.btc_protegido) < 0:
            raise ValueError("Ordem mínima ou reservas inválidas.")
        if p.politica not in ("Livre", "Conservadora", "Defensiva") or p.destino not in (
            "Fronteira", "Intermediário", "Centro"):
            raise ValueError("Política ou destino inválido.")
        return p

@dataclass(frozen=True)
class Decisao:
    lado: str
    motivo: str
    quantidade: D
    bruto: D
    custo: D
    resultado: D | None
    patrimonio: D
    exposicao: D
    alvo: D
    inferior: D
    superior: D
    gatilho_compra: D | None
    gatilho_venda: D | None
    equilibrio: D | None
    btc_apos: D
    caixa_apos: D
    patrimonio_apos: D
    exposicao_apos: D
    defensiva: bool

def avaliar_rpcr(p, regime, *, btc, caixa, preco, medio=None):
    p = PoliticaRPCR.ler(asdict(p))
    if regime not in REGIMES:
        raise ValueError("Selecione e confirme o regime de mercado.")
    q, c, px = map(numero, (btc, caixa, preco))
    if min(q, c) < 0 or px <= 0:
        raise ValueError("Saldos negativos ou cotação inválida.")
    pm = None if medio is None else numero(medio)
    if pm is not None and pm <= 0:
        pm = None
    if q > 0 and pm is None:
        raise ValueError("Preço médio de BTC indisponível; concilie a posição.")
    v = q * px + c
    if v <= 0:
        raise ValueError("Patrimônio operacional vazio.")
    f = p.taxa / HUNDRED
    t = getattr(p, regime.lower()) / HUNDRED
    l, h = max(ZERO, t-p.tolerancia/HUNDRED), min(ONE, t+p.tolerancia/HUNDRED)
    w = q*px/v
    def gatilho(a):
        return a*c/(q*(ONE-a)) if q > 0 and c > 0 and ZERO < a < ONE else None
    equilibrio = None if pm is None else pm/(ONE-f)
    compra, venda = w < l, w > h
    destino = l if compra else h
    if p.destino == "Centro":
        destino = t
    elif p.destino == "Intermediário":
        destino = (destino+t)/2
    minimo = max(p.minimo, v*p.minimo_pct/HUNDRED)
    limite = v*p.maximo_pct/HUNDRED
    bruto, qtd, custo = ZERO, ZERO, ZERO
    resultado = None
    lado, motivo = "Aguardar", "Exposição dentro da faixa desejada."
    perda = venda and pm is not None and px*(ONE-f) < pm
    permitido = not perda or p.politica == "Livre" or (p.politica == "Defensiva" and regime == "Bear")
    if venda and not permitido:
        lado, motivo = "Bloqueado", "Venda com prejuízo proibida pela política; exposição acima da faixa."
    elif compra or venda:
        if compra:
            desejado = (destino*v-q*px)/(ONE+destino*f)
            bruto = min(desejado, max(ZERO,c-p.reserva)/(ONE+f), limite/(ONE+f))
        else:
            desejado = (q*px-destino*v)/(ONE-destino*f)
            bruto = min(desejado, max(ZERO,q-p.btc_protegido)*px, limite)
        qtd = (max(ZERO,bruto)/px).quantize(D(".00000001"), rounding=ROUND_DOWN)
        bruto = qtd*px
        if bruto < minimo:
            bruto = qtd = ZERO
            motivo = "Ordem abaixo do mínimo ou limitada pelas reservas / teto operacional."
        else:
            custo = bruto*f
            lado = "Comprar" if compra else "Vender"
            motivo = "Rebalanceamento por exposição." if not perda else "Venda defensiva: realiza prejuízo contábil."
            if venda:
                resultado = qtd*(px*(ONE-f)-pm)
    q2 = q + qtd if lado == "Comprar" else q - qtd
    c2 = c - bruto - custo if lado == "Comprar" else c + bruto - custo
    v2 = q2*px+c2
    w2 = q2*px/v2
    if lado in ("Comprar", "Vender") and not l <= w2 <= h:
        # A quantidade é truncada em 1 satoshi. Só há desvio material
        # se faltar mais que um incremento para atingir a fronteira.
        falta = ((l*v-q*px)/(ONE+l*f) if compra else
                 (q*px-h*v)/(ONE-h*f)) - bruto
        if falta > D(".00000001")*px:
            motivo += " Exposição projetada ainda fora da faixa."
    return Decisao(lado,motivo,qtd,bruto,custo,resultado,v,w*100,t*100,l*100,h*100,
                   gatilho(l),gatilho(h),equilibrio,q2,c2,v2,w2*100,bool(perda and lado=="Vender"))

def limites_indicativos(p, regime, *, btc, caixa, medio=None):
    """Intervalos indicativos antes do truncamento em satoshis.

    Resolvem restrições lineares de exposição, ordem mínima, custos,
    reservas, teto e política de venda, mantendo saldos e regime fixos.
    Fronteiras estritas e arredondamento são verificados por avaliar_rpcr.
    """
    p=PoliticaRPCR.ler(asdict(p))
    if regime not in REGIMES: raise ValueError("Regime inválido.")
    q,c=map(numero,(btc,caixa))
    pm=None if medio is None else numero(medio)
    if min(q,c)<0 or (q>0 and (pm is None or pm<=0)):
        raise ValueError("Carteira inválida.")
    f=p.taxa/HUNDRED
    t=getattr(p,regime.lower())/HUNDRED
    l,h=max(ZERO,t-p.tolerancia/HUNDRED),min(ONE,t+p.tolerancia/HUNDRED)
    m,k=p.minimo_pct/HUNDRED,p.maximo_pct/HUNDRED
    def resolver(compra):
        borda=l if compra else h
        if compra and (c<=p.reserva or l==0): return None
        if not compra and (q<=p.btc_protegido or h==1): return None
        a=t if p.destino=="Centro" else (borda+t)/2 if p.destino=="Intermediário" else borda
        den=ONE+a*f if compra else ONE-a*f
        desejado=(-(ONE-a)*q/den,a*c/den) if compra else ((ONE-a)*q/den,-a*c/den)
        reserva=(ZERO,max(ZERO,c-p.reserva)/(ONE+f)) if compra else (max(ZERO,q-p.btc_protegido),ZERO)
        teto=(k*q/(ONE+f),k*c/(ONE+f)) if compra else (k*q,k*c)
        lo,hi=ZERO,None
        cond=[(-(ONE-l)*q,l*c) if compra else ((ONE-h)*q,-h*c)]
        for A,B in (desejado,reserva,teto):
            cond.extend([(A,B-p.minimo),(A-m*q,B-m*c)])
        if not compra and p.politica!="Livre" and not (p.politica=="Defensiva" and regime=="Bear"):
            cond.append((ONE-f,-pm))
        for A,B in cond:
            if A==0:
                if B<0: return None
            elif A>0: lo=max(lo,-B/A)
            else:
                x=-B/A
                hi=x if hi is None else min(hi,x)
        if hi is not None and (hi<=0 or hi<=lo): return None
        return lo,hi
    return resolver(True),resolver(False)
