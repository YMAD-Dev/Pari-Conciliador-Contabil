from contextlib import contextmanager
from datetime import date
from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from pari_core.local_app import LocalApplication
from pari_core.accounting_source import read_page,validate_read_profile


class SourceReadTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.app=LocalApplication(Path(self.temp.name)/'Database')
        self.app.fiscal_company=lambda i,c:{'tax_id':'04252011000110','name':'Synthetic'}
        self.app.engine.company=self.app.fiscal_company
        self.app.instance=lambda i:{'id':i,'configuration':{'host':'192.0.2.10','database':'ledger','username':'DEMO_READER','port':5432,'sslmode':'require','sslrootcert':None}}
        self.raw={'version':1,'movement_family':'ledger.mov','columns':{'id':'movement_id','group_a':'batch','group_b':'sequence','date':'posted_on','account':'account_id','signed_amount':'amount'},
            'account_catalog':{'accounts':'ledger.accounts','company_charts':'ledger.company_charts','id':'id','code':'code','name':'name','account_chart':'chart_id','company_chart':'chart_id','company':'company_id','posting_type':'kind','posting_value':'A'},
            'evidence_sha256':['a'*64],'period_policy':'posting-book-month','bank_accounts':{},'sign_policy':'negative-debit'}
        self.profile={'families':{'ledger.mov':'accounting_entries'},'database':'ledger','suffix_width':5,'accounting_read':self.raw}
        self.app.source_context.profile=lambda _:self.profile
        self.app.source_context.inventory=lambda *_:{'relations':[{'schema':'ledger','name':'mov00042','columns':[{'name':v} for v in self.raw['columns'].values()]}]}
        self.scope={'source_instance_id':'s','company_code':'42','years':[2025],'checkpoint':{},'password':'synthetic-read-only'}
    def tearDown(self):self.app.close();self.temp.cleanup()
    def connection(self,*,bad=False):
        parent=self
        class Result:
            def __init__(self,rows):self.rows=rows
            def fetchall(self):return self.rows
        class Connection:
            def execute(self,sql,args):
                parent.assertNotIn('synthetic-read-only',sql)
                if 'JOIN' in sql:
                    parent.assertEqual(args,(42,'A'));return Result([('a1','1.1','Conta A'),('a2','2.1','Conta B')])
                if 'GROUP BY' in sql:return Result([(date(2025,1,2),'batch-1','seq-1')])
                return Result([('m1',date(2025,1,2),'batch-1','seq-1','a1',Decimal('-42.00')),('m2',date(2025,1,2),'batch-1','seq-1','a2',Decimal('40.00') if bad else Decimal('42.00'))])
        @contextmanager
        def connect(*_):yield Connection()
        return connect
    def test_whole_group_page_keeps_scope_sign_proof_and_idempotent_content(self):
        with patch('pari_core.accounting_source.connect_read_only',self.connection()):
            result=read_page(self.app,self.scope);read_page(self.app,self.scope)
        self.assertEqual(result['checkpoint']['entries'],1)
        self.assertEqual(result['checkpoint']['month_index'],1)
        self.assertEqual(self.app.db.execute('SELECT COUNT(*) FROM engine_inputs').fetchone()[0],1)
        row=self.app.db.execute('SELECT id FROM engine_inputs').fetchone()
        content=json.loads((Path(self.temp.name)/'EngineIncoming'/(row['id']+'.bin')).read_text(encoding='utf-8'))
        entry=content['records'][1]
        self.assertEqual(entry['components'][0]['side'],'debit');self.assertEqual(entry['components'][0]['amount_minor'],4200)
        self.assertIsNone(entry['bank_account']);self.assertIsNone(entry['reference'])
        self.assertTrue((Path(self.temp.name)/'AccountingSourceEvidence'/(entry['source_evidence_sha256']+'.json')).exists())
    def test_incomplete_group_is_quarantined_without_inventing_counterpart(self):
        with patch('pari_core.accounting_source.connect_read_only',self.connection(bad=True)):result=read_page(self.app,self.scope)
        self.assertEqual(result['checkpoint']['entries'],0);self.assertEqual(result['checkpoint']['quality_gaps'],1)
        self.assertEqual(result['state'],'queued') # Outras competências continuam.
        row=self.app.db.execute('SELECT id FROM engine_inputs').fetchone()
        content=json.loads((Path(self.temp.name)/'EngineIncoming'/(row['id']+'.bin')).read_text(encoding='utf-8'))
        self.assertEqual([r['kind'] for r in content['records']],['chart'])
    def test_unknown_sign_and_sql_identifier_injection_fail_before_read(self):
        self.raw['sign_policy']='guess'
        with self.assertRaises(ValueError):validate_read_profile(self.raw,self.profile)
        self.raw['sign_policy']='negative-debit'
        names=list(self.raw['columns'].values())
        self.app.source_context.inventory=lambda *_:{'relations':[{'schema':'ledger','name':'mov00042','columns':[{'name':v} for v in names]}]}
        self.raw['columns']['id']='id; DROP TABLE bank'
        with patch('pari_core.accounting_source.connect_read_only') as connect:
            with self.assertRaises(Exception):read_page(self.app,self.scope)
            connect.assert_not_called()


if __name__=='__main__':unittest.main()
