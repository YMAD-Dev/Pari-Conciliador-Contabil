"""Artefatos das fases anteriores à comparação, com fontes e lacunas explícitas."""
import hashlib,json
from .workflow import now,packed
from pari_sdk.contracts import ConnectorError


def execute_phase(flow,run,node):
    db=flow.db;scope={k:run[k] for k in ['source_instance_id','company_code']};request=json.loads(run['request_json'])
    engine=next(n for n in flow.nodes(run['id']) if n['kind']=='engine')
    cp=json.loads(node['checkpoint_json']);engine_cp=json.loads(engine['checkpoint_json'])
    if node['kind']=='inventory':
        fingerprint=flow.input_hash(run)
        candidate=cp if cp.get('input_hash')==fingerprint else engine_cp if engine_cp.get('input_hash')==fingerprint else {}
        previous=db.execute('SELECT * FROM engine_runs WHERE id=?',(candidate.get('engine_id',''),)).fetchone()
        job=dict(previous) if previous and previous['state'] in {'queued','interrupted','succeeded'} else flow.app.engine.queue({**scope,'years':request['years']})
        cp={'engine_id':job['id'],'input_hash':fingerprint}
        db.execute('INSERT OR IGNORE INTO workflow_engine_links VALUES(?,?,?)',(job['id'],run['id'],run['revision']))
        db.execute('UPDATE workflow_nodes SET checkpoint_json=? WHERE id=?',(packed(cp),engine['id']))
        result=flow.app.engine.run({'id':job['id']},incremental=True,extract_only=True,cancel_check=lambda:flow.row(run['id'])['state'] not in {'paused','cancelled'}) if job['state']!='succeeded' else {'state':'extracted','processed':job['processed'],'total':job['total']}
        cp.update({k:result[k] for k in ['processed','total'] if k in result})
        if result['state'] in {'queued','interrupted'}:
            flow._update(run,node,'queued','Inventariando e extraindo documentos verificados.',cp);return
        if result['state']!='extracted':raise ConnectorError(code='WORKFLOW_ENGINE_BLOCKED')
        documents=flow.app.engine.inputs(dict(db.execute('SELECT * FROM engine_runs WHERE id=?',(job['id'],)).fetchone()))
        output={'engine_id':job['id'],'documents':[{'id':d['id'],'sha256':d['sha256'],'size':d['size'],'source':d['source']} for d in documents],'coverage':'not-certified'}
    else:
        engine_id=engine_cp.get('engine_id')
        if not engine_id:raise ConnectorError(code='WORKFLOW_ENGINE_REQUIRED')
        facts=[]
        for row in db.execute('SELECT facts_json FROM engine_parts WHERE run_id=? ORDER BY ordinal',(engine_id,)):
            facts.extend(json.loads(row[0]))
            if len(facts)>100000:raise ValueError('Limite de fatos excedido.')
        if node['kind']=='patterns':
            patterns={};charts=[];existing=[]
            for fact in facts:
                if fact['company_tax_id']!=run['tax_id']:continue
                payload=json.loads(fact['payload_json'])
                if fact['kind']=='chart':charts.append(fact['id'])
                if fact['kind']=='entry':
                    existing.append(fact['id']);signature=packed([(c.get('account_id'),c.get('side')) for c in payload.get('components',[]) if isinstance(c,dict)])
                    key=hashlib.sha256(signature.encode()).hexdigest();item=patterns.setdefault(key,{'id':key,'components':json.loads(signature),'evidence_ids':[],'approval':'observed-not-approved'})
                    if len(item['evidence_ids'])<20:item['evidence_ids'].append(fact['id'])
            gaps=[] if charts else ['Plano de contas não identificado nas evidências.']
            historical=any(f.get('accrual_period') and f['accrual_period'][:4].isdigit() and int(f['accrual_period'][:4])<min(request['years']) for f in facts)
            if not historical:gaps.append('Referência histórica anterior aos exercícios não identificada nas evidências disponíveis.')
            output={'engine_id':engine_id,'chart_fact_ids':charts,'existing_entry_ids':existing,'patterns':list(patterns.values()),'scope':'available-evidence-only','gaps':gaps,'historical_reference_available':historical}
            cp={'engine_id':engine_id,'patterns':len(patterns),'existing_entries':len(existing),'gap_count':len(gaps)}
        else:
            banks=[f for f in facts if f['kind']=='bank' and f['company_tax_id']==run['tax_id']]
            output={'engine_id':engine_id,'bank_fact_ids':[f['id'] for f in banks],'accounts':sorted({f['bank_account'] for f in banks if f.get('bank_account')}),'scope':'available-evidence-only','coverage':'not-certified'}
            cp={'engine_id':engine_id,'bank_movements':len(banks),'accounts':len(output['accounts'])}
    encoded=packed(output)
    if len(encoded.encode())>24*1024*1024:raise ValueError('Artefato excede o limite.')
    db.execute('INSERT OR REPLACE INTO workflow_phase_artifacts VALUES(?,?,?,?)',(node['id'],run['id'],encoded,now()))
    flow._update(run,node,'succeeded','Etapa executada com rastreabilidade; lacunas e aprovações permanecem separadas.',cp)
