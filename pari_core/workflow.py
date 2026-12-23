"""Coordenador persistente: cada tick executa uma unidade real e retomável."""
from dataclasses import asdict
from datetime import date,datetime,timedelta,timezone
import hashlib,json,math
from uuid import uuid4
from pari_models.reconciliation import ReconciliationRequest
from pari_sdk.contracts import ConnectorError

SETTLED={'succeeded','blocked','skipped','waiting','needs_attention'}
def now():return datetime.now(timezone.utc).isoformat()
def packed(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))


class WorkflowService:
    def __init__(self,app):
        self.app=app;self.db=app.db
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS workflow_runs (
            id TEXT PRIMARY KEY,source_instance_id TEXT NOT NULL,company_code TEXT NOT NULL,tax_id TEXT NOT NULL,
            company_name TEXT NOT NULL,request_json TEXT NOT NULL,state TEXT NOT NULL,revision INTEGER NOT NULL,
            config_hash TEXT NOT NULL,input_hash TEXT NOT NULL,lease_token TEXT,lease_until TEXT,
            created_at TEXT NOT NULL,updated_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS workflow_nodes (
            id TEXT PRIMARY KEY,run_id TEXT NOT NULL,kind TEXT NOT NULL,label TEXT NOT NULL,
            source_id TEXT,dependencies_json TEXT NOT NULL,state TEXT NOT NULL,checkpoint_json TEXT NOT NULL,
            message TEXT NOT NULL,next_allowed TEXT,x REAL NOT NULL,y REAL NOT NULL,updated_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS workflow_events (
            id TEXT PRIMARY KEY,run_id TEXT NOT NULL,node_id TEXT,revision INTEGER NOT NULL,
            state TEXT NOT NULL,message TEXT NOT NULL,created_at TEXT NOT NULL
          );
          CREATE TABLE IF NOT EXISTS workflow_engine_links(engine_id TEXT PRIMARY KEY,run_id TEXT NOT NULL,revision INTEGER NOT NULL);
          CREATE TABLE IF NOT EXISTS workflow_metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS workflow_phase_artifacts(node_id TEXT PRIMARY KEY,run_id TEXT NOT NULL,artifact_json TEXT NOT NULL,checked_at TEXT NOT NULL);
        ''')
        self._preserve_legacy()
        from .folder_discovery import FolderDiscovery
        self.discovery=FolderDiscovery(self)
        from .source_survey import SourceSurvey
        self.survey=SourceSurvey(self)

    def _preserve_legacy(self):
        if self.db.execute("SELECT 1 FROM workflow_metadata WHERE key='legacy-imported'").fetchone():return
        self.db.execute('BEGIN IMMEDIATE')
        try:
            if not self.db.execute("SELECT 1 FROM workflow_metadata WHERE key='legacy-imported'").fetchone():
                for row in self.db.execute("SELECT * FROM engine_runs WHERE result_json IS NOT NULL ORDER BY created_at DESC LIMIT 100").fetchall():
                    result=json.loads(row['result_json']);identifier=str(uuid4())
                    company=self.db.execute('SELECT name FROM source_company_directory WHERE instance_id=? AND external_id=?',(row['source_instance_id'],row['company_code'])).fetchone()
                    name=company[0] if company else 'Conferência registrada'
                    self.db.execute('INSERT INTO workflow_runs VALUES(?,?,?,?,?,?,?,?,?,?,NULL,NULL,?,?)',
                        (identifier,row['source_instance_id'],row['company_code'],row['tax_id'],name,row['request_json'],'archived',1,'legacy','legacy',row['created_at'],row['updated_at']))
                    previous=[]
                    for index,(kind,label,state) in enumerate([('engine','Conferência registrada','succeeded'),('validation','Validação documental','succeeded' if result['status']=='PASS' and result['bank_movements']>0 else 'needs_attention'),('report','Relatório e evidências','succeeded')]):
                        node=str(uuid4())
                        self.db.execute('INSERT INTO workflow_nodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(node,identifier,kind,label,None,packed(previous),state,
                            packed({'engine_id':row['id'],'accounting_status':result['status']}),'Histórico preservado da engine; nenhuma coleta de fontes foi presumida.',None,index*320,100,row['updated_at']))
                        previous=[node]
                    self.db.execute('INSERT INTO workflow_engine_links VALUES(?,?,1)',(row['id'],identifier))
                self.db.execute("INSERT INTO workflow_metadata VALUES('legacy-imported','1')")
            self.db.execute('COMMIT')
        except Exception:self.db.execute('ROLLBACK');raise

    @staticmethod
    def keys(p,required,optional=frozenset()):
        if not isinstance(p,dict) or not required<=p.keys() or set(p)-required-optional:raise ValueError('Campos da automação inválidos.')

    def config_hash(self):
        values=[]
        for sql in ['SELECT id,connector_id,enabled FROM connector_instances ORDER BY id',
                    'SELECT instance_id,configuration_json FROM connector_configurations ORDER BY instance_id',
                    'SELECT id,provider,root_path,enabled,access_mode FROM document_repositories ORDER BY id',
                    'SELECT repository_id,folder_id,source_instance_id,company_code,enabled FROM repository_folder_mappings ORDER BY id',
                    'SELECT instance_id,profile_json FROM source_mapping_profiles ORDER BY instance_id']:
            values.append([list(r) for r in self.db.execute(sql)])
        return hashlib.sha256(packed(values).encode()).hexdigest()

    def input_hash(self,run):
        values=[];scope=(run['source_instance_id'],run['company_code'])
        for sql,args in [
            ('SELECT id,sha256 FROM staged_documents WHERE source_instance_id=? AND company_code=? ORDER BY id',scope),
            ('SELECT id,sha256 FROM engine_inputs WHERE source_instance_id=? AND company_code=? ORDER BY id',scope),
            ('SELECT s.document_id,s.repository_id,s.resource_id,s.source_version FROM staged_document_sources s JOIN staged_documents d ON d.id=s.document_id WHERE d.source_instance_id=? AND d.company_code=? ORDER BY s.document_id,s.repository_id,s.resource_id,s.source_version',scope),
            ('SELECT s.input_id,s.provider,s.source_id,s.external_id,s.locator,s.source_version FROM engine_input_sources s JOIN engine_inputs d ON d.id=s.input_id WHERE d.source_instance_id=? AND d.company_code=? ORDER BY s.input_id,s.provider,s.source_id,s.external_id',scope),
            ('SELECT id,sha256 FROM fiscal_documents WHERE tax_id=? ORDER BY id',(run['tax_id'],))]:
            values.append([list(r) for r in self.db.execute(sql,args)])
        return hashlib.sha256(packed(values).encode()).hexdigest()

    def row(self,identifier):
        row=self.db.execute('SELECT * FROM workflow_runs WHERE id=?',(identifier,)).fetchone()
        if not row:raise ValueError('Automação não localizada.')
        return dict(row)

    def event(self,run,node,state,message):
        self.db.execute('INSERT INTO workflow_events VALUES(?,?,?,?,?,?,?)',(str(uuid4()),run['id'],node,run['revision'],state,message,now()))

    def nodes(self,identifier):
        return [dict(r) for r in self.db.execute('SELECT * FROM workflow_nodes WHERE run_id=? ORDER BY rowid',(identifier,))]

    def create(self,p,*,on_created=None):
        self.keys(p,{'source_instance_id','company_code','years','fiscal_authorized'},{'survey_mode'})
        if p.get('survey_mode','sequential') not in {'sequential','parallel'}:raise ValueError('Modo de levantamento inválido.')
        if not isinstance(p['years'],list) or type(p['fiscal_authorized']) is not bool:raise ValueError('Solicitação inválida.')
        request=ReconciliationRequest(source_instance_id=p['source_instance_id'],company_code=p['company_code'],years=tuple(p['years']))
        company=self.app.fiscal_company(request.source_instance_id,request.company_code)
        if self.db.execute("SELECT 1 FROM workflow_runs WHERE source_instance_id=? AND company_code=? AND state IN ('queued','running','waiting','paused')",(request.source_instance_id,request.company_code)).fetchone():
            raise ValueError('Esta empresa já possui automação ativa. Retome ou cancele a execução existente.')
        identifier=str(uuid4());stamp=now();raw={**asdict(request),'fiscal_authorized':p['fiscal_authorized']}
        raw.update(survey_mode=p.get('survey_mode','sequential'),process_version=2)
        run={'id':identifier,'source_instance_id':request.source_instance_id,'company_code':request.company_code,'tax_id':company['tax_id'],'revision':1}
        run['request_json']=packed(raw)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute("UPDATE workflow_runs SET state='archived' WHERE source_instance_id=? AND company_code=? AND state IN ('completed','needs_attention')",(request.source_instance_id,request.company_code))
            self.db.execute('INSERT INTO workflow_runs VALUES(?,?,?,?,?,?,?,?,?,?,NULL,NULL,?,?)',
                (identifier,request.source_instance_id,request.company_code,company['tax_id'],company['name'],packed(raw),'queued',1,self.config_hash(),self.input_hash(run),stamp,stamp))
            self._make_nodes(run)
            self.event(run,None,'queued','Solicitação registrada; execução limitada à empresa e aos exercícios escolhidos.')
            if on_created is not None:on_created(identifier)
            self.db.execute('COMMIT')
        except Exception:self.db.execute('ROLLBACK');raise
        self.app.audit('workflow.created',identifier)
        return {'id':identifier}

    def _make_nodes(self,run):
        def add(kind,label,source,deps,x,y):
            identifier=str(uuid4())
            self.db.execute('INSERT INTO workflow_nodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                (identifier,run['id'],kind,label,source,packed(deps),'queued','{}','Aguardando execução.',None,x,y,now()))
            return identifier
        start=add('scope','Empresa e autorização',None,[],0,230)
        sources=[]
        definitions=self._source_definitions(run)
        for index,(kind,label,source) in enumerate(definitions):sources.append(add(kind,label,source,[start],320,index*145))
        engine_deps=sources
        if self.survey.enabled(run):
            inventory=add('inventory','Mapeamento e inventário',None,sources,660,230)
            patterns=add('patterns','Padrões e escrituração existente',None,[inventory],980,230)
            normalized=add('normalization','Extratos e normalização',None,[patterns],1300,230)
            engine_deps=[normalized]
        engine=add('engine','Conferir evidências',None,engine_deps,1620 if self.survey.enabled(run) else 660,230)
        validation=add('validation','Validar conciliação',None,[engine],1940 if self.survey.enabled(run) else 980,230)
        add('report','Relatório e evidências',None,[validation],2260 if self.survey.enabled(run) else 1300,230)

    def _source_definitions(self,run):
        versioned=self.survey.enabled(run)
        source=self.db.execute('SELECT connector_id FROM connector_instances WHERE id=?',(run['source_instance_id'],)).fetchone()
        label='BD Alterdata' if source and source[0]=='alterdata.postgres' else 'Banco de dados contábil'
        definitions=[('accounting',label if versioned else 'Escrituração contábil',run['source_instance_id'])]
        for row in self.db.execute("SELECT id,label FROM document_repositories WHERE enabled=1 AND access_mode IN ('input','both') ORDER BY created_at,id"):
            definitions.append(('repository',row['label'],row['id']))
        definitions.append(('fiscal','SEFAZ' if versioned else 'Documentos fiscais',None))
        for row in self.db.execute("SELECT id,label FROM connector_instances WHERE enabled=1 AND connector_id NOT IN ('alterdata.postgres','demo.accounting','demo.documents') ORDER BY created_at,id"):
            definitions.append(('financial',row['label'],row['id']))
        if len(definitions)>40:raise ValueError('Mais de quarenta fontes; delimite as conexões ativas.')
        return definitions

    def _sync_sources(self,run):
        """Atualizações de configuração também precisam atualizar o grafo persistido."""
        nodes=self.nodes(run['id']);scope=next(n['id'] for n in nodes if n['kind']=='scope')
        expected=self._source_definitions(run);keys={(kind,source) for kind,_,source in expected}
        existing={(n['kind'],n['source_id']):n for n in nodes if n['kind'] in {'accounting','repository','fiscal','financial'}}
        dependencies=[]
        for index,(kind,label,source) in enumerate(expected):
            node=existing.get((kind,source))
            if node:
                identifier=node['id'];self.db.execute('UPDATE workflow_nodes SET label=? WHERE id=?',(label,identifier))
            else:
                identifier=str(uuid4())
                self.db.execute('INSERT INTO workflow_nodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (identifier,run['id'],kind,label,source,packed([scope]),'queued','{}','Nova fonte aguardando execução.',None,320,index*145,now()))
            dependencies.append(identifier)
        for key,node in existing.items():
            if key not in keys:self._update(run,node,'skipped','Fonte desabilitada; nenhuma nova consulta será executada.',{})
        self.db.execute("UPDATE workflow_nodes SET dependencies_json=? WHERE run_id=? AND kind=?",(packed(dependencies),run['id'],'inventory' if self.survey.enabled(run) else 'engine'))

    def _candidates(self,run,nodes,decisions=()):
        by_id={n['id']:n for n in nodes};versioned=self.survey.enabled(run)
        def eligible(n):
            if not (n['state']=='queued' or n['state']=='waiting' and (not n['next_allowed'] or n['next_allowed']<=now())):return False
            deps=json.loads(n['dependencies_json'])
            if not all(by_id[k]['state'] in SETTLED for k in deps):return False
            if not versioned:return True
            if n['kind'] in {'accounting','repository','fiscal','financial'}:
                return any(x['kind']=='scope' and x['state']=='succeeded' for x in nodes)
            if n['kind']=='inventory':return self.survey.complete(run,nodes)
            return all(by_id[k]['state']=='succeeded' or n['kind']=='report' and by_id[k]['state']=='needs_attention' for k in deps)
        order=lambda n:(n['id'] not in decisions,self.survey.order(n) if n['kind'] in {'accounting','repository','fiscal','financial'} else -1 if n['kind']=='scope' else 10,n['updated_at']) if versioned else (n['id'] not in decisions,n['updated_at'])
        return [n for n in sorted(nodes,key=order) if eligible(n)]

    def _update(self,run,node,state,message,checkpoint=None,next_allowed=None):
        self.db.execute('UPDATE workflow_nodes SET state=?,message=?,checkpoint_json=?,next_allowed=?,updated_at=? WHERE id=? AND run_id=?',
            (state,message,packed(checkpoint if checkpoint is not None else json.loads(node['checkpoint_json'])),next_allowed,now(),node['id'],run['id']))
        self.event(run,node['id'],state,message)

    def ready(self,p):
        self.keys(p,set());stamp=now()
        self.db.execute("UPDATE engine_runs SET state='interrupted',updated_at=? WHERE state='running' AND id IN (SELECT l.engine_id FROM workflow_engine_links l JOIN workflow_runs w ON w.id=l.run_id WHERE w.lease_until<?)",(stamp,stamp))
        self.db.execute("UPDATE workflow_runs SET lease_token=NULL,lease_until=NULL WHERE lease_until<?",(stamp,))
        self.db.execute("UPDATE workflow_nodes SET state='queued',message='Retomando checkpoint após interrupção.' WHERE state='running' AND run_id IN (SELECT id FROM workflow_runs WHERE lease_token IS NULL AND state NOT IN ('cancelled','paused'))")
        rows=self.db.execute("SELECT * FROM workflow_runs WHERE state NOT IN ('cancelled','paused','archived') AND lease_token IS NULL ORDER BY CASE WHEN state IN ('queued','running','waiting') THEN 0 ELSE 1 END,updated_at LIMIT 100").fetchall()
        output=[]
        for row in rows:
            run=dict(row);nodes=self.nodes(run['id'])
            due=bool(self._candidates(run,nodes))
            changed=run['config_hash']!=self.config_hash() or run['input_hash']!=self.input_hash(run)
            if due or changed or self.discovery.pending(run['id']):output.append(run['id'])
        return {'ids':output[:2]}

    def _invalidate(self,run,*,sources=False,keep_engine=False):
        kinds=['engine','validation','report']
        if self.survey.enabled(run):kinds+=['inventory','patterns','normalization']
        if sources:kinds+=['scope','repository','accounting','fiscal','financial']
        for node in self.nodes(run['id']):
            if node['kind'] in kinds:
                clear=sources or node['kind'] in {'validation','report'} or node['kind']=='engine' and not keep_engine
                if clear and node['kind']=='engine':
                    old=json.loads(node['checkpoint_json']).get('engine_id')
                    if old:self.db.execute("UPDATE engine_runs SET state='interrupted',error_code='WORKFLOW_INVALIDATED' WHERE id=? AND state='queued'",(old,))
                self._update(run,node,'queued','Resultados invalidados por mudança nas entradas.',{} if clear else None)
        self.db.execute("UPDATE workflow_runs SET revision=revision+1,state=CASE WHEN state IN ('paused','cancelled') THEN state ELSE 'queued' END,updated_at=? WHERE id=?",(now(),run['id']))
        run['revision']+=1

    def tick(self,p):
        self.keys(p,{'id'});run=self.row(p['id'])
        if run['state'] in {'cancelled','paused','archived'}:return {'state':run['state']}
        if run['state']=='completed' and run['config_hash']==self.config_hash() and run['input_hash']==self.input_hash(run) and not self.discovery.pending(run['id']):return {'state':'completed'}
        token=str(uuid4());until=(datetime.now(timezone.utc)+timedelta(minutes=3)).isoformat()
        claimed=self.db.execute('UPDATE workflow_runs SET lease_token=?,lease_until=?,state=?,updated_at=? WHERE id=? AND (lease_token IS NULL OR lease_until<?) AND state NOT IN (?,?,?)',
            (token,until,'running',now(),run['id'],now(),'cancelled','paused','archived')).rowcount
        if not claimed:return {'state':'busy'}
        try:
            initial_config=self.config_hash();initial_input=self.input_hash(run)
            if run['config_hash']!=self.config_hash():
                self._invalidate(run,sources=True);self._sync_sources(run)
            elif run['input_hash']!=self.input_hash(run):self._invalidate(run)
            decisions=self.discovery.pending(run['id'])
            if decisions:
                self._invalidate(run)
                for pending_node in self.nodes(run['id']):
                    if pending_node['id'] in decisions:self._update(run,pending_node,'queued','Aplicando a decisão de pasta registrada.',{})
            scope_node=next(n for n in self.nodes(run['id']) if n['kind']=='scope')
            if scope_node['state']=='succeeded':
                try:self.app.fiscal_company(run['source_instance_id'],run['company_code'])
                except ConnectorError:self._update(run,scope_node,'queued','Renovando confirmação de atividade antes de continuar.')
            nodes=self.nodes(run['id']);candidates=self._candidates(run,nodes,decisions)
            candidate=candidates[0] if candidates else None
            if self.survey.enabled(run) and json.loads(run['request_json']).get('survey_mode')=='parallel':
                batch=[n for n in candidates if n['kind'] in {'accounting','repository','fiscal','financial'}]
                if batch:
                    self._parallel_sources(run,batch)
                    if self.input_hash(run)!=initial_input or any(self.db.execute('SELECT state FROM workflow_nodes WHERE id=?',(n['id'],)).fetchone()[0] in SETTLED for n in batch):self._invalidate(run)
                    candidate=None
            if candidate:
                self._update(run,candidate,'running','Executando etapa a partir do checkpoint.')
                try:
                    if candidate['kind']!='scope':
                        company=self.app.fiscal_company(run['source_instance_id'],run['company_code'])
                        if company['tax_id']!=run['tax_id']:raise ConnectorError(code='WORKFLOW_COMPANY_CHANGED')
                    self._execute(run,candidate)
                except Exception as error:
                    code=error.code if isinstance(error,ConnectorError) else 'WORKFLOW_STEP_FAILED'
                    if candidate['kind']=='repository' and code!='WORKFLOW_DISCOVERY_STOPPED':self.discovery.failed(candidate['id'],code)
                    latest=self.db.execute('SELECT checkpoint_json FROM workflow_nodes WHERE id=?',(candidate['id'],)).fetchone()[0]
                    self._update(run,candidate,'blocked',self.message(code),{**json.loads(latest),'error_code':code})
                after=self.db.execute('SELECT state FROM workflow_nodes WHERE id=?',(candidate['id'],)).fetchone()[0]
                source_changed=candidate['kind'] in {'scope','repository','accounting','fiscal','financial'} and after in SETTLED and after!=candidate['state']
                if self.input_hash(run)!=initial_input or source_changed:
                    self._invalidate(run)
            current=self.row(run['id'])
            if current['state'] not in {'paused','cancelled'}:
                own_configuration=initial_config
                for before,after_config in run.get('_accepted_mapping_changes',[]):
                    if before!=own_configuration:break
                    own_configuration=after_config
                else:
                    if self.config_hash()==own_configuration:initial_config=own_configuration
                nodes=self.nodes(run['id']);states={n['state'] for n in nodes}
                validation=next(n for n in nodes if n['kind']=='validation')
                actionable=bool(self._candidates(current,nodes))
                state='running' if actionable or 'running' in states else ('waiting' if 'waiting' in states else ('completed' if validation['state']=='succeeded' and 'blocked' not in states else 'needs_attention'))
                self.db.execute('UPDATE workflow_runs SET state=?,config_hash=?,input_hash=?,updated_at=? WHERE id=?',
                    (state,initial_config,self.input_hash(run),now(),run['id']))
            return {'id':run['id'],'state':self.row(run['id'])['state']}
        finally:self.db.execute('UPDATE workflow_runs SET lease_token=NULL,lease_until=NULL WHERE id=? AND lease_token=?',(run['id'],token))

    def _parallel_app(self):
        from .local_app import LocalApplication
        return LocalApplication(self.app.directory,host_transport=self.app.host_transport)

    def _parallel_sources(self,run,nodes):
        from concurrent.futures import ThreadPoolExecutor,as_completed
        configuration_before=self.config_hash()
        for node in nodes:self._update(run,node,'running','Levantando esta fonte em simultâneo.')
        def unit(node):
            app=self._parallel_app();work=dict(run);work['_accepted_mapping_changes']=[]
            try:
                if app.workflow.row(run['id'])['state'] in {'paused','cancelled','archived'}:return []
                company=app.fiscal_company(run['source_instance_id'],run['company_code'])
                if company['tax_id']!=run['tax_id']:raise ConnectorError(code='WORKFLOW_COMPANY_CHANGED')
                app.workflow._execute(work,node)
                return work['_accepted_mapping_changes']
            except Exception as error:
                code=error.code if isinstance(error,ConnectorError) else 'WORKFLOW_STEP_FAILED'
                if node['kind']=='repository' and code!='WORKFLOW_DISCOVERY_STOPPED':app.workflow.discovery.failed(node['id'],code)
                latest=app.db.execute('SELECT checkpoint_json FROM workflow_nodes WHERE id=?',(node['id'],)).fetchone()[0]
                app.workflow._update(work,node,'blocked',self.message(code),{**json.loads(latest),'error_code':code})
                return work['_accepted_mapping_changes']
            finally:app.close()
        changes=[]
        with ThreadPoolExecutor(max_workers=min(40,len(nodes))) as pool:
            futures={pool.submit(unit,node):node for node in nodes}
            for future in as_completed(futures):
                try:changes.extend(future.result())
                except Exception:self._update(run,futures[future],'blocked','Não foi possível iniciar a leitura desta fonte.')
        # Bindings from independent sources can complete out of order.
        chain=[];value=configuration_before;pending=list(changes)
        while pending:
            match=next((c for c in pending if c[0]==value),None)
            if not match:break
            chain.append(match);pending.remove(match);value=match[1]
        run.setdefault('_accepted_mapping_changes',[]).extend(chain)

    def _execute(self,run,node):
        request=json.loads(run['request_json']);cp=json.loads(node['checkpoint_json']);kind=node['kind'];scope={k:run[k] for k in ['source_instance_id','company_code']}
        if kind in {'inventory','patterns','normalization'}:
            from .workflow_phases import execute_phase
            execute_phase(self,run,node);return
        if kind=='scope':
            if self.app.host_transport is not None and hasattr(self.app.host_transport,'workflow_call'):
                self.app.host_transport.workflow_call({'operation':'eligibility','run_id':run['id'],'node_id':node['id']})
            company=self.app.fiscal_company(run['source_instance_id'],run['company_code'])
            if company['tax_id']!=run['tax_id']:raise ConnectorError(code='WORKFLOW_COMPANY_CHANGED')
            self._update(run,node,'succeeded','Empresa identificada e atividade vigente confirmada.');return
        if kind=='repository':return self._repository(run,node,cp)
        if kind=='fiscal':return self._fiscal(run,node,cp,request)
        if kind in {'accounting','financial'}:
            if self.app.host_transport is None or not hasattr(self.app.host_transport,'workflow_call'):raise ConnectorError(code='WORKFLOW_SOURCE_CAPABILITY_REQUIRED')
            host_request={'operation':kind,'run_id':run['id'],'node_id':node['id'],'checkpoint':cp}
            result=self.app.host_transport.workflow_call(host_request)
            if kind=='accounting' and set(result)=={'credential'}:
                # Somente o canal privado nativo entrega o segredo ao worker.
                # A consulta longa não ocupa o processo RPC que atende a interface.
                from .accounting_source import read_page
                secret=result.pop('credential')
                def check_credential():
                    current=self.app.host_transport.workflow_call(host_request)
                    if current.get('credential')!=secret:raise ConnectorError(code='WORKFLOW_CREDENTIAL_REQUIRED')
                try:
                    result=read_page(self.app,{**scope,'years':request['years'],'checkpoint':cp,'password':secret,'workflow_id':run['id'],'node_id':node['id']},credential_check=check_credential)
                finally:secret=None
            if result.get('state') not in {'queued','succeeded','blocked','skipped','needs_attention'}:raise ConnectorError(code='WORKFLOW_SOURCE_RESPONSE_INVALID')
            summary=self.message(result.get('code','WORKFLOW_SOURCE_READ'))
            if result.get('checkpoint',{}).get('entries') is not None:summary=f"{result['checkpoint']['entries']} lançamentos recebidos; {result['checkpoint'].get('pages',0)} páginas contábeis consultadas."
            elif result.get('checkpoint',{}).get('documents') is not None:summary=f"{result['checkpoint']['documents']} arquivos recebidos; {result['checkpoint'].get('pages',0)} consultas por competência."
            if result.get('checkpoint',{}).get('quality_gaps'):summary+=f" {result['checkpoint']['quality_gaps']} grupos incompletos em quarentena, sem importação."
            if result.get('checkpoint',{}).get('skipped'):summary+=f" {result['checkpoint']['skipped']} arquivos exigem revisão de formato ou tamanho."
            self._update(run,node,result['state'],summary,result.get('checkpoint',{}));return
        if kind=='engine':
            sources=[n for n in self.nodes(run['id']) if n['kind'] in {'scope','repository','fiscal','accounting','financial'}]
            gaps=[n['label']+': '+n['message'] for n in sources if n['state'] not in {'succeeded','skipped'}]
            if self.survey.enabled(run):
                for artifact in self.db.execute('SELECT artifact_json FROM workflow_phase_artifacts WHERE run_id=?',(run['id'],)):
                    gaps.extend(json.loads(artifact[0]).get('gaps',[]))
            # Mesmo uma fonte lida não declara que todo extrato/documento da competência existe.
            if not sources:gaps.append('Nenhuma fonte de evidência foi configurada.')
            input_hash=self.input_hash(run)
            previous=self.db.execute('SELECT id,state FROM engine_runs WHERE id=?',(cp.get('engine_id',''),)).fetchone() if cp.get('input_hash')==input_hash else None
            job=dict(previous) if previous and previous['state'] in {'queued','succeeded','interrupted'} else self.app.engine.queue({**scope,'years':request['years']})
            checkpoint={'engine_id':job['id'],'input_hash':input_hash}
            self.db.execute('INSERT OR IGNORE INTO workflow_engine_links VALUES(?,?,?)',(job['id'],run['id'],run['revision']))
            self._update(run,node,'running','Extraindo, deduplicando e conferindo as evidências.',checkpoint)
            result=self.app.engine.run({'id':job['id']},source_gaps=gaps,incremental=True,cancel_check=lambda:self.row(run['id'])['state'] not in {'cancelled','paused'}) if job['state']!='succeeded' else job
            checkpoint.update({k:result[k] for k in ['processed','total'] if k in result})
            if result['state'] in {'queued','interrupted'}:
                self._update(run,node,'queued','Progresso salvo; aguardando a próxima unidade de processamento.',checkpoint);return
            if result['state']!='succeeded':raise ConnectorError(code='WORKFLOW_ENGINE_BLOCKED')
            self._update(run,node,'succeeded','Processamento das evidências terminado; validação contábil é a próxima etapa.',checkpoint);return
        engine=next(n for n in self.nodes(run['id']) if n['kind']=='engine');engine_id=json.loads(engine['checkpoint_json']).get('engine_id')
        if not engine_id:raise ConnectorError(code='WORKFLOW_ENGINE_REQUIRED')
        if kind=='validation':
            result=self.app.engine.report({**scope,'id':engine_id})['report']
            status=result['status'];passed=status=='PASS' and result['bank_movements']>0
            self._update(run,node,'succeeded' if passed else 'needs_attention',
                'Conciliação comprovada pelas evidências e gates.' if passed else ('Há divergências a revisar.' if status=='FAIL' else 'Aguardando dados ou comprovação documental; conciliação ainda não concluída.'),
                {'engine_id':engine_id,'accounting_status':status,'bank_movements':result['bank_movements'],'matched_bank_movements':result['matched_bank_movements'],'findings':len(result['findings'])});return
        if kind=='report':
            meta=self.app.engine.report_file({**scope,'id':engine_id})
            self._update(run,node,'succeeded','Relatório com evidências e pendências disponível.',{'engine_id':engine_id,'sha256':meta['sha256']});return

    def _repository(self,run,node,cp):
        repository=node['source_id'];scope={k:run[k] for k in ['source_instance_id','company_code']}
        mappings=[r[0] for r in self.db.execute('SELECT folder_id FROM repository_folder_mappings WHERE repository_id=? AND source_instance_id=? AND company_code=? AND enabled=1 ORDER BY id',(repository,scope['source_instance_id'],scope['company_code']))]
        if not mappings or node['id'] in self.discovery.pending(run['id']):
            discovery=self.discovery.step(run,node)
            self._update(run,node,discovery['state'],discovery['message'],{})
            return
        years=json.loads(run['request_json'])['years']
        if not cp or cp.get('collection_scope')!='requested-years-v1':
            cp={'pending':[{'folder':f,'cursor':None,'depth':0} for f in mappings],'files':[],'seen':[],'pages':0,'documents':0,'collection_scope':'requested-years-v1','skipped_year_folders':0}
        if cp['files']:
            if cp['documents']>=1000:raise ConnectorError(code='WORKFLOW_DOCUMENT_LIMIT')
            item=cp['files'][0]
            job=self.app.repositories.enqueue({'id':repository,'resource_id':item['id'],'source_version':item['version'],**scope})
            if job['state']=='failed':self.app.repositories.retry({'id':job['id']})
            result=self.app.repositories.run({'id':job['id']}) if job['state']!='succeeded' else job
            if result['state']!='succeeded':raise ConnectorError(code='WORKFLOW_DOCUMENT_READ_FAILED')
            cp['files'].pop(0);cp['documents']+=1
        elif cp['pending']:
            current=cp['pending'][0]
            if current['depth']>64 or len(cp['seen'])>10000 or cp['documents']>=1000:raise ConnectorError(code='WORKFLOW_DOCUMENT_LIMIT')
            provider,context=self.app.repositories._adapter(repository)
            page=provider.list_directory(context,folder_id=current['folder'],cursor=current['cursor'])
            self.app.fiscal_company(run['source_instance_id'],run['company_code'])
            for resource in page.resources.resources:
                cp['files'].append({'id':resource.resource_id,'version':resource.version,'size':resource.size})
            for child in page.folders:
                if child['id'] not in cp['seen']:
                    cp['seen'].append(child['id'])
                    from .folder_discovery import in_requested_years
                    if not in_requested_years(child['name'],years):cp['skipped_year_folders']+=1;continue
                    cp['pending'].append({'folder':child['id'],'cursor':None,'depth':current['depth']+1})
            if page.resources.next_cursor:current['cursor']=page.resources.next_cursor
            else:cp['pending'].pop(0)
            cp['pages']+=1
        state='queued' if cp['files'] or cp['pending'] else 'succeeded'
        discovery=self.discovery.snapshot(node['id'])
        partial=state=='succeeded' and discovery and discovery['state']=='incomplete'
        if partial:state='needs_attention'
        self._update(run,node,state,f"{cp['documents']} documentos preparados; {cp['pages']} páginas de diretório consultadas. Anos: {', '.join(map(str,years))}."+(' Parte das pastas ainda exige revisão.' if partial else ''),cp)

    def _fiscal(self,run,node,cp,request):
        if not request['fiscal_authorized']:
            self._update(run,node,'skipped','Consulta SEFAZ não autorizada nesta solicitação; arquivos já recebidos continuam disponíveis.');return
        status=self.app.host_transport.workflow_call({'operation':'fiscal-status','run_id':run['id'],'node_id':node['id']}) if self.app.host_transport else {}
        if status.get('available') is not True:raise ConnectorError(code='CERTIFICATE_BINDING_REQUIRED')
        previous=self.db.execute('SELECT * FROM fiscal_jobs WHERE id=?',(cp.get('job_id',''),)).fetchone() if not cp.get('handled') else None
        if previous and previous['state'] in {'blocked','interrupted','running'}:
            raise ConnectorError(code='WORKFLOW_FISCAL_REVIEW_REQUIRED')
        cursor=self.db.execute('SELECT * FROM fiscal_cursors WHERE tax_id=?',(run['tax_id'],)).fetchone()
        if cursor and cursor['server_nsu']:raise ConnectorError(code='WORKFLOW_SHARED_NSU_REVIEW')
        if not previous and cursor and cursor['next_allowed']>now():
            self._update(run,node,'waiting','Aguardando intervalo obrigatório da SEFAZ.',cp,cursor['next_allowed']);return
        year=max(request['years']);start=date(year,1,1);end=min(date(year,12,31),date.today())
        job=dict(previous) if previous else self.app.fiscal.enqueue({k:run[k] for k in ['source_instance_id','company_code']}|{'period_from':start.isoformat(),'period_to':end.isoformat(),'authorized':True})
        cp.update(job_id=job['id'],handled=False)
        self._update(run,node,'running','Consultando lote fiscal autorizado.',cp)
        result=self.app.fiscal.run({'id':job['id']}) if job['state']=='queued' else job
        cp['batches']=cp.get('batches',0)+1;cp['handled']=True
        if result['state']=='blocked':raise ConnectorError(code=result.get('error_code','FISCAL_COLLECTION_FAILED'))
        cursor=self.db.execute('SELECT * FROM fiscal_cursors WHERE tax_id=?',(run['tax_id'],)).fetchone()
        more=result.get('status_code')=='138' and cursor['last_nsu']<cursor['max_nsu']
        self._update(run,node,'queued' if more else ('waiting' if result['state']=='cooldown' else 'succeeded'),
            f"{cp['batches']} lotes consultados. A distribuição não comprova cobertura mensal.",cp,cursor['next_allowed'] if result['state']=='cooldown' else None)

    def action(self,p):
        self.keys(p,{'id','action'},{'node_id'});run=self.row(p['id']);action=p['action']
        if run['state']=='archived':raise ValueError('O histórico é somente leitura. Inicie uma nova solicitação.')
        if action in {'cancel','pause'}:
            state='cancelled' if action=='cancel' else 'paused'
            self.db.execute('UPDATE workflow_runs SET state=?,updated_at=? WHERE id=?',(state,now(),run['id']))
            if action=='cancel':self.db.execute("UPDATE engine_runs SET state='interrupted',error_code='WORKFLOW_CANCELLED' WHERE state='queued' AND id IN (SELECT engine_id FROM workflow_engine_links WHERE run_id=?)",(run['id'],))
            self.event(run,None,state,'Nenhuma nova etapa será iniciada; trabalho em andamento pode registrar seu checkpoint.');return {'state':state}
        if action not in {'resume','refresh'}:raise ValueError('Ação de automação inválida.')
        if run['lease_token'] and run['lease_until']>now():raise ValueError('Aguarde a etapa atual liberar seu checkpoint.')
        try:self.app.fiscal_company(run['source_instance_id'],run['company_code'])
        except ConnectorError as error:
            if error.code!='CURRENT_COMPANY_ELIGIBILITY_REQUIRED':raise
            scope=next(n for n in self.nodes(run['id']) if n['kind']=='scope')
            self._update(run,scope,'queued','Renovando a atividade antes de retomar qualquer leitura.')
        if action=='refresh':self._invalidate(run,sources=True)
        else:
            nodes=self.nodes(run['id']);target=p.get('node_id')
            for node in nodes:
                if node['state']=='blocked' and (target is None or target==node['id']):self._update(run,node,'queued','Retomada solicitada a partir do checkpoint.')
            self._invalidate(run,keep_engine=True)
        self.db.execute("UPDATE workflow_runs SET state='queued',updated_at=? WHERE id=?",(now(),run['id']))
        return {'state':'queued'}

    def layout(self,p):
        self.keys(p,{'id','positions'});run=self.row(p['id']);positions=p['positions'];ids={n['id'] for n in self.nodes(run['id'])}
        if not isinstance(positions,list) or len(positions)>50:raise ValueError('Layout inválido.')
        for item in positions:
            self.keys(item,{'id','x','y'})
            if item['id'] not in ids or any(type(item[k]) not in {int,float} or not math.isfinite(item[k]) or abs(item[k])>10000 for k in ['x','y']):raise ValueError('Posição inválida.')
        for item in positions:self.db.execute('UPDATE workflow_nodes SET x=?,y=? WHERE id=? AND run_id=?',(item['x'],item['y'],item['id'],run['id']))
        return {'saved':True}

    def authorize_host(self,p):
        self.keys(p,{'id','node_id','operation'});run=self.row(p['id'])
        node=self.db.execute('SELECT * FROM workflow_nodes WHERE id=? AND run_id=?',(p['node_id'],run['id'])).fetchone()
        expected={'eligibility':'scope','fiscal-status':'fiscal','accounting':'accounting','financial':'financial'}
        if not node or node['kind']!=expected.get(p['operation']) or node['state']!='running' or run['state'] in {'paused','cancelled'} or not run['lease_token'] or run['lease_until']<=now():raise ValueError('Solicitação privada fora da etapa autorizada.')
        if p['operation']!='eligibility':
            company=self.app.fiscal_company(run['source_instance_id'],run['company_code'])
            if company['tax_id']!=run['tax_id']:raise ValueError('Identidade da empresa alterada.')
        if node['kind']=='financial' and not self.app.instance(node['source_id'])['enabled']:raise ValueError('Fonte desabilitada.')
        return {k:run[k] for k in ['id','revision','source_instance_id','company_code','tax_id']}|{'source_id':node['source_id'],'request':json.loads(run['request_json'])}

    def upgrade(self,p):
        self.keys(p,{'id','survey_mode'});run=self.row(p['id'])
        if p['survey_mode'] not in {'parallel','sequential'} or run['state'] in {'archived','cancelled'}:raise ValueError('Configuração indisponível.')
        if run['lease_token'] and run['lease_until']>now():raise ValueError('Pause e aguarde o checkpoint antes de alterar o modo.')
        raw=json.loads(run['request_json']);already=self.survey.enabled(run);raw.update(process_version=2,survey_mode=p['survey_mode']);run['request_json']=packed(raw)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            fresh=self.row(run['id'])
            if fresh['lease_token'] and fresh['lease_until']>now():raise ValueError('Etapa em execução.')
            if already:
                self.db.execute('UPDATE workflow_runs SET request_json=?,revision=revision+1,updated_at=? WHERE id=?',(run['request_json'],now(),run['id']))
                self.event(run,None,fresh['state'],'Modo de levantamento atualizado; progresso preservado.')
                self.db.execute('COMMIT');return {'saved':True}
            nodes=self.nodes(run['id']);sources=[n['id'] for n in self.survey.sources(run,nodes)]
            previous=sources
            for index,(kind,label) in enumerate([('inventory','Mapeamento e inventário'),('patterns','Padrões e escrituração existente'),('normalization','Extratos e normalização')]):
                existing=next((n for n in nodes if n['kind']==kind),None)
                identifier=existing['id'] if existing else str(uuid4())
                if not existing:self.db.execute('INSERT INTO workflow_nodes VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',(identifier,run['id'],kind,label,None,packed(previous),'queued','{}','Aguardando as fases anteriores.',None,660+320*index,230,now()))
                previous=[identifier]
            self.db.execute("UPDATE workflow_nodes SET dependencies_json=? WHERE run_id=? AND kind='engine'",(packed(previous),run['id']))
            self._sync_sources(run)
            self.db.execute('UPDATE workflow_runs SET request_json=?,revision=revision+1,state=?,updated_at=? WHERE id=?',(run['request_json'],'paused' if fresh['state']=='paused' else 'queued',now(),run['id']))
            for n in nodes:
                if n['kind'] in {'engine','validation','report'}:self._update(run,n,'queued','Fluxo atualizado; resultado anterior preservado no histórico.')
            if fresh['state']!='paused' and not self._candidates(run,self.nodes(run['id'])):self.db.execute("UPDATE workflow_runs SET state='needs_attention' WHERE id=?",(run['id'],))
            self.event(run,None,'queued','Fases 0 a 6 e modo de levantamento atualizados; evidências e checkpoints preservados.')
            self.db.execute('COMMIT')
        except Exception:self.db.execute('ROLLBACK');raise
        return {'saved':True}

    def snapshot(self,p):
        self.keys(p,set(),{'id'})
        rows=self.db.execute('SELECT id,company_name,request_json,state,revision,created_at FROM workflow_runs ORDER BY created_at DESC LIMIT 100').fetchall()
        runs=[{**dict(r),'request':json.loads(r['request_json'])} for r in rows]
        for run in runs:run.pop('request_json')
        if not runs:return {'runs':[],'selected':None,'nodes':[],'events':[],'activity':None,'activities':[],'survey':None}
        run=self.row(p.get('id') or runs[0]['id'])
        nodes=[]
        for row in self.nodes(run['id']):
            cp=json.loads(row['checkpoint_json'])
            nodes.append({k:row[k] for k in ['id','kind','label','source_id','state','message','next_allowed','x','y']}|{'dependencies':json.loads(row['dependencies_json']),
                'progress':{k:cp[k] for k in ['pages','documents','skipped_year_folders','batches','entries','processed','total','engine_id','accounting_status','bank_movements','matched_bank_movements','patterns','existing_entries','accounts','gap_count'] if k in cp}})
            if row['kind']=='repository':nodes[-1]['discovery']=self.discovery.snapshot(row['id'])
        events=[dict(r) for r in self.db.execute('SELECT node_id,state,message,revision,created_at FROM workflow_events WHERE run_id=? ORDER BY rowid DESC LIMIT 50',(run['id'],))]
        activity=self._activity(run,nodes,events);activities=[activity] if activity else []
        if self.survey.enabled(run) and json.loads(run['request_json']).get('survey_mode')=='parallel' and run['state']=='running':
            activities=[];leased=bool(run['lease_token'] and run['lease_until'] and run['lease_until']>now())
            for n in nodes:
                if n['state']=='running' and leased:activities.append({'node_id':n['id'],'phase':'running'})
                elif n['state']=='queued':
                    recent=self._activity({**run,'lease_token':None},nodes,[e for e in events if e['node_id']==n['id']])
                    if recent:activities.append(recent)
        return {'runs':runs,'selected':next((r for r in runs if r['id']==run['id']),None),'nodes':nodes,'events':events,'activity':activity,'activities':activities,'survey':self.survey.snapshot(run,nodes)}

    @staticmethod
    def _activity(run,nodes,events):
        if run['state']!='running':return None
        clock=datetime.now(timezone.utc);by_id={n['id']:n for n in nodes}
        leased=bool(run['lease_token'] and run['lease_until'] and datetime.fromisoformat(run['lease_until'])>clock)
        if leased:
            active=next((n for n in nodes if n['state']=='running'),None)
            if active:return {'node_id':active['id'],'phase':'running'}
        # Units can finish between two UI polls. Keep the most recent stage
        # visibly processing across its short scheduler gap, never indefinitely.
        recent=next((e for e in events if e['node_id'] and e['state']=='running'),None)
        node=by_id.get(recent['node_id']) if recent else None
        if not node or node['state']!='queued':return None
        if not all(by_id.get(dep,{}).get('state') in SETTLED for dep in node['dependencies']):return None
        latest=next((e for e in events if e['node_id']==node['id']),None)
        if not latest or latest['state']!='queued':return None
        if not 0<=(clock-datetime.fromisoformat(latest['created_at'])).total_seconds()<=8:return None
        return {'node_id':node['id'],'phase':'between_units'}

    @staticmethod
    def message(code):
        return {
            'WORKFLOW_FOLDER_MAPPING_REQUIRED':'Vincule a pasta desta empresa em Documentos para autorizar a coleta.',
            'WORKFLOW_SOURCE_CAPABILITY_REQUIRED':'Esta fonte ainda não tem um perfil de leitura contábil revisado disponível para o coordenador.',
            'WORKFLOW_CREDENTIAL_REQUIRED':'Vincule uma única credencial PostgreSQL ativa a esta conexão no Cofre.',
            'WORKFLOW_FINANCIAL_READ_REQUIRED':'Esta conexão ainda não disponibiliza leitura financeira revisada para o coordenador; as outras fontes continuam.',
            'WORKFLOW_NIBO_AUTH_REQUIRED':'Reconecte a conta Nibo em Integrações. O fluxo aguarda a autorização e mantém seu progresso.',
            'WORKFLOW_NIBO_COMPANY_AMBIGUOUS':'O Nibo não confirmou um único cliente com o CNPJ exato desta empresa.',
            'WORKFLOW_NIBO_DOWNLOAD_ORIGIN':'O endereço de download devolvido pelo Nibo precisa de revisão de origem; nenhum arquivo foi aberto.',
            'WORKFLOW_NIBO_TOOL_REQUIRED':'O servidor Nibo não anunciou uma das ferramentas de leitura necessárias para esta etapa.',
            'WORKFLOW_NIBO_RESPONSE_INVALID':'A resposta do Nibo mudou de formato ou não pôde ser validada.',
            'WORKFLOW_NIBO_READ':'Leitura dos documentos recebidos e protocolos no Nibo executada para a empresa.',
            'WORKFLOW_SOURCE_UNBALANCED_GROUP':'A escrituração contém um grupo incompleto ou divergente. A página foi preservada sem importação parcial.',
            'WORKFLOW_SOURCE_SCHEMA_CHANGED':'A estrutura da fonte mudou. Revise o perfil antes de continuar.',
            'WORKFLOW_SOURCE_PROFILE_INVALID':'Revise o perfil de leitura contábil e a configuração da fonte.',
            'CERTIFICATE_BINDING_REQUIRED':'Vincule um certificado válido para consultar a SEFAZ.',
            'WORKFLOW_SHARED_NSU_REVIEW':'A sequência compartilhada da SEFAZ exige revisão em Documentos fiscais.',
            'WORKFLOW_FISCAL_REVIEW_REQUIRED':'A consulta fiscal anterior exige revisão em Documentos fiscais antes de nova coleta.',
            'CURRENT_COMPANY_ELIGIBILITY_REQUIRED':'Atualize a atividade da empresa antes de retomar.',
            'WORKFLOW_DOCUMENT_LIMIT':'O limite desta coleta foi atingido; revise o escopo da pasta.',
            'WORKFLOW_ENGINE_REQUIRED':'Aguardando processamento das evidências.',
            'WORKFLOW_SOURCE_READ':'Dados da fonte recebidos com origem preservada.',
            'WORKFLOW_DOCUMENT_READ_FAILED':'Um documento não pôde ser preparado. Verifique acesso e versão e retome.',
        }.get(code,'A etapa encontrou um impedimento de acesso, formato ou configuração. Revise a fonte antes de retomar.')
