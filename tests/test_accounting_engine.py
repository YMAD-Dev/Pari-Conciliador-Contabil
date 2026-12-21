from copy import deepcopy
from dataclasses import asdict
from datetime import date
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from uuid import uuid4

from pari_models.reconciliation import ReconciliationRequest
from pari_core.extraction import extract
from pari_core.accounting_engine import reconcile
from pari_core.local_app import LocalApplication
from pari_core.reconciliation_service import ReconciliationService

TAX='04252011000110'
OTHER='11111111000191'
REQUEST=ReconciliationRequest(source_instance_id='test-source',company_code='42',years=(2024,2025))


def document(records,tax=TAX):return json.dumps({'schema':'pari-evidence-1','company_tax_id':tax,'records':records}).encode()
def parsed(records,doc='test-document'):
    return extract(document(records),name='evidence.json',tax_id=TAX,document_id=doc,source_id='test-source')['facts']
def chart():return {'kind':'chart','external_id':'chart-v1','accounts':[{'id':'bank','active':True,'bank_account':'bank-1'},{'id':'payable','active':True}]}
def bank(external='txn-1',amount=-10000,reference='payment-1',day='2025-01-02'):
    return {'kind':'bank','external_id':external,'date':day,'bank_account':'bank-1','amount_minor':amount,'reference':reference}
def invoice():return {'kind':'invoice','external_id':'invoice-1','date':'2025-01-01','amount_minor':10000,'issuer':OTHER,'recipient':TAX}
def entry(external='entry-1',amount=10000,reference='payment-1'):
    return {'kind':'entry','external_id':external,'date':'2025-01-02','bank_account':'bank-1','reference':reference,'document_refs':['invoice-1'],
        'components':[{'account_id':'payable','side':'debit','amount_minor':amount},{'account_id':'bank','side':'credit','amount_minor':amount}]}
def run(records,**kwargs):return reconcile(parsed(records),REQUEST,company_tax_id=TAX,**kwargs)


class ExtractionTests(unittest.TestCase):
    def test_request_years_and_selection(self):
        for years in [(2025,2024),(2025,2025),(True,),(),(date.today().year+1,)]:
            with self.assertRaises(ValueError):ReconciliationRequest(source_instance_id='s',company_code='42',years=years)

    def test_exact_cents_and_company_are_required(self):
        for amount in [1.5,True,9007199254740992]:
            with self.assertRaises(ValueError):parsed([bank(amount=amount)])
        with self.assertRaises(Exception):extract(document([bank()],OTHER),name='x.json',tax_id=TAX,document_id='d',source_id='s')
        with self.assertRaises(Exception):parsed([{**bank(),'currency':'USD'}])

    def test_csv_does_not_infer_identity_or_round_values(self):
        csv=b'company_tax_id;bank_account;external_id;date;amount;reference;description\n04252011000110;bank-1;t1;2025-01-02;-123.45;ref-1;Pagamento\n'
        result=extract(csv,name='bank.csv',tax_id=TAX,document_id='d',source_id='s')
        self.assertEqual(result['facts'][0]['amount_minor'],-12345)
        self.assertEqual(result['facts'][0]['provenance'][0]['locator'],'line:2')
        with self.assertRaises(Exception):extract(csv.replace(b'-123.45',b'-123.456'),name='x.csv',tax_id=TAX,document_id='d',source_id='s')

    def test_duplicate_json_keys_rejected(self):
        with self.assertRaises(Exception):extract(b'{"schema":"a","schema":"b"}',name='x.json',tax_id=TAX,document_id='d',source_id='s')

    def test_xlsx_rejects_formulas_and_preserves_zeroes(self):
        from openpyxl import Workbook
        book=Workbook();sheet=book.active;sheet.title='Movimentos'
        sheet.append(['company_tax_id','bank_account','external_id','date','amount','reference','description'])
        sheet.append([TAX,'bank-001','0001','2025-01-02','-10.01','ref','Teste'])
        output=BytesIO();book.save(output)
        result=extract(output.getvalue(),name='x.xlsx',tax_id=TAX,document_id='d',source_id='s')
        self.assertEqual(result['facts'][0]['external_id'],'0001')
        sheet['E2']='=1+1';output=BytesIO();book.save(output)
        with self.assertRaises(Exception):extract(output.getvalue(),name='x.xlsx',tax_id=TAX,document_id='d',source_id='s')

    def test_ocr_only_for_empty_text_and_never_creates_accounting_facts(self):
        calls=[]
        def ocr(content,suffix,page):calls.append(page);return {'text':'Synthetic scanned receipt','confidence':0.92}
        r=extract(b'synthetic-image',name='x.png',tax_id=TAX,document_id='d',source_id='s',ocr=ocr)
        self.assertEqual(calls,[1]);self.assertEqual(r['facts'],[]);self.assertEqual(r['status'],'review-required')
        r=extract(b'synthetic-image',name='x.png',tax_id=TAX,document_id='d',source_id='s')
        self.assertEqual(r['status'],'ocr-required')

    def test_pdf_empty_page_requires_ocr_and_is_bounded(self):
        from pypdf import PdfWriter
        writer=PdfWriter();writer.add_blank_page(width=100,height=100);output=BytesIO();writer.write(output)
        r=extract(output.getvalue(),name='x.pdf',tax_id=TAX,document_id='d',source_id='s')
        self.assertEqual(r['status'],'ocr-required')

    def test_ofx_exact_identity_fitid_and_money(self):
        data=('<OFX><TAXID>'+TAX+'<BANKID>001<BRANCHID>0001<ACCTID>0000123<STMTTRN><FITID>001<DTPOSTED>20250102120000<TRNAMT>-10.02<CHECKNUM>ref-1</STMTTRN></OFX>').encode()
        result=extract(data,name='bank.ofx',tax_id=TAX,document_id='d',source_id='s')
        self.assertEqual(result['facts'][0]['amount_minor'],-1002)
        with self.assertRaises(Exception):extract(data.replace(TAX.encode(),OTHER.encode()),name='bank.ofx',tax_id=TAX,document_id='d',source_id='s')

    def test_nfe_items_and_explicit_withholding_without_assuming_net_payment(self):
        key='35'+'1'*42
        xml=('<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe'+key+'"><ide><dhEmi>2025-01-02T10:00:00-03:00</dhEmi></ide><emit><CNPJ>'+OTHER+'</CNPJ></emit><dest><CNPJ>'+TAX+'</CNPJ></dest><det nItem="1"><prod><xProd>Item sintético</xProd><vProd>100.00</vProd></prod></det><total><ICMSTot><vNF>100.00</vNF></ICMSTot><retTrib><vIRRF>1.50</vIRRF></retTrib></total></infNFe></NFe></nfeProc>').encode()
        result=extract(xml,name='invoice.xml',tax_id=TAX,document_id='d',source_id='s')
        record=json.loads(result['facts'][0]['payload_json'])
        self.assertEqual(record['amount_minor'],10000);self.assertEqual(record['withholdings'],{'vIRRF':150})
        self.assertEqual(record['items'][0]['amount_minor'],10000);self.assertNotIn('net_payment',record)
        self.assertEqual(record['signature_state'],'unverified')


class AccountingTests(unittest.TestCase):
    def test_one_bank_to_multiple_entries(self):
        r=run([chart(),invoice(),bank(),entry('e1',6000),entry('e2',4000)])
        self.assertEqual(len(r['matches']),1);self.assertEqual(r['matches'][0]['status'],'PASS')
        self.assertEqual(r['matched_bank_movements'],1)
        self.assertEqual(r['status'],'PENDING') # Dois exercícios não têm cobertura documental.

    def test_multiple_banks_to_one_entry(self):
        r=run([chart(),invoice(),bank('t1',-6000),bank('t2',-4000),entry()])
        self.assertEqual(r['matched_bank_movements'],2)

    def test_values_alone_and_many_to_many_are_not_matches(self):
        r=run([chart(),invoice(),bank(reference=None),entry()]);self.assertFalse(r['matches'])
        r=run([chart(),invoice(),bank('t1',-6000),bank('t2',-4000),entry('e1',6000),entry('e2',4000)])
        self.assertFalse(r['matches']);self.assertTrue(any(f['rule_id']=='ambiguous-many-to-many' for f in r['findings']))

    def test_wrong_amount_and_inactive_chart_block(self):
        r=run([chart(),invoice(),bank(amount=-9000),entry()]);self.assertEqual(r['status'],'FAIL')
        c=chart();c['accounts'][0]['active']=False
        r=run([c,invoice(),bank(),entry()]);self.assertFalse(r['matches']);self.assertEqual(r['status'],'FAIL')

    def test_missing_documents_do_not_become_proven(self):
        r=run([chart(),bank(),entry()]);self.assertEqual(r['matches'][0]['status'],'PENDING')

    def test_dedup_preserves_origins_and_conflicting_identity_is_quarantined(self):
        facts=parsed([bank()],'doc-a')+parsed([bank()],'doc-b')
        r=reconcile(facts,REQUEST,company_tax_id=TAX)
        self.assertEqual(r['duplicates_merged'],1);self.assertEqual(len(r['facts'][0]['provenance']),2)
        facts+=parsed([bank(amount=-20000)],'doc-c')
        r=reconcile(facts,REQUEST,company_tax_id=TAX)
        self.assertEqual(r['conflicts'],1);self.assertEqual(r['bank_movements'],0)

    def test_cross_company_fact_never_enters_matching(self):
        facts=parsed([chart(),invoice(),bank(),entry()]);facts[2]['company_tax_id']=OTHER
        r=reconcile(facts,REQUEST,company_tax_id=TAX)
        self.assertEqual(r['bank_movements'],0);self.assertEqual(r['status'],'FAIL')

    def test_duplicate_obligation_is_not_reposted(self):
        e1={**entry('e1'),'obligation_id':'ob1','purpose':'settlement'};e2={**entry('e2'),'obligation_id':'ob1','purpose':'settlement'}
        r=run([chart(),invoice(),bank(),e1,e2]);self.assertFalse(r['matches'])
        self.assertTrue(any(f['rule_id']=='existing-obligation-duplicate' for f in r['findings']))

    def test_distinct_rows_reusing_existing_entry_are_blocked(self):
        e1={**entry('e1'),'existing_entry_id':'existing-1'};e2={**entry('e2'),'existing_entry_id':'existing-1'}
        r=run([chart(),invoice(),bank(),e1,e2]);self.assertFalse(r['matches'])
        self.assertTrue(any(f['rule_id']=='existing-entry-duplicate' for f in r['findings']))

    def test_reference_with_distant_dates_is_not_automatically_matched(self):
        r=run([chart(),invoice(),bank(day='2024-01-02'),entry()])
        self.assertFalse(r['matches']);self.assertTrue(any(f['rule_id']=='bank-ledger-date' for f in r['findings']))

    def test_documented_retention_is_checked_without_estimating(self):
        inv={**invoice(),'withholdings':{'vIRRF':150}}
        r=run([chart(),inv]);self.assertTrue(any(f['rule_id']=='documented-withholdings' and f['status']=='PENDING' for f in r['findings']))

    def test_aggregate_overflow_blocks_instead_of_rounding(self):
        r=run([bank('t1',9007199254740991),bank('t2',9007199254740991)])
        self.assertEqual(r['status'],'FAIL');self.assertIsNone(next(m for m in r['months'] if m['period']=='2025-01')['movement_minor'])

    def test_canonical_sdk_records_preserve_original_provenance_and_isolation(self):
        from datetime import datetime,timezone
        from pari_models.accounting import Company,FiscalIdentity,Provenance,BankTransaction,Money
        from pari_core.canonical_facts import from_canonical
        origin=Provenance(connector_id='test',instance_id='source',external_id='txn-1',source_document_id='original-document',locator='original-line:4',sha256='a'*64,observed_at=datetime.now(timezone.utc))
        company=Company(id='company',organization_id='org',company_id='company',provenance=(origin,),name='Synthetic',fiscal_identity=FiscalIdentity(country='BR',scheme='CNPJ',value=TAX,verified=True))
        transaction=BankTransaction(id='bank-txn',organization_id='org',company_id='company',provenance=(origin,),bank_account_id='bank-1',booked_on=date(2025,1,2),amount=Money(minor_units=100),description='Synthetic',occurrence_id='occurrence-1')
        fact=from_canonical(company,[transaction])[0]
        self.assertEqual(fact['provenance'][0]['locator'],'original-line:4')
        self.assertEqual(fact['reference'],'bank-txn')
        from dataclasses import replace
        with self.assertRaises(ValueError):from_canonical(company,[replace(transaction,company_id='another-company')])

    def test_payroll_multiple_components_and_frozen_detail(self):
        payroll={'kind':'payroll','external_id':'p1','period':'2025-01','employee_ref':'employee-1','stage':'provision','components':[{'account_id':'payable','side':'debit','amount_minor':10000,'purpose':'salary','document_locator':'page:1/line:2'},{'account_id':'payable','side':'credit','amount_minor':10000,'purpose':'net','document_locator':'page:1/line:3'}]}
        r=run([chart(),payroll]);self.assertTrue(any(f['rule_id']=='payroll-documented-components' and f['status']=='PASS' for f in r['findings']))
        payroll.update(detail_status='FROZEN_BY_USER_MISSING_PAYROLL_DOCUMENTS',components=[])
        r=run([chart(),payroll]);self.assertTrue(any(f['status']=='FROZEN_BY_USER_MISSING_PAYROLL_DOCUMENTS' for f in r['findings']))
        self.assertEqual(r['status'],'PENDING')

    def test_missing_balance_is_not_zero_and_year_continuity(self):
        r=run([bank()]);month=next(m for m in r['months'] if m['period']=='2025-01')
        self.assertIsNone(month['opening_minor']);self.assertIsNone(month['movement_minor'])
        records=[{'kind':'balance','external_id':'b1','period':'2024-12','bank_account':'bank-1','opening_minor':100,'closing_minor':100},
                 {'kind':'balance','external_id':'b2','period':'2025-01','bank_account':'bank-1','opening_minor':200,'closing_minor':200}]
        r=run(records);self.assertTrue(any(f['rule_id']=='period-continuity' for f in r['findings']))

    def test_full_declared_documentary_coverage_is_required_for_pass(self):
        records=[]
        for year in [2024,2025]:
            for month in range(1,13):
                period=f'{year}-{month:02d}'
                records.append({'kind':'balance','external_id':'balance-'+period,'period':period,'bank_account':'bank-1','opening_minor':1000,'closing_minor':1000})
                for role in ['bank','ledger','documents']:
                    records.append({'kind':'coverage','external_id':role+'-'+period,'period':period,'bank_account':'bank-1','source_role':role,'complete':True})
        r=run(records);self.assertEqual(r['status'],'PASS');self.assertEqual(len(r['months']),24)
        r=run(records,source_gaps=['Remote evidence unavailable']);self.assertEqual(r['status'],'PENDING')


class ServiceTests(unittest.TestCase):
    def test_private_import_worker_persistence_and_hash_verification(self):
        with tempfile.TemporaryDirectory() as temp:
            app=LocalApplication(Path(temp)/'Database')
            try:
                enabled=[True]
                def company(i,c):
                    if not enabled[0]:raise ValueError('Inactive')
                    return {'tax_id':TAX}
                service=ReconciliationService(app.db,Path(temp),company=company,audit=app.audit)
                content=document([chart(),invoice(),bank(),entry()]);identifier=str(uuid4());folder=Path(temp)/'EngineIncoming';folder.mkdir()
                (folder/(identifier+'.bin')).write_bytes(content)
                scope={'source_instance_id':'s','company_code':'42'}
                p={**scope,'id':identifier,'name':'ledger.json','sha256':hashlib.sha256(content).hexdigest(),'size':len(content)}
                self.assertFalse(service.ingest(p)['duplicate']);self.assertTrue(service.ingest(p)['duplicate'])
                job=service.queue({**scope,'years':[2024,2025]})
                self.assertEqual(service.run({'id':job['id']})['state'],'succeeded')
                self.assertEqual(service.run({'id':job['id']})['state'],'succeeded')
                report=service.report({**scope,'id':job['id']})
                self.assertEqual(len(report['report']['matches']),1);self.assertFalse(report['accounting_approved'])
                self.assertEqual(service.snapshot(scope)['runs'][0]['result']['fact_count'],4)
                enabled[0]=False
                with self.assertRaises(ValueError):service.report({**scope,'id':job['id']})
                enabled[0]=True;(folder/(identifier+'.bin')).write_bytes(b'tampered')
                job=service.queue({**scope,'years':[2025]});service.run({'id':job['id']})
                self.assertEqual(service.report({**scope,'id':job['id']})['report']['extractions'][0]['status'],'blocked')
                interrupted=service.queue({**scope,'years':[2025]})
                app.db.execute("UPDATE engine_runs SET state='running',updated_at='2000-01-01T00:00:00+00:00' WHERE id=?",(interrupted['id'],))
                state=next(r for r in service.snapshot(scope)['runs'] if r['id']==interrupted['id'])
                self.assertEqual(state['state'],'interrupted')
            finally:app.close()


if __name__=='__main__':unittest.main()
