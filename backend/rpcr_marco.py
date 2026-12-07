"""Opening checkpoint exclusive to RPCR; never modifies the financial ledger."""
from datetime import datetime, timezone
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
from backend.estrategia_btc import numero
from backend.estrategia_monitor import gravar_json
from backend.operation_integrity import validar_campos
from backend.trading_fees import taxa_da_operacao, taxa_informada

MARCO_RPCR = "estrategia-rpcr-marcos-v1.json"
FORMATO = "RPCR-MARCO-1"
ZERO = D(0)
DATA = "%Y-%m-%d %H:%M:%S"

def hash_dados(value):
    return sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(",",":"),default=str).encode("utf-8")).hexdigest()

def capturar(dm):
    ops=dm.carregar_operacoes_precisas()
    outros=[dm.carregar_posicoes_iniciais(),dm.carregar_posicoes_externas(),dm.carregar_movimentos_custodia()]
    return ops,hash_dados(outros)

def validar_marco(item):
    try:
        q,c=numero(item["btc"]),numero(item["usdt"])
        pm=None if item["pm"] is None else numero(item["pm"])
        if min(q,c)<ZERO or (q>ZERO and (pm is None or pm<=ZERO)) or (not q and pm is not None):
            raise ValueError("BTC positivo exige preço médio documentado; saldos não podem ser negativos.")
        if not q and not c: raise ValueError("Informe pelo menos um saldo positivo.")
        if not 3<=len(item["custodia"].strip())<=120 or not 8<=len(item["evidencia"].strip())<=500:
            raise ValueError("Informe custódia e referência de evidência.")
        if type(item["quantidade_operacoes"]) is not int or item["quantidade_operacoes"]<0:
            raise ValueError("Contagem do diário inválida.")
        for key in ("prefixo_sha256","outros_sha256"):
            if len(item[key])!=64 or any(ch not in "0123456789abcdef" for ch in item[key]):
                raise ValueError("Identidade do diário inválida.")
        datetime.strptime(item["data_local"],DATA)
        if datetime.fromisoformat(item["utc"]).tzinfo is None: raise ValueError("Data UTC inválida.")
    except (KeyError,TypeError,AttributeError) as exc:
        raise ValueError("Marco operacional incompleto.") from exc
    return q,c,pm

def carregar_marcos(pasta):
    path=Path(pasta)/MARCO_RPCR
    if path.is_symlink(): raise ValueError("Arquivo de marcos inválido.")
    try: data=json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError: return []
    if not isinstance(data,dict) or data.get("formato")!=FORMATO: raise ValueError("Arquivo de marcos inválido.")
    history=data.get("historico")
    if not isinstance(history,list) or not history: raise ValueError("Histórico de marcos inválido.")
    for i,item in enumerate(history,1):
        if not isinstance(item,dict) or item.get("revisao")!=i: raise ValueError("Revisão do marco inválida.")
        validar_marco(item)
    return history

def salvar_marco(dm,*,btc,usdt,pm,custodia,evidencia,captura_confirmada):
    ops,outros=capturar(dm)
    if (ops,outros)!=captura_confirmada:
        raise ValueError("Diário ou custódias alterados durante a conferência. Reabra e confira os saldos.")
    agora=datetime.now().astimezone()
    corte=agora.strftime(DATA)
    if any(str(op["Data"])>corte for op in ops): raise ValueError("Há lançamento futuro no diário.")
    q,c=numero(btc),numero(usdt)
    medio=None if pm is None or not str(pm).strip() else numero(pm)
    pasta=dm._store.diretorio
    history=carregar_marcos(pasta)
    item=dict(revisao=len(history)+1,btc=str(q),usdt=str(c),pm=None if medio is None else str(medio),
              custodia=custodia.strip(),evidencia=evidencia.strip(),utc=agora.astimezone(timezone.utc).isoformat(),
              data_local=corte,quantidade_operacoes=len(ops),prefixo_sha256=hash_dados(ops),outros_sha256=outros)
    validar_marco(item)
    gravar_json(Path(pasta)/MARCO_RPCR,{"formato":FORMATO,"historico":history+[item]})
    return item

def calcular_marco(item,captura):
    q,c,pm=validar_marco(item)
    ops,outros=captura
    n=item["quantidade_operacoes"]
    if len(ops)<n or hash_dados(ops[:n])!=item["prefixo_sha256"]:
        raise ValueError("Diário anterior ao marco foi editado. Confirme novamente os saldos operacionais.")
    if outros!=item["outros_sha256"]:
        raise ValueError("Saldos iniciais ou custódias mudaram. Confirme novamente os saldos operacionais.")
    custo=q*pm if q else ZERO
    for idx,op in enumerate(ops[n:],n+1):
        validar_campos(op,idx)
        if op["Data"]<=item["data_local"]: raise ValueError(f"Operação {idx} anterior ou simultânea ao marco. Confirme novamente os saldos.")
        if op["Data"]>datetime.now().strftime(DATA): raise ValueError(f"Operação {idx} futura.")
    for idx,op in sorted(enumerate(ops[n:],n+1),key=lambda pair:pair[1]["Data"]):
        moeda,tipo=op["Moeda"],op["Operacao"]
        if moeda=="USDC": continue
        valor,qtd=numero(op["Valor_USDT"]),numero(op["Quantidade"])
        if moeda=="USDT":
            c+=valor if tipo=="compra" else -valor
        else:
            if not taxa_informada(op):
                raise ValueError(f"Operação {idx} ({moeda}): informe a taxa USDT, inclusive zero explícito, ou reconfirme o marco.")
            taxa=taxa_da_operacao(op)
            if tipo=="compra":
                c-=valor+taxa
                if moeda=="BTC":
                    q+=qtd
                    custo+=valor+taxa
            else:
                c+=valor-taxa
                if moeda=="BTC":
                    if qtd>q: raise ValueError(f"Operação {idx}: venda BTC supera a posição do marco.")
                    custo-=qtd*(custo/q)
                    q-=qtd
                    if not q: custo=ZERO
        if c<ZERO: raise ValueError(f"Operação {idx}: caixa USDT negativo após o marco.")
    return q,c,custo/q if q else None
