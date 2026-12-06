"""Rebalanceamento indicativo do par BTC/USDT. Percentuais em pontos percentuais."""
from dataclasses import dataclass, fields
from decimal import Decimal as D, InvalidOperation, ROUND_DOWN
from math import isfinite, log, sqrt
from statistics import stdev

ZERO = D(0)
CEM = D(100)


def numero(valor):
    try:
        n = D(str(valor).strip().replace(",", "."))
        if n.is_finite():
            return n
    except InvalidOperation:
        pass
    raise ValueError("Informe um número finito.")


@dataclass(frozen=True)
class Politica:
    caixa_externo: bool = False
    reserva: D = ZERO
    btc_protegido: D = ZERO
    compra_pct: D = CEM
    venda_pct: D = CEM
    peso_base: D = D(80)
    multiplo: D = D(2)
    peso_alta: D = D(50)
    faixa_min: D = D(1)
    fator_vol: D = D(1)
    dias: D = D(30)
    taxa: D = D("0.10")
    minimo: D = D(10)

    @classmethod
    def ler(cls, dados):
        nomes = {f.name for f in fields(cls)}
        if not isinstance(dados, dict) or set(dados) != nomes:
            raise ValueError("Configuração incompleta. Revise os parâmetros.")
        if type(dados["caixa_externo"]) is not bool:
            raise ValueError("Origem do caixa inválida.")
        p = cls(caixa_externo=dados["caixa_externo"],
                **{k: numero(v) for k, v in dados.items() if k != "caixa_externo"})
        if not (0 < p.peso_alta < p.peso_base < 100 and 1.01 <= p.multiplo <= 100):
            raise ValueError("Pesos devem satisfazer 0 < alvo na alta < alvo no PM < 100. Múltiplo entre 1,01 e 100.")
        if not (0 <= p.compra_pct <= 100 and 0 <= p.venda_pct <= 100):
            raise ValueError("Os limites por operação devem ficar entre 0 e 100%.")
        if not (0 < p.faixa_min < 100 and 0 <= p.fator_vol <= 10 and 2 <= p.dias <= 90
                and p.dias == int(p.dias) and 0 <= p.taxa < 100):
            raise ValueError("Revise a faixa, a janela (2–90 dias), o fator (0–10) e a taxa.")
        if min(p.btc_protegido, p.reserva) < 0 or p.minimo <= 0:
            raise ValueError("Reservas devem ser positivas ou zero e a ordem mínima maior que zero.")
        return p


def faixa(p, fechamentos):
    if not p.fator_vol:
        return p.faixa_min
    n = int(p.dias)*6
    serie = fechamentos[-(n+1):]
    if len(serie) != n+1:
        raise ValueError("Histórico insuficiente para a janela configurada.")
    retornos = [log(b/a) for a, b in zip(serie, serie[1:])]
    vol = stdev(retornos)*sqrt(6)*100
    if not isfinite(vol):
        raise ValueError("Volatilidade inválida.")
    return max(p.faixa_min, D(str(vol))*p.fator_vol)


def avaliar(p, *, btc, caixa, medio, referencia, preco, fechamento, banda):
    btc, caixa, medio, referencia, preco, fechamento, banda = map(
        numero, (btc, caixa, medio, referencia, preco, fechamento, banda))
    if min(btc, caixa) < 0 or min(medio, referencia, preco, fechamento, banda) <= 0:
        raise ValueError("Saldos ou referências inválidos.")
    odds = (100-p.peso_base)/p.peso_base
    expoente = (((100-p.peso_alta)/p.peso_alta)/odds).ln()/p.multiplo.ln()
    alvo = 1/(1+odds*(preco/medio)**expoente)
    delta = alvo*(btc*preco+caixa)-btc*preco
    piso, teto = referencia*(1-banda/CEM), referencia*(1+banda/CEM)
    taxa = p.taxa/CEM
    ordem = ZERO
    motivo = "Aguardar cruzamento da faixa e desvio da alocação."
    if max(fechamento, preco) <= piso and delta > 0:
        livre = max(ZERO, caixa-p.reserva)
        ordem = min(delta/(1+alvo*taxa), livre*p.compra_pct/CEM/(1+taxa))
        motivo = "Compra limitada pelo alvo, caixa protegido e limite por compra."
    elif min(fechamento, preco) >= teto and delta < 0:
        disponivel = max(ZERO, btc-p.btc_protegido)
        ordem = -min(-delta/(1-alvo*taxa), disponivel*preco*p.venda_pct/CEM)
        motivo = "Venda limitada pelo alvo, BTC protegido e limite por venda."
    quantidade = (abs(ordem)/preco).quantize(D(".00000001"), rounding=ROUND_DOWN)
    if quantidade*preco < p.minimo:
        if motivo.startswith(("Compra", "Venda")):
            motivo = "Limites atingidos ou valor abaixo do mínimo configurado."
        quantidade = ZERO
    lado = ("Comprar" if ordem > 0 else "Vender") if quantidade else "Aguardar"
    return lado, quantidade, alvo*CEM, piso, teto, motivo
