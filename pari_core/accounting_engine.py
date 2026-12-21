"""Conferência determinística e conservadora de evidências de uma empresa."""
from collections import defaultdict
from dataclasses import asdict
from datetime import date
import json
from pari_models.reconciliation import ReconciliationFinding
from .extraction import stable

RULE_VERSION='accounting-engine-1.0'


def reconcile(facts, request, *, company_tax_id, source_gaps=()):
    findings=[]
    def finding(rule,status,items=(),*,account=None,period=None,message):
        findings.append(asdict(ReconciliationFinding(rule_id=rule,status=status,bank_account=account,period=period,
            fact_ids=tuple(sorted({x['id'] for x in items})),message=message)))
    identities=defaultdict(list)
    for item in facts:
        if item['company_tax_id']!=company_tax_id:
            finding('company-isolation','FAIL',[item],message='Evidência de outra empresa bloqueada.')
            continue
        identities[item['id']].append(item)
    unique=[]; conflicts=set(); duplicates=0
    for key,versions in identities.items():
        if len({v['payload_json'] for v in versions})>1:
            conflicts.add(key)
            finding('identity-conflict','FAIL',versions,message='A mesma identidade possui versões divergentes; nenhuma foi conciliada.')
        else:
            merged=dict(versions[0]); merged['provenance']=[]
            seen=set()
            for version in versions:
                for origin in version['provenance']:
                    identity=(origin['source_document_id'],origin['sha256'],origin['locator'])
                    if identity not in seen:seen.add(identity);merged['provenance'].append(origin)
            unique.append(merged);duplicates+=len(versions)-1
    payload={f['id']:json.loads(f['payload_json']) for f in unique}
    by_external=defaultdict(list)
    for f in unique:by_external[(f['kind'],f['external_id'])].append(f)
    chart={}
    for f in unique:
        if f['kind']=='chart':
            for row in payload[f['id']].get('accounts',[]):
                if isinstance(row,dict) and isinstance(row.get('id'),str):
                    if row['id'] in chart and chart[row['id']]!=row:chart[row['id']]={'active':False}
                    else:chart[row['id']]=row
    chosen=set(request.bank_accounts)
    selected=[f for f in unique if (not f['accrual_period'] or int(f['accrual_period'][:4]) in request.years)
        and (not chosen or not f['bank_account'] or f['bank_account'] in chosen)]
    def number(v,*,positive=False):return type(v) is int and abs(v)<=9007199254740991 and (v>0 if positive else True)
    valid_entries=[]; frozen=[]
    for f in selected:
        if f['kind'] not in {'entry','payroll'}:continue
        r=payload[f['id']]
        if f['kind']=='payroll' and r.get('detail_status')=='FROZEN_BY_USER_MISSING_PAYROLL_DOCUMENTS':
            frozen.append(f)
            finding('payroll-detail','FROZEN_BY_USER_MISSING_PAYROLL_DOCUMENTS',[f],period=f['accrual_period'],message='Detalhamento congelado pelo responsável por ausência documental; não validado.')
            continue
        components=r.get('components',[]);debit=credit=0;valid=len(components)>=2;bank_amount=0;has_bank=False
        refs=r.get('document_refs',[])
        documented=isinstance(refs,list) and bool(refs) and all(isinstance(ref,str) and len(by_external[('invoice',ref)]+by_external[('payroll',ref)])==1 for ref in refs)
        for component in components:
            if not isinstance(component,dict):valid=False;continue
            account=chart.get(component.get('account_id'),{});amount=component.get('amount_minor');side=component.get('side')
            if not number(amount,positive=True) or side not in {'debit','credit'} or account.get('active') is not True:
                valid=False;continue
            debit+=amount if side=='debit' else 0;credit+=amount if side=='credit' else 0
            if account.get('bank_account')==f['bank_account'] and f['bank_account'] is not None:
                has_bank=True;bank_amount+=amount if side=='debit' else -amount
            if f['kind']=='payroll' and (not component.get('purpose') or not component.get('document_locator')):valid=False
        valid=valid and debit==credit and debit>0
        if f['kind']=='payroll':
            stage=r.get('stage')
            purposes={c.get('purpose') for c in components if isinstance(c,dict)}
            valid=valid and isinstance(r.get('employee_ref'),str) and bool(r['employee_ref']) and stage in {'provision','net-payment','tax-guide'}
            if stage=='provision' and has_bank:valid=False
            if stage=='net-payment' and purposes & {'fgts','inss','irrf','tax-guide'}:valid=False
            if stage in {'net-payment','tax-guide'} and not has_bank:valid=False
        if not valid:
            finding('documented-balanced-components','FAIL',[f],account=f['bank_account'],period=f['accrual_period'],message='Componentes, plano de contas ou partidas inconsistentes; nenhuma correção automática.')
            continue
        if f['kind']=='payroll':
            finding('payroll-documented-components','PASS',[f],period=f['accrual_period'],message='Componentes documentados e balanceados; pagamento líquido e guias exigem fatos próprios.')
            continue
        if not documented:
            finding('entry-documentation','PENDING',[f],account=f['bank_account'],period=f['accrual_period'],message='Faltam documentos ou há referência ambígua; escrituração balanceada não comprova suporte documental.')
        if has_bank:
            item=dict(f);item['bank_amount']=bank_amount;item['documented']=documented
            valid_entries.append(item)
        else:
            finding('provision-separated','PASS' if documented else 'PENDING',[f],period=f['accrual_period'],message='Provisão sem movimento bancário mantida separada da baixa; consulte os documentos vinculados.')
    # Reutilização de obrigação na mesma natureza não gera nova baixa/provisão.
    obligations=defaultdict(list)
    existing_entries=defaultdict(list)
    for f in selected:
        if f['kind']=='entry':
            r=payload[f['id']]
            if r.get('existing_entry_id'):existing_entries[r['existing_entry_id']].append(f)
            if r.get('obligation_id') and r.get('purpose') in {'provision','settlement','payroll-net','tax-guide'}:
                obligations[(r['obligation_id'],r['purpose'])].append(f)
    repeated=set()
    for group in existing_entries.values():
        if len(group)>1:
            repeated.update(f['id'] for f in group)
            finding('existing-entry-duplicate','FAIL',group,message='O mesmo lançamento existente foi referenciado por registros distintos; revisão necessária.')
    for group in obligations.values():
        if len(group)>1:
            repeated.update(f['id'] for f in group)
            finding('existing-obligation-duplicate','FAIL',group,message='Mais de uma escrituração para a mesma obrigação/natureza; revisão necessária antes de nova provisão ou baixa.')
    groups=defaultdict(lambda:{'bank':[],'entries':[]})
    banks=[f for f in selected if f['kind']=='bank']
    for bank in banks:
        if not bank['reference']:
            finding('bank-reference','PENDING',[bank],account=bank['bank_account'],period=bank['accrual_period'],message='Movimento sem referência documental; valor ou nome isolado não confirma correspondência.')
        else:groups[(bank['bank_account'],bank['reference'])]['bank'].append(bank)
    for entry in valid_entries:
        if entry['id'] not in repeated and entry['reference']:groups[(entry['bank_account'],entry['reference'])]['entries'].append(entry)
        elif not entry['reference']:finding('entry-bank-reference','PENDING',[entry],account=entry['bank_account'],period=entry['accrual_period'],message='Escrituração sem referência bancária verificável.')
    matched=set();matches=[]
    for (account,ref),group in groups.items():
        bank,entries=group['bank'],group['entries'];items=bank+entries
        if not bank or not entries:
            finding('bank-ledger-correspondence','PENDING',items,account=account,message='Referência sem contraparte no extrato ou na escrituração.')
            continue
        if len(bank)>1 and len(entries)>1:
            finding('ambiguous-many-to-many','PENDING',items,account=account,message='Referência reutilizada em múltiplos movimentos e lançamentos; não combinada por soma.')
            continue
        dates=[date.fromisoformat(str(f['occurred_on'])) for f in items if f['occurred_on']]
        if len(dates)!=len(items) or (max(dates)-min(dates)).days>7:
            finding('bank-ledger-date','PENDING',items,account=account,message='Datas de pagamento e escrituração sem proximidade comprovada; revisão necessária para esta referência.')
            continue
        bank_total=sum(b['amount_minor'] for b in bank)
        if not number(bank_total):
            finding('amount-limit','FAIL',items,account=account,message='Somatório excede o limite monetário de apresentação exata.')
            continue
        same=bank_total==sum(e['bank_amount'] for e in entries)
        if not same:
            finding('bank-ledger-amount','FAIL',items,account=account,message='Valor bancário diverge da escrituração vinculada.')
            continue
        documented=all(e['documented'] for e in entries)
        matched.update(b['id'] for b in bank)
        matches.append({'id':stable(account,ref,*sorted(x['id'] for x in items)),'bank_account':account,'reference':ref,
            'bank_ids':[b['id'] for b in bank],'entry_ids':[e['id'] for e in entries],
            'amount_minor':sum(b['amount_minor'] for b in bank),'status':'PASS' if documented else 'PENDING'})
        finding('bank-ledger-correspondence','PASS' if documented else 'PENDING',items,account=account,
            message='Movimento e escrituração correspondem com suporte documental.' if documented else 'Movimento e escrituração correspondem, mas o suporte documental está pendente.')
    for invoice in selected:
        if invoice['kind']!='invoice':continue
        r=payload[invoice['id']]
        withholdings=r.get('withholdings',{})
        if not isinstance(withholdings,dict) or any(not number(v) or v<0 for v in withholdings.values()):
            finding('documented-withholdings','FAIL',[invoice],message='Retenções inválidas; nenhum valor será estimado.')
        elif withholdings:
            linked=[e for e in selected if e['kind']=='entry' and invoice['external_id'] in payload[e['id']].get('document_refs',[])]
            for tax,amount in withholdings.items():
                recorded=sum(c.get('amount_minor',0) for e in linked for c in payload[e['id']].get('components',[]) if isinstance(c,dict) and c.get('tax_kind')==tax and number(c.get('amount_minor')) and c.get('side')=='credit')
                finding('documented-withholdings','PASS' if recorded==amount else 'PENDING',[invoice,*linked],period=invoice['accrual_period'],message='Retenção documentada conferida.' if recorded==amount else 'Retenção documentada ainda sem escrituração correspondente; não calculada por diferença.')
    coverage=defaultdict(set);balances=defaultdict(list)
    for f in selected:
        r=payload[f['id']]
        if f['kind']=='coverage' and r.get('complete') is True and r.get('source_role') in {'bank','ledger','documents'}:
            coverage[(f['bank_account'],f['accrual_period'])].add(r['source_role'])
        if f['kind']=='balance':balances[(f['bank_account'],f['accrual_period'])].append(f)
    accounts=sorted(chosen or {f['bank_account'] for f in selected if f['bank_account']})
    if len(accounts)>100:
        finding('account-limit','FAIL',message='Mais de cem contas identificadas; delimite as contas da solicitação antes de conferir.')
        accounts=accounts[:100]
    months=[]
    for account in accounts:
        previous=None;previous_period=None
        for year in request.years:
            for month in range(1,13):
                period=f'{year}-{month:02d}';movements=[f for f in banks if f['bank_account']==account and f['accrual_period']==period]
                bs=balances[(account,period)];opening=closing=None;balance_status='PENDING'
                if len(bs)==1:
                    r=payload[bs[0]['id']];opening=r.get('opening_minor');closing=r.get('closing_minor')
                    if number(opening) and number(closing):balance_status='PASS' if opening+sum(x['amount_minor'] for x in movements)==closing else 'FAIL'
                contiguous=previous_period is not None and (year*12+month)==previous_period+1
                if contiguous and previous is not None and opening is not None and previous!=opening:
                    balance_status='FAIL'
                    finding('period-continuity','FAIL',bs,account=account,period=period,message='Saldo de abertura diverge do encerramento anterior, inclusive entre exercícios.')
                previous=closing if number(closing) else None;previous_period=year*12+month
                complete=coverage[(account,period)]=={'bank','ledger','documents'}
                movement=sum(x['amount_minor'] for x in movements)
                if not number(movement):
                    finding('amount-limit','FAIL',movements,account=account,period=period,message='Somatório mensal excede o limite monetário seguro; resultado bloqueado.')
                    movement=None
                local_findings=[f for f in findings if f['bank_account']==account and (f['period'] is None or f['period']==period)]
                status='FAIL' if balance_status=='FAIL' or any(f['status']=='FAIL' for f in local_findings) else ('PASS' if complete and balance_status=='PASS' and all(m['id'] in matched for m in movements) and all(f['status']=='PASS' for f in local_findings) else 'PENDING')
                months.append({'bank_account':account,'period':period,'opening_minor':opening,'closing_minor':closing,
                    'movement_minor':movement if 'bank' in coverage[(account,period)] else None,
                    'balance_status':balance_status,'coverage':sorted(coverage[(account,period)]),'status':status})
    if not accounts:finding('bank-accounts','PENDING',message='Nenhuma conta bancária identificada nas evidências.')
    for gap in source_gaps:finding('source-coverage','PENDING',message=gap)
    overall='FAIL' if any(f['status']=='FAIL' for f in findings) or any(m['status']=='FAIL' for m in months) else ('PASS' if months and all(m['status']=='PASS' for m in months) and all(f['status']=='PASS' for f in findings) else 'PENDING')
    return {'rule_version':RULE_VERSION,'status':overall,'matches':matches,'findings':findings,'months':months,
        'facts':unique,'duplicates_merged':duplicates,'conflicts':len(conflicts),'bank_movements':len(banks),
        'matched_bank_movements':len(matched),'source_writes':False}
