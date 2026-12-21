from dataclasses import replace
from datetime import datetime,timedelta,timezone
from io import BytesIO
import hashlib
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from pari_sdk.certificates import CertificateBinding,BoundCertificateProvider,ProtectedSpreadsheetPasswordProvider,spreadsheet_password
from pari_sdk.contracts import ConnectorContext,ConnectorError,CredentialRef
from pari_sdk.fiscal import document_metadata
from pari_models.accounting import FiscalIdentity
from pari_core.fiscal import FiscalService
from pari_core.local_app import LocalApplication

TAX='04252011000110'
KEY='35'+'1'*42
SUMMARY=f'<resNFe xmlns="http://www.portalfiscal.inf.br/nfe"><chNFe>{KEY}</chNFe><CNPJ>{TAX}</CNPJ><dhEmi>2026-01-02T12:00:00-03:00</dhEmi><vNF>123.45</vNF></resNFe>'.encode()
FISCAL_DEPS=all(importlib.util.find_spec(name) for name in ['openpyxl','msoffcrypto','defusedxml'])


def full_invoice(extra='',recipient='22222222222222'):
    return (f'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe{KEY}">'
            f'<emit><CNPJ>11111111111111</CNPJ></emit><dest><CNPJ>{recipient}</CNPJ></dest>{extra}'
            f'<ide><dhEmi>2026-01-02T12:00:00-03:00</dhEmi></ide></infNFe></NFe>'
            f'<protNFe><infProt><chNFe>{KEY}</chNFe></infProt></protNFe></nfeProc>').encode()


class FiscalCompanyGateTests(unittest.TestCase):
    def test_initial_provider_rejects_cpf_with_an_actionable_error(self):
        with tempfile.TemporaryDirectory() as directory:
            app=LocalApplication(Path(directory))
            try:
                with patch.object(app,'_repository_company_eligible',return_value=True),patch.object(app.source_context,'companies',return_value=[{'external_id':'42','name':'Synthetic','tax_id':'11111111111'}]):
                    with self.assertRaises(ConnectorError) as error:app.fiscal_company('source','42')
                    self.assertEqual(error.exception.code,'FISCAL_CNPJ_REQUIRED')
            finally:app.close()


class CertificateTests(unittest.TestCase):
    def setUp(self):
        self.cert=CredentialRef(id='cert');self.password=CredentialRef(id='pass')
        now=datetime.now(timezone.utc)
        self.binding=CertificateBinding(organization_id='org',instance_id='source',company_id='42',tax_id=TAX,certificate=self.cert,password=self.password,valid_from=now-timedelta(days=1),valid_until=now+timedelta(days=1))
        self.provider=BoundCertificateProvider([self.binding])
        self.context=ConnectorContext(organization_id='org',instance_id='source',company_ids=frozenset({'42'}),granted_permissions=frozenset({'certificates.use'}),credential_refs=(self.cert,self.password))
        self.identity=FiscalIdentity(country='BR',scheme='CNPJ',value=TAX,verified=True)

    def test_resolves_references_with_full_scope(self):
        self.assertEqual(self.provider.resolve(self.context,self.identity),self.cert)
        self.assertEqual(self.provider.resolve_password(self.context,self.cert),self.password)

    def test_scope_permission_identity_and_revocation_fail_closed(self):
        for context in [replace(self.context,organization_id='other'),replace(self.context,instance_id='other'),replace(self.context,company_ids=frozenset({'43'})),replace(self.context,credential_refs=()),replace(self.context,granted_permissions=frozenset())]:
            with self.assertRaises(ConnectorError):self.provider.resolve(context,self.identity)
        with self.assertRaises(ConnectorError):self.provider.resolve(self.context,replace(self.identity,verified=False))

    def test_expired_ambiguous_certificate_rejected(self):
        for bindings in [[replace(self.binding,valid_until=datetime.now(timezone.utc)-timedelta(seconds=1))],[self.binding,self.binding]]:
            with self.assertRaises(ConnectorError):BoundCertificateProvider(bindings).resolve(self.context,self.identity)

    @unittest.skipUnless(FISCAL_DEPS,'Instale .[fiscal] para testar a planilha opcional.')
    def test_spreadsheet_provider_bootstraps_reference_without_an_existing_certificate_password(self):
        bound=BoundCertificateProvider([replace(self.binding,password=None)])
        self.assertEqual(bound.resolve(self.context,self.identity),self.cert)
        with self.assertRaises(ConnectorError):bound.resolve_password(self.context,self.cert)
        stored=[]
        def store(context,certificate,password):
            stored.append((context,certificate,password));return CredentialRef(id='new-password-ref')
        provider=ProtectedSpreadsheetPasswordProvider(certificate_provider=bound,
            workbook_reader=lambda _:self.workbook([['CNPJ','SENHA'],[TAX,'synthetic-password']]),
            workbook_password_reader=lambda _:None,store_reference=store,
            mapping={'sheet':None,'identity_column':'CNPJ','password_column':'SENHA'})
        self.assertEqual(provider.resolve_password(self.context,self.cert),CredentialRef(id='new-password-ref'))
        self.assertEqual(stored[0][2],'synthetic-password')
        with self.assertRaises(ConnectorError):provider.resolve_password(replace(self.context,company_ids=frozenset({'43'})),self.cert)

    @staticmethod
    def workbook(rows):
        from openpyxl import Workbook
        workbook=Workbook();page=workbook.active
        for row in rows:page.append(row)
        stream=BytesIO();workbook.save(stream);return stream.getvalue()

    def extract(self,content,password=None):
        return spreadsheet_password(content,tax_id=TAX,workbook_password=password,sheet=None,identity_column='CNPJ',password_column='SENHA')

    @unittest.skipUnless(FISCAL_DEPS,'Instale .[fiscal] para testar a planilha opcional.')
    def test_workbook_selects_exact_text_cnpj_without_formulas(self):
        content=self.workbook([['CNPJ','SENHA'],[TAX,'synthetic-known-password']])
        self.assertEqual(self.extract(content),'synthetic-known-password')
        for rows in [[['CNPJ','SENHA'],[TAX,'=A1']],[['CNPJ','SENHA'],[TAX,'a'],[TAX,'b']],[['WRONG','SENHA'],[TAX,'a']]]:
            with self.assertRaises(ConnectorError):self.extract(self.workbook(rows))

    @unittest.skipUnless(FISCAL_DEPS,'Instale .[fiscal] para testar a planilha opcional.')
    def test_encrypted_workbook_only_opens_with_supplied_known_password(self):
        from msoffcrypto.format.ooxml import OOXMLFile
        plain=self.workbook([['CNPJ','SENHA'],[TAX,'synthetic-certificate-password']]);encrypted=BytesIO()
        OOXMLFile(BytesIO(plain)).encrypt('synthetic-known-workbook-password',encrypted)
        self.assertEqual(self.extract(encrypted.getvalue(),'synthetic-known-workbook-password'),'synthetic-certificate-password')
        for password in [None,'incorrect-supplied-password']:
            with self.assertRaises(ConnectorError):self.extract(encrypted.getvalue(),password)


@unittest.skipUnless(FISCAL_DEPS,'Instale .[fiscal] para testar o parser fiscal opcional.')
class FiscalXmlTests(unittest.TestCase):
    def test_summary_is_partial_and_preserves_integer_money(self):
        metadata=document_metadata(SUMMARY,'resNFe_v1.01.xsd',TAX)
        self.assertEqual(metadata['kind'],'summary');self.assertEqual(metadata['total_minor'],12345)
        self.assertEqual(metadata['signature_state'],'unverified')

    def test_dtd_unknown_schema_and_invalid_amount_rejected(self):
        for content,schema in [(b'<!DOCTYPE n [<!ENTITY x SYSTEM "file:///secret">]><n>&x;</n>','resNFe_v1.01.xsd'),(SUMMARY,'unknown.xsd'),(SUMMARY.replace(b'123.45',b'NaN'),'resNFe_v1.01.xsd'),(SUMMARY.replace(b'123.45',b'1.234'),'resNFe_v1.01.xsd')]:
            with self.assertRaises(ConnectorError):document_metadata(content,schema,TAX)

    def test_full_document_requires_company_in_emit_or_dest(self):
        full=f'<nfeProc xmlns="http://www.portalfiscal.inf.br/nfe"><NFe><infNFe Id="NFe{KEY}"><emit><CNPJ>11111111111111</CNPJ></emit><dest><CNPJ>{TAX}</CNPJ></dest><ide><dhEmi>2026-01-02T12:00:00-03:00</dhEmi></ide></infNFe></NFe><protNFe><infProt><chNFe>{KEY}</chNFe></infProt></protNFe></nfeProc>'.encode()
        self.assertEqual(document_metadata(full,'procNFe_v4.00.xsd',TAX)['identity_state'],'xml-party-match')
        with self.assertRaises(ConnectorError):document_metadata(full,'procNFe_v4.00.xsd','22222222222222')

    def test_amount_exceeding_exact_json_integer_is_not_rounded(self):
        with self.assertRaises(ConnectorError):document_metadata(SUMMARY.replace(b'123.45',b'999999999999999.99'),'resNFe_v1.01.xsd',TAX)

    def test_authorized_third_party_access_is_not_accounting_ownership(self):
        xml=full_invoice(f'<autXML><CNPJ>{TAX}</CNPJ></autXML>')
        result=document_metadata(xml,'procNFe_v4.00.xsd',TAX)
        self.assertEqual(result['access_roles'],['authorized-xml'])
        self.assertEqual(result['accounting_scope'],'third-party-access-only')
        self.assertEqual(result['business_parties']['recipient'],'22222222222222')
        self.assertEqual(result['accounting_state'],'not-reconciled')

    def test_carrier_is_explicit_access_role_but_not_selected_company_operation(self):
        xml=full_invoice(f'<transp><transporta><CNPJ>{TAX}</CNPJ></transporta></transp>')
        result=document_metadata(xml,'procNFe_v4.00.xsd',TAX)
        self.assertEqual(result['access_roles'],['carrier']);self.assertEqual(result['accounting_scope'],'third-party-access-only')

    def test_arbitrary_cnpj_or_nested_fake_authorization_does_not_grant_access(self):
        for extra in [f'<entrega><CNPJ>{TAX}</CNPJ></entrega>',f'<det><autXML><CNPJ>{TAX}</CNPJ></autXML></det>']:
            with self.assertRaises(ConnectorError):document_metadata(full_invoice(extra),'procNFe_v4.00.xsd',TAX)
        direct=document_metadata(full_invoice(recipient=TAX),'procNFe_v4.00.xsd',TAX)
        self.assertEqual(direct['accounting_scope'],'selected-company');self.assertEqual(direct['access_roles'],['recipient'])


@unittest.skipUnless(FISCAL_DEPS,'Instale .[fiscal] para testar a aquisicao fiscal opcional.')
class FiscalQueueTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        self.db=sqlite3.connect(':memory:',isolation_level=None);self.db.row_factory=sqlite3.Row
        self.active=True;self.calls=0;self.result={'status':'138','last_nsu':'000000000000001','max_nsu':'000000000000001','documents':[{'nsu':'000000000000001','schema':'resNFe_v1.01.xsd','xml':SUMMARY.decode()}]}
        self.service=FiscalService(self.db,self.root,company=self.company,audit=lambda *a:None,transport=self)
        self.payload={'source_instance_id':'source','company_code':'42','period_from':'2026-01-01','period_to':'2026-01-31','authorized':True}

    def tearDown(self):self.db.close();self.temp.cleanup()

    def company(self,source,code):
        if not self.active:raise ConnectorError(code='CURRENT_COMPANY_ELIGIBILITY_REQUIRED')
        return {'tax_id':TAX}

    def fiscal_call(self,payload):
        self.calls+=1;raw=json.dumps(self.result).encode();identifier='aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee';folder=self.root/'FiscalIncoming';folder.mkdir(exist_ok=True);(folder/(identifier+'.json')).write_bytes(raw)
        return {'id':identifier,'sha256':hashlib.sha256(raw).hexdigest(),'size':len(raw)}

    def test_authorized_queue_deduplicates_and_preserves_xml_provenance(self):
        job=self.service.enqueue(self.payload);self.assertEqual(self.service.enqueue(self.payload)['id'],job['id'])
        result=self.service.run({'id':job['id']});self.assertEqual(result['state'],'succeeded')
        self.assertEqual(self.service.run({'id':job['id']})['state'],'succeeded');self.assertEqual(self.calls,1)
        scope={k:v for k,v in self.payload.items() if k!='authorized'};view=self.service.snapshot(scope)
        self.assertEqual(len(view['documents']),1);self.assertFalse(view['period_complete'])
        self.assertEqual(next((self.root/'FiscalDocuments').glob('*.xml')).read_bytes(),SUMMARY)
        with self.assertRaises(ConnectorError):self.service.enqueue(self.payload)

    def test_inactive_or_unauthorized_or_invalid_period_never_calls_host(self):
        for payload in [{**self.payload,'authorized':False},{**self.payload,'period_to':'2030-01-01'}]:
            with self.assertRaises(ConnectorError):self.service.enqueue(payload)
        self.active=False
        with self.assertRaises(ConnectorError):self.service.enqueue(self.payload)
        self.assertEqual(self.calls,0)

    def test_invalid_response_preserves_cursor_and_enforces_cooldown(self):
        self.result['documents'][0]['xml']='<broken>'
        job=self.service.enqueue(self.payload);result=self.service.run({'id':job['id']})
        self.assertEqual(result['state'],'blocked');self.assertEqual(self.db.execute('SELECT last_nsu FROM fiscal_cursors').fetchone()[0],'0'*15)
        with self.assertRaises(ConnectorError):self.service.enqueue(self.payload)

    def test_activity_change_during_download_blocks_storage(self):
        original=self.fiscal_call
        def changed(payload):
            result=original(payload);self.active=False;return result
        self.service.transport=type('Transport',(),{'fiscal_call':staticmethod(changed)})()
        job=self.service.enqueue(self.payload);self.assertEqual(self.service.run({'id':job['id']})['state'],'blocked')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM fiscal_documents').fetchone()[0],0)

    def test_no_documents_is_not_complete_and_656_keeps_cursor(self):
        for status in ['137','656']:
            self.result.update(status=status,documents=[],last_nsu='0'*15,max_nsu='0'*15)
            self.db.execute('DELETE FROM fiscal_jobs');self.db.execute('DELETE FROM fiscal_cursors')
            job=self.service.enqueue(self.payload);result=self.service.run({'id':job['id']})
            self.assertFalse(result['period_complete']);self.assertEqual(result['documents'],0)

    def test_656_server_cursor_requires_explicit_gap_acknowledgement_and_keeps_cooldown(self):
        self.result.update(status='656',documents=[],last_nsu='000000000000500',max_nsu='0'*15)
        job=self.service.enqueue(self.payload);self.service.run({'id':job['id']})
        cursor=self.db.execute('SELECT * FROM fiscal_cursors').fetchone()
        self.assertEqual(cursor['last_nsu'],'0'*15);self.assertEqual(cursor['server_nsu'],'000000000000500')
        payload={'source_instance_id':'source','company_code':'42','acknowledge_history_gap':False}
        with self.assertRaises(ConnectorError):self.service.adopt_server_cursor(payload)
        self.service.adopt_server_cursor({**payload,'acknowledge_history_gap':True})
        updated=self.db.execute('SELECT * FROM fiscal_cursors').fetchone()
        self.assertEqual(updated['next_allowed'],cursor['next_allowed']);self.assertEqual(updated['last_nsu'],'000000000000500')
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM fiscal_coverage_gaps').fetchone()[0],1)
        with self.assertRaises(ConnectorError):self.service.enqueue(self.payload)

    def test_interrupted_worker_has_unknown_result_and_never_retries_automatically(self):
        job=self.service.enqueue(self.payload)
        self.db.execute("UPDATE fiscal_jobs SET state='running',updated_at=? WHERE id=?",((datetime.now(timezone.utc)-timedelta(minutes=3)).isoformat(),job['id']))
        self.service.recover()
        self.assertEqual(self.db.execute('SELECT state FROM fiscal_jobs WHERE id=?',(job['id'],)).fetchone()[0],'interrupted')
        self.assertEqual(self.calls,0)

    def test_document_pages_are_bounded_stable_and_scoped_to_period(self):
        metadata=document_metadata(SUMMARY,'resNFe_v1.01.xsd',TAX)
        for i in range(211):
            self.db.execute('INSERT INTO fiscal_documents VALUES(?,?,?,?,?,?,?,?)',
                (str(i),TAX,f'{i+1:015d}','resNFe_v1.01.xsd',hashlib.sha256(str(i).encode()).hexdigest(),len(SUMMARY),json.dumps(metadata),datetime.now(timezone.utc).isoformat()))
        scope={k:v for k,v in self.payload.items() if k!='authorized'}
        first=self.service.snapshot(scope);second=self.service.snapshot({**scope,'before_nsu':first['next_cursor']})
        self.assertEqual(len(first['documents']),200);self.assertEqual(len(second['documents']),11)
        self.assertIsNone(second['next_cursor']);self.assertFalse(set(d['id'] for d in first['documents'])&set(d['id'] for d in second['documents']))
        self.assertLess(len(json.dumps(first).encode()),200*1024)
        self.assertEqual(self.service.snapshot({**scope,'period_from':'2026-02-01','period_to':'2026-02-28'})['documents'],[])
        with self.assertRaises(ConnectorError):self.service.snapshot({**scope,'before_nsu':'../other'})

    def test_failed_validation_retains_cache_and_reprocesses_without_network_or_shorter_cooldown(self):
        job=self.service.enqueue(self.payload)
        with patch('pari_core.fiscal.document_metadata',side_effect=ConnectorError(code='FISCAL_DOCUMENT_COMPANY_MISMATCH')):
            self.assertEqual(self.service.run({'id':job['id']})['state'],'blocked')
        row=self.db.execute('SELECT * FROM fiscal_jobs WHERE id=?',(job['id'],)).fetchone();self.assertTrue(row['response_id']);self.assertTrue(row['response_sha256'])
        before=self.db.execute('SELECT next_allowed FROM fiscal_cursors').fetchone()[0]
        result=self.service.reprocess({'id':job['id']});self.assertEqual(result['state'],'succeeded');self.assertEqual(self.calls,1)
        self.assertEqual(self.db.execute('SELECT next_allowed FROM fiscal_cursors').fetchone()[0],before)
        self.assertIsNone(self.db.execute('SELECT error_code FROM fiscal_jobs WHERE id=?',(job['id'],)).fetchone()[0])
        self.assertEqual(self.service.reprocess({'id':job['id']})['state'],'succeeded');self.assertEqual(self.calls,1)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM fiscal_documents').fetchone()[0],1)

    def test_cache_reprocess_checks_eligibility_digest_and_cursor(self):
        job=self.service.enqueue(self.payload)
        with patch('pari_core.fiscal.document_metadata',side_effect=ConnectorError(code='FISCAL_DOCUMENT_INVALID')):self.service.run({'id':job['id']})
        self.active=False;self.assertEqual(self.service.reprocess({'id':job['id']})['error_code'],'CURRENT_COMPANY_ELIGIBILITY_REQUIRED')
        self.active=True
        cache=next((self.root/'FiscalIncoming').glob('*.json'));cache.write_text('tampered')
        self.assertEqual(self.service.reprocess({'id':job['id']})['error_code'],'FISCAL_HANDOFF_INVALID')
        self.assertEqual(self.calls,1);self.assertEqual(self.db.execute('SELECT COUNT(*) FROM fiscal_documents').fetchone()[0],0)


if __name__=='__main__':unittest.main()
