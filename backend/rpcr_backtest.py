"""Replay offline using the exact operational engine. No order transmission.

CSV columns: date_utc, open, close, regime. Regime is the signal known at
that day's close; execution uses the following row's open. Supply historical
signals from the external tool without retrospective labels.
"""
import argparse
import csv
import json
from dataclasses import asdict
from datetime import date
from decimal import Decimal as D, ROUND_DOWN
from backend.estrategia_rpcr import PoliticaRPCR, REGIMES, avaliar_rpcr
from backend.estrategia_btc import numero

def replay(rows, politica, capital="10000", inicial="80", atraso=0):
    if not isinstance(atraso,int) or atraso<0:
        raise ValueError("Atraso inválido.")
    dados=[]
    for item in rows:
        dia=date.fromisoformat(item["date_utc"])
        abertura, fechamento=map(numero,(item["open"],item["close"]))
        regime=item["regime"]
        if min(abertura,fechamento)<=0 or regime not in REGIMES:
            raise ValueError("Preço ou regime inválido.")
        if dados and (dia-dados[-1][0]).days!=1:
            raise ValueError("A série diária deve ser contínua e crescente.")
        dados.append((dia,abertura,fechamento,regime))
    s=atraso+1
    if len(dados)<=s: raise ValueError("Histórico insuficiente.")
    capital,inicial=map(numero,(capital,inicial))
    if capital<=0 or not 0<=inicial<=100: raise ValueError("Capital ou exposição inválida.")
    f=politica.taxa/100
    px=dados[s][1]
    q=(capital*inicial/100/(px*(1+f))).quantize(D(".00000001"),rounding=ROUND_DOWN)
    c=capital-q*px*(1+f)
    pm=px*(1+f) if q else None
    pico=capital
    dd=D(0)
    n=perdas=bloqueios=0
    realizado=D(0)
    curva=[]
    for i in range(s,len(dados)):
        dia,px,close,_=dados[i]
        regime=dados[i-1-atraso][3]
        d=avaliar_rpcr(politica,regime,btc=q,caixa=c,preco=px,medio=pm)
        if d.lado=="Comprar":
            pm=((q*(pm or 0))+d.bruto+d.custo)/d.btc_apos
            n+=1
        elif d.lado=="Vender":
            n+=1
            realizado+=d.resultado
            perdas+=int(d.resultado<0)
            if d.btc_apos==0: pm=None
        elif d.lado=="Bloqueado":
            bloqueios+=1
        q,c=d.btc_apos,d.caixa_apos
        v=q*close+c
        pico=max(pico,v)
        dd=min(dd,v/pico-1)
        curva.append({"data":dia.isoformat(),"regime":regime,"patrimonio":str(v),
                      "lado":d.lado,"bruto":str(d.bruto)})
    dias=(dados[-1][0]-dados[s][0]).days+1
    return {"inicio":dados[s][0].isoformat(),"fim":dados[-1][0].isoformat(),
            "capital":str(capital),"final":str(v),"drawdown_pct":str(dd*100),
            "cagr_pct":(float(v/capital)**(365.25/dias)-1)*100,
            "operacoes":n,"vendas_prejuizo":perdas,"bloqueios":bloqueios,
            "realizado_usdt":str(realizado),"politica":asdict(politica),
            "atraso_dias":atraso,"curva":curva}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--politica",choices=["Livre","Conservadora","Defensiva"],default="Defensiva")
    parser.add_argument("--atraso",type=int,default=0)
    parser.add_argument("--capital",default="10000")
    parser.add_argument("--inicial",default="80")
    args=parser.parse_args()
    from dataclasses import replace
    p=replace(PoliticaRPCR(),politica=args.politica)
    with open(args.csv,encoding="utf-8-sig",newline="") as arq:
        resultado=replay(csv.DictReader(arq),p,args.capital,args.inicial,args.atraso)
    print(json.dumps(resultado,ensure_ascii=False,default=str))

if __name__=="__main__": main()
