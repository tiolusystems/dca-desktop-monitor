"""Persistência local versionada. Nenhuma alteração no diário financeiro."""
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from backend.estrategia_monitor import gravar_json
from backend.estrategia_rpcr import PoliticaRPCR, REGIMES, VERSAO
from backend.estrategia_btc import numero

CONFIG_RPCR = "estrategia-rpcr-v2.json"
ULTIMA_RPCR = "estrategia-rpcr-ultima-v2.json"
AUDITORIA_RPCR = "estrategia-rpcr-decisoes-v2.jsonl"

def agora():
    return datetime.now(timezone.utc).isoformat()

def serializar(obj):
    return json.loads(json.dumps(obj, default=str, ensure_ascii=False))

class EstadoRPCR:
    def __init__(self, pasta):
        self.arquivo = Path(pasta)/CONFIG_RPCR
        self.ultima = Path(pasta)/ULTIMA_RPCR
        self.auditoria = Path(pasta)/AUDITORIA_RPCR
        self.historico = []
        self.politica = None
        self.regime = None
        try:
            dados = json.loads(self.arquivo.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        if dados.get("modelo") != VERSAO or not dados.get("historico"):
            raise ValueError("Histórico de parâmetros inválido.")
        self.historico = dados["historico"]
        for i, item in enumerate(self.historico, 1):
            if item["revisao"] != i or item["regime"] not in REGIMES:
                raise ValueError("Revisão ou regime inválido.")
            datetime.fromisoformat(item["utc"])
            PoliticaRPCR.ler(item["politica"])
        atual = self.historico[-1]
        self.politica = PoliticaRPCR.ler(atual["politica"])
        self.regime = atual["regime"]

    def salvar(self, politica, regime):
        if regime not in REGIMES:
            raise ValueError("Escolha o regime antes de aplicar.")
        politica = PoliticaRPCR.ler(asdict(politica))
        item = {"revisao": len(self.historico)+1, "utc": agora(),
                "regime": regime, "politica": serializar(asdict(politica))}
        novo = self.historico+[item]
        gravar_json(self.arquivo, {"modelo": VERSAO, "historico": novo})
        self.historico, self.politica, self.regime = novo, politica, regime

    def registrar(self, revisao, entradas, decisao, evento="indicacao"):
        import os
        snapshot = serializar({"modelo": VERSAO, "revisao": revisao,
                              "entradas": entradas, "decisao": asdict(decisao),
                              "evento": evento})
        try:
            anterior = json.loads(self.ultima.read_text(encoding="utf-8"))
        except FileNotFoundError:
            anterior = {}
        if anterior.get("snapshot") == snapshot and evento == "indicacao":
            return
        linha = {"utc": agora(), "snapshot": snapshot}
        self.auditoria.parent.mkdir(parents=True, exist_ok=True)
        with self.auditoria.open("a", encoding="utf-8") as arq:
            arq.write(json.dumps(linha, ensure_ascii=False)+"\n")
            arq.flush()
            os.fsync(arq.fileno())
        gravar_json(self.ultima, linha)

def carteira_rpcr(dm, engine, incluir_externo=False, *, com_origem=False):
    from backend.rpcr_marco import carregar_marcos, capturar, calcular_marco
    pasta=Path(dm._store.diretorio)
    marcos=carregar_marcos(pasta)
    if marcos:
        if incluir_externo:
            raise ValueError("Marco já inclui o caixa declarado disponível. Desative USDT externo nos Parâmetros.")
        marco=marcos[-1]
        valores=calcular_marco(marco,capturar(dm))
        origem={"tipo":"marco_declarado","revisao":marco["revisao"],"utc":marco["utc"],"custodia":marco["custodia"]}
        return (*valores,origem) if com_origem else valores
    if (pasta/"evidencias"/"historico-ativo.json").exists():
        raise ValueError("Histórico integral não certifica saldo operacional. Use Confirmar saldos na aba Estratégia BTC.")
    from backend.custody_ledger import apurar_custodia
    ops = dm.carregar_operacoes_precisas()
    iniciais = dm.carregar_posicoes_iniciais()
    port = engine.calcular_portfolio(ops, {}, saldos_iniciais=iniciais)
    total = port.get("totais", {})
    btc = port.get("BTC", {})
    if total.get("pendencias_conciliacao") or btc.get("conciliado") is False:
        pendencias=total.get("pendencias_conciliacao") or []
        moedas=", ".join(sorted({p["moeda"] for p in pendencias})) or "BTC"
        raise ValueError(f"Diário não conciliado ({moedas}); pode afetar BTC ou USDT. Use Confirmar saldos.")
    q = numero(btc.get("quantidade_final", 0))
    c = numero(total.get("caixa_usdt", 0))
    if incluir_externo:
        ext = apurar_custodia(dm.carregar_posicoes_externas(), dm.carregar_movimentos_custodia())
        if not ext["resultado_completo"]:
            raise ValueError("Custódia externa não conciliada.")
        c += sum((numero(x["Quantidade"]) for x in ext["saldos"]
                  if str(x["Moeda"]).upper()=="USDT"), numero(0))
    valores=(q,c,btc.get("pmc_final"))
    return (*valores,{"tipo":"diario_operacional"}) if com_origem else valores
