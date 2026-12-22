"""Execuções da engine sobre evidências privadas, sem escrita nos provedores."""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import re
from uuid import uuid4
from pari_models.reconciliation import ReconciliationRequest
from pari_sdk.contracts import ConnectorError
from .accounting_engine import reconcile
from .extraction import extract, MAX_DOCUMENT
from .ocr import windows_ocr


def now():return datetime.now(timezone.utc).isoformat()
def encode(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,default=lambda v:v.isoformat())


class ReconciliationService:
    def __init__(self,db,directory,*,company,audit):
        self.db,self.directory,self.company,self.audit=db,Path(directory),company,audit
        db.executescript('''
          CREATE TABLE IF NOT EXISTS engine_inputs (
            id TEXT PRIMARY KEY,source_instance_id TEXT NOT NULL,company_code TEXT NOT NULL,
            name TEXT NOT NULL,sha256 TEXT NOT NULL,size INTEGER NOT NULL,created_at TEXT NOT NULL,
            UNIQUE(source_instance_id,company_code,sha256,name)
          );
          CREATE TABLE IF NOT EXISTS engine_runs (
            id TEXT PRIMARY KEY,source_instance_id TEXT NOT NULL,company_code TEXT NOT NULL,tax_id TEXT NOT NULL,
            request_json TEXT NOT NULL,state TEXT NOT NULL,result_json TEXT,error_code TEXT,
            processed INTEGER NOT NULL,total INTEGER NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL
          );
          CREATE UNIQUE INDEX IF NOT EXISTS engine_one_pending ON engine_runs(source_instance_id,company_code)
            WHERE state IN ('queued','running');
          CREATE TABLE IF NOT EXISTS engine_input_sources (
            input_id TEXT NOT NULL,provider TEXT NOT NULL,source_id TEXT NOT NULL,external_id TEXT NOT NULL,
            locator TEXT NOT NULL,source_version TEXT NOT NULL,
            PRIMARY KEY(input_id,provider,source_id,external_id,locator,source_version)
          );
          CREATE TABLE IF NOT EXISTS engine_checkpoints(run_id TEXT PRIMARY KEY,documents_json TEXT NOT NULL,next_index INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS engine_parts(run_id TEXT NOT NULL,ordinal INTEGER NOT NULL,facts_json TEXT NOT NULL,extraction_json TEXT NOT NULL,PRIMARY KEY(run_id,ordinal));
          CREATE TABLE IF NOT EXISTS engine_parse_cache(tax_id TEXT NOT NULL,sha256 TEXT NOT NULL,version TEXT NOT NULL,parsed_json TEXT NOT NULL,PRIMARY KEY(tax_id,sha256,version));
        ''')

    @staticmethod
    def keys(p,required,optional=frozenset()):
        if not isinstance(p,dict) or not required<=p.keys() or set(p)-required-optional:raise ValueError('Campos da conciliação inválidos.')

    def scope(self,p):return self.company(p['source_instance_id'],p['company_code'])

    def recover(self):
        cutoff=(datetime.now(timezone.utc)-timedelta(minutes=3)).isoformat()
        self.db.execute("UPDATE engine_runs SET state='interrupted',error_code='ENGINE_INTERRUPTED',updated_at=? WHERE state='running' AND updated_at<?",(now(),cutoff))

    def ingest(self,p):
        self.keys(p,{'source_instance_id','company_code','id','name','sha256','size'},{'origin'})
        self.scope(p)
        if not isinstance(p['name'],str) or not re.fullmatch(r'[^\\/:*?"<>|\x00-\x1f]{1,200}',p['name']):raise ValueError('Nome inválido.')
        if not isinstance(p['id'],str) or not re.fullmatch(r'[a-f0-9-]{36}',p['id']):raise ValueError('Referência inválida.')
        if type(p['size']) is not int or not 0<p['size']<=MAX_DOCUMENT:raise ValueError('Arquivo excede o limite.')
        content=self.read(self.directory/'EngineIncoming'/(p['id']+'.bin'),p['sha256'],p['size'])
        # Uma importação não executa conteúdo; o parser roda somente no worker.
        if not content:raise ValueError('Arquivo vazio.')
        existing=self.db.execute('SELECT id FROM engine_inputs WHERE source_instance_id=? AND company_code=? AND sha256=? AND name=?',
            (p['source_instance_id'],p['company_code'],p['sha256'],p['name'])).fetchone()
        origin=p.get('origin')
        if origin is not None:
            self.keys(origin,{'provider','source_id','external_id','locator'})
            if origin['provider'] not in {'accounting','nibo-mcp'} or any(not isinstance(origin[k],str) or not 1<=len(origin[k])<=512 or any(ord(c)<32 for c in origin[k]) for k in ['source_id','external_id','locator']):raise ValueError('Origem inválida.')
            if origin['source_id']!=p['source_instance_id'] and not self.db.execute('SELECT 1 FROM connector_instances WHERE id=? AND enabled=1',(origin['source_id'],)).fetchone():raise ValueError('Fonte de origem indisponível.')
        identifier=existing['id'] if existing else p['id']
        if not existing:self.db.execute('INSERT INTO engine_inputs VALUES(?,?,?,?,?,?,?)',(identifier,p['source_instance_id'],p['company_code'],p['name'],p['sha256'],p['size'],now()))
        if origin:self.db.execute('INSERT OR IGNORE INTO engine_input_sources VALUES(?,?,?,?,?,?)',(identifier,origin['provider'],origin['source_id'],origin['external_id'],origin['locator'],p['sha256']))
        self.audit('engine.input.imported',identifier)
        return {'id':identifier,'duplicate':bool(existing)}

    def read(self,path,digest,size):
        if not isinstance(digest,str) or not re.fullmatch(r'[a-f0-9]{64}',digest):raise ValueError('Hash inválido.')
        stat=path.lstat()
        if path.is_symlink() or not path.is_file() or stat.st_nlink!=1 or stat.st_size!=size or not 0<size<=MAX_DOCUMENT:raise ValueError('Arquivo privado inválido.')
        with path.open('rb') as file:content=file.read(MAX_DOCUMENT+1)
        if len(content)!=size or hashlib.sha256(content).hexdigest()!=digest:raise ValueError('Integridade documental não confirmada.')
        return content

    def queue(self,p):
        self.keys(p,{'source_instance_id','company_code','years'},{'bank_accounts'})
        if not isinstance(p['years'],list) or not isinstance(p.get('bank_accounts',[]),list):raise ValueError('Seleção inválida.')
        request=ReconciliationRequest(source_instance_id=p['source_instance_id'],company_code=p['company_code'],years=tuple(p['years']),bank_accounts=tuple(p.get('bank_accounts',[])))
        company=self.scope(p)
        self.recover()
        existing=self.db.execute("SELECT id FROM engine_runs WHERE source_instance_id=? AND company_code=? AND state IN ('queued','running')",(p['source_instance_id'],p['company_code'])).fetchone()
        if existing:raise ValueError('Já existe conciliação em andamento para esta empresa.')
        identifier=str(uuid4())
        self.db.execute('INSERT INTO engine_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(identifier,p['source_instance_id'],p['company_code'],company['tax_id'],encode(asdict(request)),'queued',None,None,0,0,now(),now()))
        self.audit('engine.run.queued',identifier)
        return {'id':identifier,'state':'queued'}

    def inputs(self,job):
        args=(job['source_instance_id'],job['company_code'])
        documents=[]
        for r in self.db.execute('SELECT * FROM engine_inputs WHERE source_instance_id=? AND company_code=? ORDER BY id',args):
            documents.append({'id':r['id'],'name':r['name'],'sha256':r['sha256'],'size':r['size'],'path':self.directory/'EngineIncoming'/(r['id']+'.bin'),'source':'imported'})
        for r in self.db.execute('SELECT * FROM staged_documents WHERE source_instance_id=? AND company_code=? ORDER BY id',args):
            names=[row[0] for row in self.db.execute('SELECT resource_id FROM staged_document_sources WHERE document_id=? ORDER BY id',(r['id'],))]
            # O nome é só indicação de parser; o caminho vem do hash privado fixo.
            suffix=Path(names[0]).suffix if names else ''
            documents.append({'id':r['id'],'name':r['sha256']+suffix,'sha256':r['sha256'],'size':r['size'],'path':self.directory/'Documents'/r['sha256'][:2]/(r['sha256']+'.blob'),'source':'repository'})
        for r in self.db.execute('SELECT * FROM fiscal_documents WHERE tax_id=? ORDER BY nsu',(job['tax_id'],)):
            documents.append({'id':r['id'],'name':r['sha256']+'.xml','sha256':r['sha256'],'size':r['size'],'path':self.directory/'FiscalDocuments'/(r['sha256']+'.xml'),'source':'fiscal'})
        if len(documents)>1000:raise ValueError('Mais de mil documentos; delimite a preparação por período antes de executar.')
        return documents

    def run(self,p,*,source_gaps=None,incremental=False,cancel_check=None,extract_only=False):
        if incremental:
            from .engine_incremental import run_incremental
            return run_incremental(self,p,source_gaps=source_gaps,cancel_check=cancel_check,extract_only=extract_only)
        self.keys(p,{'id'})
        row=self.db.execute('SELECT * FROM engine_runs WHERE id=?',(p['id'],)).fetchone()
        if not row:raise ValueError('Conciliação não localizada.')
        job=dict(row)
        if job['state']!='queued':return {'id':job['id'],'state':job['state']}
        self.scope(job)
        if self.db.execute("UPDATE engine_runs SET state='running',updated_at=? WHERE id=? AND state='queued'",(now(),job['id'])).rowcount!=1:raise ValueError('Conciliação já iniciada.')
        try:
            request_data=json.loads(job['request_json'])
            request=ReconciliationRequest(**{**request_data,'years':tuple(request_data['years']),'bank_accounts':tuple(request_data['bank_accounts'])})
            documents=self.inputs(job);facts=[];extractions=[];gaps=[]
            self.db.execute('UPDATE engine_runs SET total=? WHERE id=?',(len(documents),job['id']))
            for index,doc in enumerate(documents,1):
                try:
                    content=self.read(doc['path'],doc['sha256'],doc['size'])
                    parsed=extract(content,name=doc['name'],tax_id=job['tax_id'],document_id=doc['id'],source_id=job['source_instance_id'],ocr=windows_ocr)
                    facts.extend(parsed.pop('facts'))
                    parsed['pages']=[{'page':r['page'],'method':r['method'],'text':r['text'][:4000],**({'confidence':r['confidence']} if 'confidence' in r else {})} for r in parsed.get('pages',[])]
                except Exception as error:
                    parsed={'status':'blocked','error_code':error.code if isinstance(error,ConnectorError) else 'DOCUMENT_EXTRACTION_FAILED'}
                origins=[dict(r) for r in self.db.execute('SELECT repository_id,resource_id,source_version FROM staged_document_sources WHERE document_id=?',(doc['id'],))] if doc['source']=='repository' else [dict(r) for r in self.db.execute('SELECT provider,source_id,external_id,locator,source_version FROM engine_input_sources WHERE input_id=?',(doc['id'],))]
                extractions.append({'document_id':doc['id'],'sha256':doc['sha256'],'source':doc['source'],'origins':origins,**parsed})
                if parsed['status'] not in {'parsed','third-party'}:gaps.append('Documento '+doc['id']+': '+parsed['status'])
                if len(facts)>100000:raise ValueError('Limite de fatos excedido.')
                self.db.execute('UPDATE engine_runs SET processed=?,updated_at=? WHERE id=?',(index,now(),job['id']))
            company=self.scope(job)
            if company['tax_id']!=job['tax_id']:raise ValueError('Empresa alterada durante a execução.')
            # A engine da S05 não afirma que o snapshot local esgota fontes remotas.
            if source_gaps is None:gaps.append('Cobertura de todas as fontes remotas ainda não comprovada pelo coordenador; execução restrita às evidências disponíveis.')
            else:gaps.extend(source_gaps)
            result=reconcile(facts,request,company_tax_id=job['tax_id'],source_gaps=gaps)
            result.update(request=request_data,company_tax_id=job['tax_id'],extractions=extractions,remote_collection='not-executed' if source_gaps is None else 'workflow-reviewed',checked_at=now())
            encoded=encode(result)
            if len(encoded.encode())>24*1024*1024:raise ValueError('Resultado excede o limite.')
            self.db.execute("UPDATE engine_runs SET state='succeeded',result_json=?,updated_at=? WHERE id=?",(encoded,now(),job['id']))
            self.audit('engine.run.finished',job['id'],result['status'])
            return {'id':job['id'],'state':'succeeded','accounting_status':result['status']}
        except Exception:
            self.db.execute("UPDATE engine_runs SET state='blocked',error_code='ENGINE_EXECUTION_FAILED',updated_at=? WHERE id=?",(now(),job['id']))
            self.audit('engine.run.blocked',job['id'])
            return {'id':job['id'],'state':'blocked','error_code':'ENGINE_EXECUTION_FAILED'}

    def snapshot(self,p):
        self.keys(p,{'source_instance_id','company_code'})
        self.scope(p)
        self.recover()
        rows=[]
        for row in self.db.execute('SELECT id,state,processed,total,error_code,request_json,created_at,result_json FROM engine_runs WHERE source_instance_id=? AND company_code=? ORDER BY created_at DESC LIMIT 20',(p['source_instance_id'],p['company_code'])):
            item=dict(row);result=json.loads(item.pop('result_json') or 'null');item['request']=json.loads(item.pop('request_json'))
            if result:
                item['result']={k:result[k] for k in ['status','duplicates_merged','conflicts','bank_movements','matched_bank_movements']}
                detailed=len(rows)==0
                item['result']['months']=result['months'][:120] if detailed else []
                item['result']['findings']=[{**f,'fact_ids':f['fact_ids'][:20]} for f in result['findings'][:100]] if detailed else []
                item['result']['extractions']=[{k:r[k] for k in ['document_id','status']} for r in result['extractions'][:100]] if detailed else []
                item['result']['limited']=not detailed or len(result['months'])>120 or any(len(result[k])>100 for k in ['findings','extractions'])
                item['result']['fact_count']=len(result['facts'])
            rows.append(item)
        inputs=[dict(r) for r in self.db.execute('SELECT id,name,size,sha256 FROM engine_inputs WHERE source_instance_id=? AND company_code=? ORDER BY created_at DESC LIMIT 100',(p['source_instance_id'],p['company_code']))]
        return {'runs':rows,'inputs':inputs,'scope':'available-evidence','remote_collection':'not-executed'}

    def report(self,p):
        self.keys(p,{'source_instance_id','company_code','id'})
        self.scope(p)
        row=self.db.execute('SELECT result_json FROM engine_runs WHERE id=? AND source_instance_id=? AND company_code=?',(p['id'],p['source_instance_id'],p['company_code'])).fetchone()
        if not row or not row[0]:raise ValueError('Resultado ainda indisponível.')
        return {'id':p['id'],'report':json.loads(row[0]),'accounting_approved':False}

    def report_file(self,p):
        result=self.report(p)
        if not re.fullmatch(r'[a-f0-9-]{36}',p['id']):raise ValueError('Referência inválida.')
        content=encode(result).encode('utf-8')
        if len(content)>25*1024*1024:raise ValueError('Relatório excede o limite.')
        folder=self.directory/'EngineReports';folder.mkdir(exist_ok=True)
        target=folder/(p['id']+'.json')
        if not target.exists():
            with target.open('xb') as file:file.write(content)
        digest=hashlib.sha256(content).hexdigest()
        # Leitura delimitada própria: relatórios podem superar o limite de um documento.
        if target.is_symlink() or target.stat().st_size!=len(content) or target.stat().st_nlink!=1:raise ValueError('Relatório privado inválido.')
        with target.open('rb') as file:stored=file.read(25*1024*1024+1)
        if hashlib.sha256(stored).hexdigest()!=digest:raise ValueError('Relatório alterado.')
        return {'id':p['id'],'size':len(content),'sha256':digest,'accounting_approved':False}
