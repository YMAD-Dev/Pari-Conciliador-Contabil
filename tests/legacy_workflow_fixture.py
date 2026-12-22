"""Fixture de banco antigo: não oferece um caminho legado na API de produção."""
import json

def create_legacy(flow,payload):
    identifier=flow.create(payload)['id']
    db=flow.db;raw=json.loads(flow.row(identifier)['request_json']);raw.pop('process_version',None);raw.pop('survey_mode',None)
    nodes=flow.nodes(identifier);sources=[n['id'] for n in nodes if n['kind'] in {'accounting','repository','fiscal','financial'}]
    db.execute('BEGIN IMMEDIATE')
    try:
        db.execute('UPDATE workflow_runs SET request_json=? WHERE id=?',(json.dumps(raw),identifier))
        db.execute("DELETE FROM workflow_nodes WHERE run_id=? AND kind IN ('inventory','patterns','normalization')",(identifier,))
        db.execute("UPDATE workflow_nodes SET dependencies_json=?,x=660 WHERE run_id=? AND kind='engine'",(json.dumps(sources),identifier))
        db.execute("UPDATE workflow_nodes SET x=980 WHERE run_id=? AND kind='validation'",(identifier,))
        db.execute("UPDATE workflow_nodes SET x=1300 WHERE run_id=? AND kind='report'",(identifier,))
        db.execute('COMMIT')
    except Exception:db.execute('ROLLBACK');raise
    return identifier
