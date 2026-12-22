"""Descoberta delimitada de pastas; nomes localizam, documentos não viram prova de titularidade."""
from datetime import datetime,timedelta,timezone
from difflib import SequenceMatcher
import hashlib,io,json,re,unicodedata
from pathlib import PurePosixPath
from uuid import uuid4
from pari_sdk.contracts import ConnectorError
from .repositories import timestamp

LEGAL={'de','da','do','das','dos','e','ltda','limitada','eireli','me','epp','sa','slu','ss'}
GENERIC={'empresa','empresas','servicos','comercio','industria','grupo','documentos','clientes','ativos','contabilidade'}
MAX_PAGES=1000
MAX_PROBES=500

def words(value):
    text=''.join(c for c in unicodedata.normalize('NFKD',value.casefold()) if not unicodedata.combining(c))
    return [w for w in re.findall(r'[a-z0-9]+',text) if not w.isdigit() and w not in LEGAL]

def similar(name,company):
    a=words(name);b=words(company)
    if not a or not b:return False
    if a==b:return True
    common=set(a)&set(b)
    if len(common)>=2 and common-GENERIC and len(common)/min(len(set(a)),len(set(b)))>=.66:return True
    if min(len(' '.join(a)),len(' '.join(b)))<5:return False
    return SequenceMatcher(None,' '.join(a),' '.join(b)).ratio()>=.87

def tax_ids(text):
    return {re.sub(r'\D','',m) for m in re.findall(r'(?<!\d)(?:\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{14})(?!\d)',text)}

def document_hint(content,name,target):
    """Apenas indício de localização, nunca validação financeira/fiscal."""
    suffix=PurePosixPath(name.lower()).suffix
    if len(content)>2*1024*1024:return None
    if suffix=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(content),strict=True)
        if reader.is_encrypted:return None
        if len(reader.pages)>100:return None
        text='\n'.join((p.extract_text() or '')[:24000] for p in reader.pages[:3])
    elif suffix in {'.xml','.txt','.json','.csv'}:text=content.decode('utf-8-sig',errors='replace')[:200000]
    else:return None
    found=tax_ids(text)
    return 'CNPJ da empresa encontrado no documento' if target in found else None


class FolderDiscovery:
    def __init__(self,flow):
        self.flow=flow;self.app=flow.app;self.db=flow.db
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS repository_folder_searches(
            node_id TEXT PRIMARY KEY,run_id TEXT NOT NULL,repository_id TEXT NOT NULL,search_id TEXT NOT NULL,
            fingerprint TEXT NOT NULL,state TEXT NOT NULL,checkpoint_json TEXT NOT NULL,candidates_json TEXT NOT NULL,
            decision_json TEXT,updated_at TEXT NOT NULL);
          CREATE TABLE IF NOT EXISTS repository_folder_decisions(
            id TEXT PRIMARY KEY,repository_id TEXT NOT NULL,source_instance_id TEXT NOT NULL,company_code TEXT NOT NULL,
            fingerprint TEXT NOT NULL,kind TEXT NOT NULL,details_json TEXT NOT NULL,created_at TEXT NOT NULL,valid_until TEXT NOT NULL);
        ''')

    def fingerprint(self,run,node):
        repository=self.app.repositories._row(node['source_id'])
        config=self.db.execute('SELECT configuration_json FROM connector_configurations WHERE instance_id=?',(node['source_id'],)).fetchone()
        try:company=self.app.fiscal_company(run['source_instance_id'],run['company_code'])
        except ConnectorError as error:
            if error.code!='CURRENT_COMPANY_ELIGIBILITY_REQUIRED':raise
            company=self.db.execute('SELECT name,tax_id FROM source_company_directory WHERE instance_id=? AND external_id=?',
                (run['source_instance_id'],run['company_code'])).fetchone()
            if not company or company['tax_id']!=run['tax_id']:raise ConnectorError(code='WORKFLOW_COMPANY_CHANGED')
        raw=[dict(repository),config[0] if config else None,run['source_instance_id'],run['company_code'],company['tax_id'],company['name']]
        # Creation timestamp/labels are harmless; never include credentials in this context.
        return hashlib.sha256(json.dumps(raw,sort_keys=True,default=str).encode()).hexdigest()

    def _get(self,node_id):
        row=self.db.execute('SELECT * FROM repository_folder_searches WHERE node_id=?',(node_id,)).fetchone()
        return dict(row) if row else None

    def _absence_current(self,run,row):
        last=self.db.execute('''SELECT kind FROM repository_folder_decisions WHERE repository_id=? AND source_instance_id=?
            AND company_code=? AND fingerprint=? AND valid_until>? ORDER BY created_at DESC LIMIT 1''',
            (row['repository_id'],run['source_instance_id'],run['company_code'],row['fingerprint'],timestamp())).fetchone()
        return bool(last and last['kind']=='absent')

    def _guard(self,run):
        current=self.flow.row(run['id'])
        if current['state'] in {'paused','cancelled','archived'}:raise ConnectorError(code='WORKFLOW_DISCOVERY_STOPPED')
        company=self.app.fiscal_company(run['source_instance_id'],run['company_code'])
        if company['tax_id']!=run['tax_id']:raise ConnectorError(code='WORKFLOW_COMPANY_CHANGED')

    def _conflict(self,run,node,folder):
        return bool(self.db.execute('''SELECT 1 FROM repository_folder_mappings WHERE repository_id=? AND folder_id=? AND enabled=1
            AND (source_instance_id<>? OR company_code<>?)''',(node['source_id'],folder,run['source_instance_id'],run['company_code'])).fetchone())

    def _candidate(self,candidates,run,node,folder,name,reason):
        existing=next((c for c in candidates if c['folder_id']==folder),None)
        if existing:
            if reason not in existing['reasons']:existing['reasons'].append(reason)
            return
        if len(candidates)>=30:raise ConnectorError(code='WORKFLOW_DISCOVERY_CANDIDATE_LIMIT')
        candidates.append({'id':str(uuid4()),'folder_id':folder,'name':name,'reasons':[reason],
            'conflict':self._conflict(run,node,folder),'requires_confirmation':not folder})

    def step(self,run,node):
        self._guard(run);fingerprint=self.fingerprint(run,node);row=self._get(node['id'])
        if row and row['state']=='absent' and not self._absence_current(run,row):
            self.db.execute('DELETE FROM repository_folder_searches WHERE node_id=?',(node['id'],));row=None
        if row is None or row['fingerprint']!=fingerprint:
            cp={'pending':[{'id':'','name':'Pasta principal','depth':0,'cursor':None}],'seen':[''],'probes':[],
                'pages':0,'folders':0,'documents':0,'errors':[]}
            self.db.execute('INSERT OR REPLACE INTO repository_folder_searches VALUES(?,?,?,?,?,?,?,?,NULL,?)',
                (node['id'],run['id'],node['source_id'],str(uuid4()),fingerprint,'searching',json.dumps(cp),'[]',timestamp()))
            row=self._get(node['id'])
            last=self.db.execute('''SELECT kind FROM repository_folder_decisions WHERE repository_id=? AND source_instance_id=?
                AND company_code=? AND fingerprint=? AND valid_until>? ORDER BY created_at DESC LIMIT 1''',
                (node['source_id'],run['source_instance_id'],run['company_code'],fingerprint,timestamp())).fetchone()
            if last and last['kind']=='absent':
                self.db.execute("UPDATE repository_folder_searches SET state='absent' WHERE node_id=?",(node['id'],))
                return self._absent()
        if row['decision_json']:
            return self._apply(run,node,row,json.loads(row['decision_json']))
        if row['state']=='absent':return self._absent()
        if row['state'] in {'choose','not_found','incomplete'}:return self._waiting(row['state'])
        cp=json.loads(row['checkpoint_json']);candidates=json.loads(row['candidates_json'])
        interrupted=cp.pop('inflight',None)
        if interrupted:
            cp['errors'].append('Uma leitura anterior foi interrompida; a busca permanece parcial.')
            if interrupted=='directory' and cp['pending']:cp['pending'].pop(0)
        probing=bool(cp['probes'])
        try:
            provider,context=self.app.repositories._adapter(node['source_id'])
            if cp['probes']:
                item=cp['probes'].pop(0);self._guard(run)
                cp['inflight']='document'
                self.db.execute('UPDATE repository_folder_searches SET checkpoint_json=? WHERE node_id=?',(json.dumps(cp),node['id']))
                content=provider.download(context,item['id'],expected_etag=item['version'])
                self._guard(run);cp['documents']+=1
                hint=document_hint(content,item['name'],run['tax_id'])
                if hint:self._candidate(candidates,run,node,item['folder'],item['folder_name'],hint)
            elif cp['pending']:
                current=cp['pending'][0]
                if cp['pages']>=MAX_PAGES or len(cp['seen'])>10000:raise ConnectorError(code='WORKFLOW_DISCOVERY_LIMIT')
                cp['inflight']='directory'
                self.db.execute('UPDATE repository_folder_searches SET checkpoint_json=? WHERE node_id=?',(json.dumps(cp),node['id']))
                self._guard(run);page=provider.list_directory(context,folder_id=current['id'],cursor=current['cursor']);self._guard(run)
                cp['pages']+=1
                matched=next((c for c in candidates if c['folder_id']==current['id']),None)
                for child in page.folders:
                    if child['id'] in cp['seen']:continue
                    cp['seen'].append(child['id']);cp['folders']+=1
                    name_match=similar(child['name'],run['company_name'])
                    cnpj_match=run['tax_id'] in tax_ids(child['name'])
                    if name_match or cnpj_match:self._candidate(candidates,run,node,child['id'],child['name'],'CNPJ no nome da pasta' if cnpj_match else 'Nome compatível com a empresa')
                    if not matched:
                        if current['depth']>=8:cp['errors'].append('Limite de profundidade; busca parcial.')
                        elif not self._conflict(run,node,child['id']):cp['pending'].append({'id':child['id'],'name':child['name'],'depth':current['depth']+1,'cursor':None})
                for resource in page.resources.resources:
                    name_match=similar(PurePosixPath(resource.name).stem,run['company_name'])
                    cnpj_match=run['tax_id'] in tax_ids(resource.name)
                    if name_match or cnpj_match:self._candidate(candidates,run,node,current['id'],current['name'],'Arquivo com nome ou CNPJ compatível: '+resource.name[:200])
                    identity_name=any(w in words(resource.name) for w in ['cnpj','cadastral','cadastro']) or ('contrato' in words(resource.name) and 'social' in words(resource.name))
                    if (identity_name or matched or cnpj_match) and 0<resource.size<=2*1024*1024 and PurePosixPath(resource.name.lower()).suffix in {'.pdf','.xml','.txt','.json','.csv'}:
                        if cp['documents']+len(cp['probes'])<MAX_PROBES and sum(p['folder']==current['id'] for p in cp['probes'])<3:
                            cp['probes'].append({'id':resource.resource_id,'name':resource.name,'version':resource.version,'folder':current['id'],'folder_name':current['name']})
                if page.resources.next_cursor:current['cursor']=page.resources.next_cursor
                else:cp['pending'].pop(0)
        except ConnectorError as error:
            if error.code in {'WORKFLOW_DISCOVERY_STOPPED','CURRENT_COMPANY_ELIGIBILITY_REQUIRED','WORKFLOW_COMPANY_CHANGED'}:raise
            cp['last_error_code']=error.code
            cp['errors'].append({'REPOSITORY_ROOT_CHANGED':'A identificação da pasta mudou. Confirme a pasta desta fonte em Documentos antes de pesquisar novamente.',
                'REPOSITORY_DIRECTORY_UNAVAILABLE':'A pasta não está acessível. Confira a rede, a sincronização e a permissão.',
                'REPOSITORY_LISTING_CHANGED':'O conteúdo mudou durante a busca. Pesquise novamente para conferir as opções atuais.'}.get(error.code,'Uma parte da fonte não pôde ser pesquisada. Confira o acesso ou reduza o escopo da busca.'))
            if error.code in {'WORKFLOW_DISCOVERY_LIMIT','WORKFLOW_DISCOVERY_CANDIDATE_LIMIT'}:cp['pending']=[];cp['probes']=[]
            elif not probing and cp['pending']:cp['pending'].pop(0)
        except Exception:
            cp['errors'].append('Um diretório ou documento não pôde ser conferido.')
            if not probing and cp['pending']:cp['pending'].pop(0)
        cp.pop('inflight',None)
        cp['errors']=list(dict.fromkeys(cp['errors']))[:10]
        state='searching' if cp['pending'] or cp['probes'] else ('incomplete' if cp['errors'] else 'choose' if candidates else 'not_found')
        self.db.execute('UPDATE repository_folder_searches SET state=?,checkpoint_json=?,candidates_json=?,updated_at=? WHERE node_id=?',
            (state,json.dumps(cp),json.dumps(candidates,ensure_ascii=False),timestamp(),node['id']))
        if state=='choose' and len(candidates)==1 and not candidates[0]['conflict'] and not candidates[0]['requires_confirmation']:
            return self._apply(run,node,self._get(node['id']),{'action':'select','candidate_ids':[candidates[0]['id']],'automatic':True})
        if state=='searching':return {'state':'queued','message':f"Localizando pastas da empresa: {cp['folders']} pastas e {cp['documents']} documentos de identificação conferidos."}
        return self._waiting(state)

    @staticmethod
    def _waiting(state):
        return {'state':'needs_attention','message':{'choose':'Encontrei opções de pasta. Abra esta etapa para confirmar quais pertencem à empresa.',
            'not_found':'Não encontrei uma pasta compatível. Confirme nesta etapa se não há documentos nesta fonte ou indique uma pasta.',
            'incomplete':'A busca ficou parcial por limite ou acesso. Revise as opções encontradas ou tente novamente; ausência não foi confirmada.'}[state]}

    @staticmethod
    def _absent():return {'state':'needs_attention','message':'Ausência de pasta confirmada pelo usuário nesta fonte. Isso não comprova ausência de movimento ou cobertura documental.'}

    def _apply(self,run,node,row,decision):
        self._guard(run)
        if row['fingerprint']!=self.fingerprint(run,node):raise ConnectorError(code='WORKFLOW_DISCOVERY_CHANGED')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            latest=self._get(node['id'])
            if latest['decision_json'] and json.loads(latest['decision_json'])!=decision:
                self.db.execute('COMMIT')
                return {'state':'queued','message':'Aplicando a decisão mais recente registrada por você.'}
            self.db.execute("UPDATE repository_folder_searches SET state='applying',decision_json=? WHERE node_id=?",(json.dumps(decision),node['id']))
            self.db.execute('COMMIT')
        except Exception:self.db.execute('ROLLBACK');raise
        if decision['action']=='rescan':
            self.db.execute('DELETE FROM repository_folder_searches WHERE node_id=?',(node['id'],))
            self.db.execute('UPDATE repository_folder_decisions SET valid_until=? WHERE repository_id=? AND source_instance_id=? AND company_code=?',(timestamp(),node['source_id'],run['source_instance_id'],run['company_code']))
            return {'state':'queued','message':'Nova busca solicitada. Os documentos já coletados foram preservados.'}
        if decision['action']=='absent':kind='absent'
        else:
            candidates=json.loads(row['candidates_json']);selected=[c for c in candidates if c['id'] in decision['candidate_ids']]
            if not selected or len(selected)!=len(decision['candidate_ids']):raise ValueError('Seleção expirada.')
            for candidate in selected:
                self._guard(run)
                if self._conflict(run,node,candidate['folder_id']):raise ConnectorError(code='WORKFLOW_DISCOVERY_MAPPING_CONFLICT')
                binding=self.app.repository_index.map_folder({'id':node['source_id'],'folder_id':candidate['folder_id'],'source_instance_id':run['source_instance_id'],'company_code':run['company_code']},preserve_other_company=True,configuration_hash=self.flow.config_hash)
                run.setdefault('_accepted_mapping_changes',[]).append((binding['configuration_before'],binding['configuration_after']))
            kind='selected'
        self.db.execute('INSERT OR IGNORE INTO repository_folder_decisions VALUES(?,?,?,?,?,?,?,?,?)',
            (row['search_id'],node['source_id'],run['source_instance_id'],run['company_code'],row['fingerprint'],kind,json.dumps(decision),timestamp(),(datetime.now(timezone.utc)+timedelta(days=7)).isoformat()))
        self.db.execute('UPDATE repository_folder_searches SET state=?,decision_json=NULL,updated_at=? WHERE node_id=?',('absent' if kind=='absent' else 'linked',timestamp(),node['id']))
        self.app.audit('repository.discovery.'+kind,node['source_id'])
        return self._absent() if kind=='absent' else {'state':'queued','message':'Pasta identificada e vinculada. A coleta continuará automaticamente; a identidade dos documentos ainda será conferida.'}

    def decide(self,p):
        self.flow.keys(p,{'id','node_id','search_id','action','candidate_ids'})
        run=self.flow.row(p['id']);row=self._get(p['node_id']);node=next((n for n in self.flow.nodes(run['id']) if n['id']==p['node_id'] and n['kind']=='repository'),None)
        if not row or not node or row['search_id']!=p['search_id'] or run['state'] in {'cancelled','archived'}:raise ValueError('Busca expirada.')
        if row['decision_json'] or row['state']=='applying':raise ValueError('A decisão anterior já aguarda aplicação.')
        if self.fingerprint(run,node)!=row['fingerprint']:raise ValueError('A configuração mudou. Pesquise novamente.')
        if p['action'] not in {'select','absent','rescan'} or not isinstance(p['candidate_ids'],list) or len(p['candidate_ids'])>30 or len(set(p['candidate_ids']))!=len(p['candidate_ids']):raise ValueError('Decisão inválida.')
        candidates=json.loads(row['candidates_json'])
        if p['action']=='select':
            selected=[c for c in candidates if c['id'] in p['candidate_ids']]
            if not selected or len(selected)!=len(p['candidate_ids']) or any(self._conflict(run,node,c['folder_id']) for c in selected):raise ValueError('Escolha pastas disponíveis desta busca.')
        elif p['candidate_ids']:raise ValueError('Seleção inválida.')
        if p['action']=='absent' and row['state'] not in {'not_found','choose'}:raise ValueError('A busca ainda não foi concluída.')
        self.db.execute('UPDATE repository_folder_searches SET decision_json=? WHERE node_id=?',(json.dumps({'action':p['action'],'candidate_ids':p['candidate_ids'],'automatic':False}),node['id']))
        return {'saved':True}

    def pending(self,identifier):
        rows=self.db.execute('''SELECT s.* FROM repository_folder_searches s JOIN document_repositories r ON r.id=s.repository_id
            WHERE s.run_id=? AND (s.decision_json IS NOT NULL OR s.state='absent') AND r.enabled=1''',(identifier,)).fetchall()
        run=self.flow.row(identifier);result=set()
        for raw in rows:
            row=dict(raw)
            if row['decision_json']:result.add(row['node_id'])
            elif not self._absence_current(run,row) and not self.db.execute('''SELECT 1 FROM repository_folder_mappings
                WHERE repository_id=? AND source_instance_id=? AND company_code=? AND enabled=1''',
                (row['repository_id'],run['source_instance_id'],run['company_code'])).fetchone():result.add(row['node_id'])
        return result

    def failed(self,node_id,code):
        row=self._get(node_id)
        if not row:return
        cp=json.loads(row['checkpoint_json']);cp['last_error_code']=code
        cp['errors']=list(dict.fromkeys(cp['errors']+['Não foi possível concluir a leitura ou aplicar toda a escolha. Confira o acesso e as pastas antes de tentar novamente.']))[:10]
        self.db.execute("UPDATE repository_folder_searches SET state='incomplete',decision_json=NULL,checkpoint_json=? WHERE node_id=?",(json.dumps(cp),node_id))

    def snapshot(self,node_id):
        row=self._get(node_id)
        if row is None:return None
        cp=json.loads(row['checkpoint_json'])
        return {'id':row['search_id'],'state':row['state'],'decision_pending':row['decision_json'] is not None,'pages':cp['pages'],'folders':cp['folders'],'documents':cp['documents'],
            'errors':cp['errors'],'candidates':[{'id':c['id'],'name':c['name'],'location':c['folder_id'] or 'Pasta principal','reasons':c['reasons'],'conflict':c['conflict']} for c in json.loads(row['candidates_json'])]}
