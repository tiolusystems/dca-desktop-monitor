"""Portable verified DCA recovery into a NEW directory; never overwrite data."""
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import zipfile
from backend.backup_sqlite import criar_backup_sqlite, publicar_arquivo_exclusivo
from backend.database_identity import validar_banco_dca

from backend.rpcr_estado import AUDITORIA_RPCR, CONFIG_RPCR, ULTIMA_RPCR
from backend.rpcr_marco import MARCO_RPCR, carregar_marcos
from backend.ciclo_estado import ARQUIVO_CICLO, ler_estado

CONFIGS=('app-settings.json','user-config.json',CONFIG_RPCR,ULTIMA_RPCR,MARCO_RPCR,ARQUIVO_CICLO)
RPCR_FILES=(CONFIG_RPCR,ULTIMA_RPCR,AUDITORIA_RPCR,MARCO_RPCR,ARQUIVO_CICLO)
ALLOWED={'portfolio.sqlite3','original.csv',*CONFIGS,AUDITORIA_RPCR}
HIST_POINTER='evidencias/historico-ativo.json'
HIST_SHA=re.compile(r'^[0-9a-f]{64}$')
HIST_FILE=re.compile(r'^evidencias/historico-[0-9a-f]{64}\.(csv|json)$')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def _historico_ativo_para_pacote(diretorio):
    """Backup active immutable evidence; the derived SQLite is rebuilt on restore.

    Never silently omit an active history if its verification fails.
    """
    from backend.historical_activation import carregar_historico_ativo
    folder=Path(diretorio).resolve()
    fonte=carregar_historico_ativo(folder)
    if fonte is None:
        return {}
    chave=fonte.stem.removeprefix('historico-')
    if not HIST_SHA.fullmatch(chave):
        raise RuntimeError('Identificador de histórico inválido.')
    nomes=(HIST_POINTER, f'evidencias/historico-{chave}.csv',
           f'evidencias/historico-{chave}.json')
    dados={}
    for nome in nomes:
        arquivo=folder/nome
        if arquivo.is_symlink() or not arquivo.is_file():
            raise RuntimeError('Evidência histórica ativa não é arquivo regular.')
        dados[nome]=arquivo.read_bytes()
    if digest(dados[nomes[1]])!=chave:
        raise RuntimeError('Histórico ativo mudou durante o backup.')
    if carregar_historico_ativo(folder)!=fonte or any(
            (folder/nome).read_bytes()!=dados[nome] for nome in nomes):
        raise RuntimeError('Evidência histórica mudou durante o backup.')
    return dados


def _restaurar_historico_no_staging(stage, nomes):
    """Rebuild separate documentary SQLite from verified archived source."""
    # O leitor ativo retorna caminhos resolvidos. No Windows, o diretorio
    # temporario pode ter representacao diferente da rota canonica; comparar
    # ambos sem normalizar gera falso erro de restauracao.
    stage=Path(stage).resolve()
    historicos={nome for nome in nomes if nome.startswith('evidencias/')}
    if not historicos:
        return
    if HIST_POINTER not in historicos:
        raise RuntimeError('Pacote histórico sem marcador de ativação.')
    try:
        marcador=json.loads((stage/HIST_POINTER).read_text(encoding='utf-8'))
        chave=marcador['sha256']
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError('Marcador histórico de recuperação inválido.') from exc
    if not isinstance(chave,str) or not HIST_SHA.fullmatch(chave):
        raise RuntimeError('SHA do histórico de recuperação inválido.')
    esperados={HIST_POINTER, f'evidencias/historico-{chave}.csv',
               f'evidencias/historico-{chave}.json'}
    if historicos!=esperados:
        raise RuntimeError('Pacote histórico incompleto ou com fonte inesperada.')
    from backend.historical_store import construir_livro_documental
    from backend.historical_activation import carregar_historico_ativo
    fonte=stage/f'evidencias/historico-{chave}.csv'
    construir_livro_documental(fonte,stage)
    if carregar_historico_ativo(stage)!=fonte:
        raise RuntimeError('Histórico recuperado não passou na validação.')


def _validar_auditoria_rpcr(content):
    for linha in content.decode('utf-8').split('\n'):
        if linha:
            json.loads(linha)



def exportar_pacote(banco,destino):
    db=Path(banco).resolve();out=Path(destino).resolve()
    if out.exists():raise RuntimeError('Pacote de destino já existe; não sobrescrever.')
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent,prefix='.dca-package-') as tmp:
        tmp=Path(tmp);snapshot=criar_backup_sqlite(db,tmp)
        copied=Path(snapshot['backup']);identity=validar_banco_dca(copied)
        data={'portfolio.sqlite3':copied.read_bytes()}
        with closing(sqlite3.connect(copied)) as conn:
            origins=conn.execute('SELECT sha256,caminho_backup FROM importacoes_legadas').fetchall()
        if len(origins)>1:raise RuntimeError('Proveniência CSV ambígua.')
        if origins:
            sha,path=origins[0];content=Path(path).read_bytes()
            if digest(content)!=sha:raise RuntimeError('CSV auditável divergente.')
            data['original.csv']=content
        for name in (*CONFIGS, AUDITORIA_RPCR):
            file=db.parent/name
            if name in RPCR_FILES and (file.is_symlink() or (file.exists() and not file.is_file())):
                raise RuntimeError('Arquivo local do RPCR inválido: '+name)
            if file.is_file():
                content=file.read_bytes()
                if name == AUDITORIA_RPCR:
                    _validar_auditoria_rpcr(content)
                else:
                    json.loads(content)
                if name == MARCO_RPCR: carregar_marcos(db.parent)
                if name == ARQUIVO_CICLO: ler_estado(db.parent)
                data[name]=content
        data.update(_historico_ativo_para_pacote(db.parent))
        manifest={'formato':'DCA-RECOVERY-1',**identity,
                  'gerado_em_utc':datetime.now(timezone.utc).isoformat(),
                  'arquivos':{n:digest(b) for n,b in data.items()}}
        temp=tmp/'bundle.zip'
        with zipfile.ZipFile(temp,'w',compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False))
            for name,content in data.items():archive.writestr(name,content)
        with temp.open('rb+') as stream:os.fsync(stream.fileno())
        publicar_arquivo_exclusivo(temp,out)
    return {'pacote':str(out),'sha256':digest(out.read_bytes()),'uuid':identity['uuid']}

def recuperar_pacote(pacote,destino):
    target=Path(destino).resolve()
    if target.exists():raise RuntimeError('Recuperação requer uma pasta NOVA.')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent,prefix='.dca-recover-') as tmp:
        stage=Path(tmp)
        with zipfile.ZipFile(pacote) as archive:
            names=archive.namelist()
            if (len(names)!=len(set(names))
                or any(name not in ALLOWED and name!='manifest.json'
                       and name!=HIST_POINTER and not HIST_FILE.fullmatch(name)
                       for name in names)
                or 'manifest.json' not in names
                or any(i.file_size>512*1024*1024 for i in archive.infolist())
                or sum(i.file_size for i in archive.infolist())>700*1024*1024):
                raise RuntimeError('Estrutura do pacote inválida.')
            manifest=json.loads(archive.read('manifest.json'))
            if manifest.get('formato')!='DCA-RECOVERY-1' or set(names)!=(set(manifest['arquivos'])|{'manifest.json'}):
                raise RuntimeError('Manifesto do pacote inválido.')
            for name,sha in manifest['arquivos'].items():
                content=archive.read(name)
                if digest(content)!=sha:raise RuntimeError('Hash divergente: '+name)
                arquivo=stage/name
                arquivo.parent.mkdir(parents=True,exist_ok=True)
                arquivo.write_bytes(content)
        _restaurar_historico_no_staging(stage,set(manifest['arquivos']))
        db=stage/'portfolio.sqlite3';identity=validar_banco_dca(db,carteira_esperada=manifest['uuid'],permitir_antigo=True)
        from backend.storage_sqlite import SCHEMA_VERSION, ArmazemSQLite
        if identity['schema'] < SCHEMA_VERSION:
            ArmazemSQLite(stage,None,auto_importar_legado=False)
            validar_banco_dca(db,carteira_esperada=manifest['uuid'])
        with closing(sqlite3.connect(db)) as conn:
            records=conn.execute('SELECT sha256 FROM importacoes_legadas').fetchall()
            if records:
                original=stage/'original.csv'
                if not original.is_file() or len(records)!=1 or digest(original.read_bytes())!=records[0][0]:
                    raise RuntimeError('Pacote sem CSV auditável obrigatório.')
                path=str(target/'original.csv')
                conn.execute('UPDATE importacoes_legadas SET caminho_origem=?,caminho_backup=?',(path,path));conn.commit()
        for name in CONFIGS:
            if (stage/name).exists():json.loads((stage/name).read_text(encoding='utf-8'))
        if (stage/MARCO_RPCR).exists(): carregar_marcos(stage)
        if (stage/ARQUIVO_CICLO).exists(): ler_estado(stage)
        if (stage/AUDITORIA_RPCR).exists():
            _validar_auditoria_rpcr((stage/AUDITORIA_RPCR).read_bytes())
        (stage/'data-identity.json').write_text(json.dumps(
            {'formato':'DCA-DATA-IDENTITY-1','banco':'portfolio.sqlite3','uuid':identity['uuid']}),encoding='utf-8')
        (stage/'recovery-receipt.json').write_text(json.dumps({'manifesto_original':manifest,
            'banco_remapeado_sha256':digest(db.read_bytes()),
            'nota':'Somente caminhos de proveniência remapeados; registros financeiros preservados.'},ensure_ascii=False),encoding='utf-8')
        target.mkdir()  # exclusive; never merge into an existing installation
        (target/"RECOVERY-INCOMPLETE").write_text("Recuperação ainda não concluída",encoding="utf-8")
        for file in stage.rglob('*'):
            if not file.is_file():continue
            relativo=file.relative_to(stage)
            destino_arquivo=target/relativo
            destino_arquivo.parent.mkdir(parents=True,exist_ok=True)
            with file.open('rb') as source,destino_arquivo.open('xb') as output:
                for chunk in iter(lambda:source.read(1024*1024),b''):output.write(chunk)
                output.flush();os.fsync(output.fileno())
        (target/"RECOVERY-INCOMPLETE").unlink()
    return {'diretorio':str(target),'uuid':identity['uuid'],'ativado':False}
