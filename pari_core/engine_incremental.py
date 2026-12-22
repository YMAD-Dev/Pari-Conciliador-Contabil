"""Unidades persistentes de extração; o coordenador não reinicia lotes inteiros."""
import json
from pathlib import Path
from .extraction import extract,VERSION
from .ocr import windows_ocr
from .accounting_engine import reconcile
from .reconciliation_service import encode,now
from pari_models.reconciliation import ReconciliationRequest
from pari_sdk.contracts import ConnectorError


def run_incremental(service,p,*,source_gaps,cancel_check=None,extract_only=False):
    service.keys(p,{'id'});db=service.db
    row=db.execute('SELECT * FROM engine_runs WHERE id=?',(p['id'],)).fetchone()
    if not row:raise ValueError('Conciliação não localizada.')
    job=dict(row)
    if job['state'] not in {'queued','interrupted'}:return {'id':job['id'],'state':job['state']}
    company=service.scope(job)
    if company['tax_id']!=job['tax_id']:raise ValueError('Identidade da empresa alterada.')
    claimed=db.execute("UPDATE engine_runs SET state='running',updated_at=? WHERE id=? AND state IN ('queued','interrupted')",(now(),job['id'])).rowcount
    if claimed!=1:return {'id':job['id'],'state':'running'}
    def stopped():
        if cancel_check and not cancel_check():
            db.execute("UPDATE engine_runs SET state='interrupted',updated_at=? WHERE id=?",(now(),job['id']))
            return True
        return False
    try:
        if stopped():return {'id':job['id'],'state':'interrupted'}
        checkpoint=db.execute('SELECT * FROM engine_checkpoints WHERE run_id=?',(job['id'],)).fetchone()
        if checkpoint is None:
            documents=service.inputs(job)
            if sum(d['size'] for d in documents)>512*1024*1024:raise ValueError('Conjunto documental excede 512 MiB.')
            serial=[{**d,'path':str(d['path'])} for d in documents]
            db.execute('INSERT INTO engine_checkpoints VALUES(?,?,0)',(job['id'],encode(serial)))
            db.execute('UPDATE engine_runs SET total=? WHERE id=?',(len(documents),job['id']))
            offset=0
        else:documents=json.loads(checkpoint['documents_json']);offset=checkpoint['next_index']
        if offset<len(documents):
            doc=documents[offset];facts=[]
            cache_version=VERSION+':'+Path(doc['name']).suffix.lower()
            try:
                content=service.read(Path(doc['path']),doc['sha256'],doc['size'])
                cached=db.execute('SELECT parsed_json FROM engine_parse_cache WHERE tax_id=? AND sha256=? AND version=?',(job['tax_id'],doc['sha256'],cache_version)).fetchone()
                if cached:
                    parsed=json.loads(cached[0])
                    for item in parsed['facts']:
                        for origin in item['provenance']:
                            origin.update(instance_id=job['source_instance_id'],source_document_id=doc['id'],sha256=doc['sha256'])
                else:
                    parsed=extract(content,name=doc['name'],tax_id=job['tax_id'],document_id=doc['id'],source_id=job['source_instance_id'],ocr=windows_ocr)
                    parsed['pages']=[{**r,'text':r['text'][:4000],'text_truncated':len(r['text'])>4000} for r in parsed.get('pages',[])]
                    if parsed['status'] in {'parsed','review-required','third-party','insufficient-document'}:
                        db.execute('INSERT OR REPLACE INTO engine_parse_cache VALUES(?,?,?,?)',(job['tax_id'],doc['sha256'],cache_version,encode(parsed)))
                facts=parsed.pop('facts')
            except Exception as error:
                parsed={'status':'blocked','error_code':error.code if isinstance(error,ConnectorError) else 'DOCUMENT_EXTRACTION_FAILED'}
            if stopped():return {'id':job['id'],'state':'interrupted'}
            if service.scope(job)['tax_id']!=job['tax_id']:raise ValueError('Identidade da empresa alterada.')
            origins=[dict(r) for r in db.execute('SELECT repository_id,resource_id,source_version FROM staged_document_sources WHERE document_id=?',(doc['id'],))] if doc['source']=='repository' else [dict(r) for r in db.execute('SELECT provider,source_id,external_id,locator,source_version FROM engine_input_sources WHERE input_id=?',(doc['id'],))]
            extraction={'document_id':doc['id'],'sha256':doc['sha256'],'source':doc['source'],'origins':origins,**parsed}
            db.execute('BEGIN IMMEDIATE')
            try:
                db.execute('INSERT OR REPLACE INTO engine_parts VALUES(?,?,?,?)',(job['id'],offset,encode(facts),encode(extraction)))
                db.execute('UPDATE engine_checkpoints SET next_index=? WHERE run_id=?',(offset+1,job['id']))
                db.execute("UPDATE engine_runs SET state='queued',processed=?,updated_at=? WHERE id=?",(offset+1,now(),job['id']))
                db.execute('COMMIT')
            except Exception:db.execute('ROLLBACK');raise
            return {'id':job['id'],'state':'queued','processed':offset+1,'total':len(documents)}
        if extract_only:
            db.execute("UPDATE engine_runs SET state='queued',updated_at=? WHERE id=?",(now(),job['id']))
            return {'id':job['id'],'state':'extracted','processed':len(documents),'total':len(documents)}
        facts=[];extractions=[];gaps=list(source_gaps) if source_gaps is not None else ['Cobertura remota ainda não comprovada.']
        for part in db.execute('SELECT * FROM engine_parts WHERE run_id=? ORDER BY ordinal',(job['id'],)):
            extracted=json.loads(part['extraction_json']);parsed_facts=json.loads(part['facts_json'])
            doc=documents[part['ordinal']]
            try:service.read(Path(doc['path']),doc['sha256'],doc['size'])
            except Exception:
                parsed_facts=[];extracted.update(status='blocked',error_code='DOCUMENT_STORAGE_CHANGED')
            facts.extend(parsed_facts);extractions.append(extracted)
            if len(facts)>100000:raise ValueError('Limite de fatos excedido.')
            if extracted['status'] not in {'parsed','third-party'}:gaps.append('Documento '+extracted['document_id']+': '+extracted['status'])
        request_data=json.loads(job['request_json'])
        req=ReconciliationRequest(**{**request_data,'years':tuple(request_data['years']),'bank_accounts':tuple(request_data['bank_accounts'])})
        result=reconcile(facts,req,company_tax_id=job['tax_id'],source_gaps=gaps)
        result.update(request=request_data,company_tax_id=job['tax_id'],extractions=extractions,remote_collection='workflow-reviewed' if source_gaps is not None else 'not-executed',checked_at=now())
        if stopped():return {'id':job['id'],'state':'interrupted'}
        if service.scope(job)['tax_id']!=job['tax_id']:raise ValueError('Empresa alterada.')
        encoded=encode(result)
        if len(encoded.encode())>24*1024*1024:raise ValueError('Resultado excede o limite.')
        db.execute("UPDATE engine_runs SET state='succeeded',result_json=?,updated_at=? WHERE id=?",(encoded,now(),job['id']))
        service.audit('engine.incremental.finished',job['id'],result['status'])
        return {'id':job['id'],'state':'succeeded','accounting_status':result['status'],'processed':len(documents),'total':len(documents)}
    except Exception:
        db.execute("UPDATE engine_runs SET state='blocked',error_code='ENGINE_EXECUTION_FAILED',updated_at=? WHERE id=?",(now(),job['id']))
        return {'id':job['id'],'state':'blocked','error_code':'ENGINE_EXECUTION_FAILED'}
