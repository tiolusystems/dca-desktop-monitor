"""Adaptadores do monitor: diário operacional local e candles públicos já fechados."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from urllib.request import urlopen

from backend.estrategia_btc import numero

PERIODO = 4*60*60*1000


def gravar_json(path, dados):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as arq:
        temp = Path(arq.name)
        try:
            json.dump(dados, arq, ensure_ascii=False)
            arq.flush()
            os.fsync(arq.fileno())
        finally:
            arq.close()
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def carteira(dm, engine, incluir_caixa_externo=False):
    ops = dm.carregar_operacoes_precisas()
    iniciais = dm.carregar_posicoes_iniciais()
    # O financeiro operacional liquida vendas de todos os ativos em USDT.
    # Custódias externas (inclusive cold wallet) não são saldo negociável.
    port = engine.calcular_portfolio(ops, {}, saldos_iniciais=iniciais)
    btc = port.get("BTC", {})
    total = port.get("totais", {})
    caixa = numero(total.get("caixa_usdt", 0))
    if incluir_caixa_externo:
        from backend.custody_ledger import apurar_custodia
        externos = apurar_custodia(dm.carregar_posicoes_externas(), dm.carregar_movimentos_custodia())
        caixa += sum(numero(lote["Quantidade"]) for lote in externos["saldos"] if lote["Moeda"] == "USDT")
    qtd = numero(btc.get("quantidade_final", 0))
    medio = btc.get("pmc_final")
    if btc.get("conciliado") is False:
        medio = None
    trades = sorted((r for r in ops if r["Moeda"] == "BTC"), key=lambda r: r["Data"])
    ultima = trades[-1] if trades else None
    ref = ultima["Preco"] if ultima else medio
    chave = [len(trades), ultima["Data"] if ultima else "abertura", str(ref)]
    return qtd, caixa, medio, ref, chave


class Mercado4h:
    def __init__(self):
        self.chave = self.serie = None

    def fechamentos(self, dias):
        bloco = int(time.time()*1000)//PERIODO
        n = int(dias)*6+1
        if self.chave != (bloco, n):
            fim = bloco*PERIODO-1
            url = ("https://api.binance.com/api/v3/klines?symbol=BTCUSDT"
                   f"&interval=4h&limit={n}&endTime={fim}")
            with urlopen(url, timeout=8) as resposta:
                rows = json.load(resposta)
            esperados = list(range((bloco-n)*PERIODO, bloco*PERIODO, PERIODO))
            if not isinstance(rows, list) or [r[0] for r in rows] != esperados:
                raise ValueError("Série de 4h incompleta ou desatualizada.")
            serie = [numero(r[4]) for r in rows]
            if min(serie) <= 0:
                raise ValueError("Fechamento inválido.")
            self.chave, self.serie = (bloco, n), serie
        return self.serie
