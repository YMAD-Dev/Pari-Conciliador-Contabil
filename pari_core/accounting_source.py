"""Leitura SQL genérica com mapa revisado, escopo exato e páginas de grupos inteiros."""
from collections import OrderedDict
from datetime import date
from decimal import Decimal
import hashlib,json,re
from uuid import uuid4
from pari_sdk.contracts import ConnectorError
from pari_sdk.discovery.postgres import quote_identifier
from .postgres import PostgresConnectionConfig,connect_read_only
from .extraction import cents
from .reconciliation_service import encode,now


def qualified(value):
    if not isinstance(value,str) or len(value.split('.'))!=2:raise ValueError('Relação revisada inválida.')
    return '.'.join(quote_identifier(part) for part in value.split('.'))


def validate_read_profile(raw,profile):
    keys={'version','movement_family','columns','account_catalog','evidence_sha256','period_policy','bank_accounts','sign_policy'}
    if not isinstance(raw,dict) or set(raw)!=keys or raw['version']!=1 or raw['period_policy']!='posting-book-month':raise ValueError('Perfil contábil incompatível.')
    if raw['sign_policy'] not in {'negative-debit','positive-debit'}:raise ValueError('Convenção de sinais não revisada.')
    if raw['movement_family'] not in profile['families']:raise ValueError('A família contábil não foi revisada.')
    qualified(raw['movement_family'])
    if not isinstance(raw['columns'],dict) or set(raw['columns'])!={'id','group_a','group_b','date','account','signed_amount'}:raise ValueError('Colunas contábeis inválidas.')
    for value in raw['columns'].values():quote_identifier(value)
    chart=raw['account_catalog']
    if not isinstance(chart,dict) or set(chart)!={'accounts','company_charts','id','code','name','account_chart','company_chart','company','posting_type','posting_value'}:raise ValueError('Plano de contas inválido.')
    qualified(chart['accounts']);qualified(chart['company_charts'])
    for key in ['id','code','name','account_chart','company_chart','company','posting_type']:quote_identifier(chart[key])
    if not isinstance(chart['posting_value'],str) or not 1<=len(chart['posting_value'])<=20:raise ValueError('Filtro contábil inválido.')
    if not isinstance(raw['evidence_sha256'],list) or not raw['evidence_sha256'] or any(not isinstance(v,str) or not re.fullmatch(r'[a-f0-9]{64}',v) for v in raw['evidence_sha256']):raise ValueError('Falta evidência da convenção de sinais.')
    if not isinstance(raw['bank_accounts'],dict) or len(raw['bank_accounts'])>100:raise ValueError('Mapeamento bancário inválido.')
    for company,mapping in raw['bank_accounts'].items():
        if not isinstance(company,str) or not isinstance(mapping,dict) or len(mapping)>100:raise ValueError('Mapeamento por empresa inválido.')
        for account,bank in mapping.items():
            if not isinstance(account,str) or not isinstance(bank,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',bank):raise ValueError('Conta bancária inválida.')
    return raw


def read_page(app,p,*,credential_check=None):
    app.engine.keys(p,{'source_instance_id','company_code','years','checkpoint','password'},{'workflow_id','node_id'})
    def guard():
        if credential_check is not None:credential_check()
        if 'workflow_id' in p or 'node_id' in p:
            scope=app.workflow.authorize_host({'id':p['workflow_id'],'node_id':p['node_id'],'operation':'accounting'})
            if (scope['source_instance_id'],scope['company_code'],scope['request']['years'])!=(p['source_instance_id'],p['company_code'],p['years']):raise ValueError('Escopo contábil alterado.')
    guard()
    company=app.fiscal_company(p['source_instance_id'],p['company_code'])
    source=app.instance(p['source_instance_id']);profile=app.source_context.profile(source['id'])
    raw=profile.get('accounting_read')
    if raw is None:raise ConnectorError(code='WORKFLOW_SOURCE_CAPABILITY_REQUIRED')
    validate_read_profile(raw,profile)
    years=p['years'];cp=p['checkpoint']
    if not isinstance(years,list) or not years or len(years)>10 or any(type(y) is not int or not 1900<=y<=date.today().year for y in years):raise ValueError('Anos inválidos.')
    if not isinstance(cp,dict) or set(cp)-{'month_index','cursor','entries','pages','quality_gaps','quarantine','error_code'}:raise ValueError('Checkpoint inválido.')
    index=cp.get('month_index',0)
    if type(index) is not int or not 0<=index<len(years)*12:raise ValueError('Competência inválida.')
    year=years[index//12];month=index%12+1;start=date(year,month,1);end=date(year+1,1,1) if month==12 else date(year,month+1,1)
    family=raw['movement_family'];schema,prefix=family.split('.')
    if not p['company_code'].isascii() or not p['company_code'].isdigit():raise ValueError('Código de empresa inválido.')
    relation=prefix+p['company_code'].zfill(profile['suffix_width'])
    inventory=app.source_context.inventory(source['id'],profile['database'])
    meta=next((r for r in inventory['relations'] if r['schema']==schema and r['name']==relation),None)
    if not meta or not set(raw['columns'].values())<={c['name'] for c in meta['columns']}:raise ConnectorError(code='WORKFLOW_SOURCE_SCHEMA_CHANGED')
    q=quote_identifier;c={k:q(v) for k,v in raw['columns'].items()};table=qualified(schema+'.'+relation)
    chart=raw['account_catalog'];a=qualified(chart['accounts']);e=qualified(chart['company_charts'])
    cursor=cp.get('cursor');condition='';args=[start,end]
    if cursor is not None:
        if not isinstance(cursor,list) or len(cursor)!=3 or any(not isinstance(v,str) or len(v)>128 for v in cursor):raise ValueError('Cursor inválido.')
        condition=f" AND ({c['date']}::date,{c['group_a']}::text,{c['group_b']}::text)>(%s,%s,%s)";args+=cursor
    config=PostgresConnectionConfig(**{**source['configuration'],'database':profile['database']})
    with connect_read_only(config,p['password']) as connection:
        guard()
        assigned=connection.execute(f"SELECT DISTINCT a.{q(chart['id'])}::text,a.{q(chart['code'])}::text,a.{q(chart['name'])}::text FROM {a} a JOIN {e} e ON e.{q(chart['company_chart'])}=a.{q(chart['account_chart'])} WHERE e.{q(chart['company'])}=%s AND a.{q(chart['posting_type'])}=%s ORDER BY 1 LIMIT 5001",(int(p['company_code']),chart['posting_value'])).fetchall()
        guard()
        groups=connection.execute(f"SELECT {c['date']}::date,{c['group_a']}::text,{c['group_b']}::text FROM {table} WHERE {c['date']}>=%s AND {c['date']}<%s {condition} GROUP BY 1,2,3 ORDER BY 1,2,3 LIMIT 51",args).fetchall()
        if any(any(v is None for v in group) for group in groups):raise ConnectorError(code='WORKFLOW_SOURCE_VALUE_MISSING')
        selected=groups[:50];rows=[]
        if selected:
            guard()
            placeholders=','.join(['(%s,%s,%s)']*len(selected));parameters=[start,end]+[v for g in selected for v in g]
            rows=connection.execute(f"SELECT {c['id']}::text,{c['date']}::date,{c['group_a']}::text,{c['group_b']}::text,{c['account']}::text,{c['signed_amount']}::numeric FROM {table} WHERE {c['date']}>=%s AND {c['date']}<%s AND ({c['date']}::date,{c['group_a']}::text,{c['group_b']}::text) IN ({placeholders}) ORDER BY 2,3,4,1 LIMIT 10001",parameters).fetchall()
    app.fiscal_company(p['source_instance_id'],p['company_code']);guard()
    if len(assigned)>5000 or len(rows)>10000 or any(v is None for row in assigned for v in row):raise ConnectorError(code='WORKFLOW_SOURCE_PAGE_LIMIT')
    evidence=encode({'source_instance_id':source['id'],'company_code':p['company_code'],'period':start.strftime('%Y-%m'),
        'source_relation':schema+'.'+relation,'profile_sha256':hashlib.sha256(encode(raw).encode()).hexdigest(),
        'rows':[[str(v) for v in row] for row in rows]}).encode()
    evidence_hash=hashlib.sha256(evidence).hexdigest()
    evidence_folder=app.directory.parent/'AccountingSourceEvidence';evidence_folder.mkdir(exist_ok=True)
    evidence_file=evidence_folder/(evidence_hash+'.json')
    if not evidence_file.exists():
        with evidence_file.open('xb') as file:file.write(evidence)
    if evidence_file.is_symlink() or evidence_file.read_bytes()!=evidence:raise ConnectorError(code='WORKFLOW_SOURCE_EVIDENCE_CHANGED')
    bank_map=raw['bank_accounts'].get(p['company_code'],{})
    accounts=[{'id':r[0],'code':r[1],'name':r[2],'active':True,'bank_account':bank_map.get(r[0]),'activity_policy':'reviewed-assigned-posting-accounts-read-only'} for r in assigned]
    records=[{'kind':'chart','external_id':'chart-'+source['id']+'-'+p['company_code'],'accounts':accounts}]
    grouped=OrderedDict()
    for movement,day,g1,g2,account,amount in rows:
        if any(v is None for v in [movement,day,g1,g2,account,amount]):raise ConnectorError(code='WORKFLOW_SOURCE_VALUE_MISSING')
        key=(day.isoformat(),g1,g2);grouped.setdefault(key,[]).append((movement,account,cents(format(amount,'f'))))
    quarantine=list(cp.get('quarantine',[]));quality_gaps=cp.get('quality_gaps',0);valid_groups=0
    if not isinstance(quarantine,list) or len(quarantine)>100 or type(quality_gaps) is not int or quality_gaps<0:raise ValueError('Quarentena inválida.')
    for (day,g1,g2),lines in grouped.items():
        key=hashlib.sha256(json.dumps([source['id'],p['company_code'],day,g1,g2]).encode()).hexdigest()
        if any(account not in {r[0] for r in assigned} for _,account,_ in lines) or any(value==0 for _,_,value in lines) or sum(v for _,_,v in lines)!=0 or len(lines)<2 or len(lines)>1000:
            quality_gaps+=1
            if len(quarantine)<100:quarantine.append({'id':key,'date':day,'code':'WORKFLOW_SOURCE_UNBALANCED_GROUP'})
            continue
        valid_groups+=1
        banks={bank_map[account] for _,account,_ in lines if account in bank_map}
        records.append({'kind':'entry','external_id':key,'existing_entry_id':key,'date':day,'period':day[:7],
            'bank_account':next(iter(banks)) if len(banks)==1 else None,'reference':None,
            'source_locator':schema+'.'+relation,'source_group':[g1,g2],'source_movement_ids':[m for m,_,_ in lines],'source_evidence_sha256':evidence_hash,
            'components':[{'account_id':account,'side':'debit' if (value<0)==(raw['sign_policy']=='negative-debit') else 'credit','amount_minor':abs(value)} for _,account,value in lines]})
    identifier=str(uuid4());content=encode({'schema':'pari-evidence-1','company_tax_id':company['tax_id'],'records':records}).encode()
    folder=app.directory.parent/'EngineIncoming';folder.mkdir(exist_ok=True);(folder/(identifier+'.bin')).write_bytes(content)
    app.engine.ingest({'source_instance_id':source['id'],'company_code':p['company_code'],'id':identifier,'name':f'accounting-{year}-{month:02d}-{index}-{hashlib.sha256(content).hexdigest()[:8]}.json','sha256':hashlib.sha256(content).hexdigest(),'size':len(content),
        'origin':{'provider':'accounting','source_id':source['id'],'external_id':evidence_hash,'locator':schema+'.'+relation+'/'+start.strftime('%Y-%m')}})
    more=len(groups)>50;next_cp={'month_index':index if more else index+1,'cursor':[selected[-1][0].isoformat(),selected[-1][1],selected[-1][2]] if more else None,'pages':cp.get('pages',0)+1,'entries':cp.get('entries',0)+valid_groups,'quality_gaps':quality_gaps,'quarantine':quarantine}
    return {'state':'queued' if more or index+1<len(years)*12 else ('needs_attention' if quality_gaps else 'succeeded'),'code':'WORKFLOW_SOURCE_READ','checkpoint':next_cp}
