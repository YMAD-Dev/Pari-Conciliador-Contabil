"""Parsers delimitados. Extração de texto não equivale a validação contábil."""
import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import hashlib
from io import StringIO, BytesIO
import json
import re
from zipfile import ZipFile
from dataclasses import asdict
from pari_models.accounting import Provenance
from pari_models.reconciliation import ExtractedFact
from pari_sdk.contracts import ConnectorError
from pari_sdk.fiscal import document_metadata, NS

MAX_DOCUMENT=16*1024*1024
MAX_RECORDS=10000
VERSION='extraction-1.0'


def fail(code='EXTRACTION_FORMAT_INVALID'):
    raise ConnectorError(code=code)


def cents(text):
    if not isinstance(text,str) or not re.fullmatch(r'-?\d{1,13}(?:\.\d{1,2})?',text): fail()
    result=int(Decimal(text)*100)
    if abs(result)>9007199254740991: fail()
    return result


def stable(*parts):
    return hashlib.sha256(json.dumps(parts,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()


def fact(record, *, tax_id, document_id, sha256, source_id, locator):
    if not isinstance(record,dict) or not {'kind','external_id'}<=record.keys(): fail()
    kind=record['kind']
    if kind not in {'bank','entry','invoice','payroll','balance','chart','coverage','event','summary'}: fail()
    if record.get('currency','BRL')!='BRL':fail('EXTRACTION_CURRENCY_UNSUPPORTED')
    if any(isinstance(c,dict) and c.get('currency','BRL')!='BRL' for c in record.get('components',[])):fail('EXTRACTION_CURRENCY_UNSUPPORTED')
    external=record['external_id']
    if not isinstance(external,str) or not 1<=len(external)<=256: fail()
    occurred=date.fromisoformat(record['date']) if record.get('date') else None
    period=record.get('period') or (occurred.strftime('%Y-%m') if occurred else None)
    if period and (not isinstance(period,str) or not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',period)): fail()
    amount=record.get('amount_minor')
    account=record.get('bank_account')
    if account is not None and (not isinstance(account,str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',account)): fail()
    ref=record.get('reference')
    if ref is not None and (not isinstance(ref,str) or not 1<=len(ref)<=256): fail()
    if kind=='bank' and (occurred is None or account is None or amount is None): fail()
    if kind in {'entry','payroll','balance','coverage'} and period is None: fail()
    if kind in {'entry','payroll'} and not isinstance(record.get('components'),list): fail()
    if kind=='invoice' and tax_id not in {record.get('issuer'),record.get('recipient')}:fail('EXTRACTION_COMPANY_MISMATCH')
    if kind in {'entry','payroll'}:
        if len(record['components'])>1000:fail('EXTRACTION_RECORD_LIMIT')
        for component in record['components']:
            if not isinstance(component,dict) or not isinstance(component.get('account_id'),str) or len(component['account_id'])>128:fail()
        refs=record.get('document_refs',[])
        if not isinstance(refs,list) or len(refs)>1000 or any(not isinstance(ref,str) or len(ref)>256 for ref in refs):fail()
    if kind=='chart':
        accounts=record.get('accounts')
        if not isinstance(accounts,list) or len(accounts)>10000:fail()
        if any(not isinstance(row,dict) or not isinstance(row.get('id'),str) or not 1<=len(row['id'])<=128 or type(row.get('active')) is not bool for row in accounts):fail()
    if kind=='coverage' and (type(record.get('complete')) is not bool or record.get('source_role') not in {'bank','ledger','documents'}):fail()
    if kind=='balance':
        for key in ['opening_minor','closing_minor']:
            v=record.get(key)
            if v is not None and (type(v) is not int or abs(v)>9007199254740991):fail('EXTRACTION_AMOUNT_INVALID')
    provenance=Provenance(connector_id='document.extraction',instance_id=source_id,
        external_id=external,source_document_id=document_id,locator=locator,sha256=sha256,observed_at=datetime.now(timezone.utc),source_version=VERSION)
    return asdict(ExtractedFact(id=stable(tax_id,kind,external,account),company_tax_id=tax_id,kind=kind,external_id=external,
        occurred_on=occurred,accrual_period=period,bank_account=account,amount_minor=amount,reference=ref,
        payload_json=json.dumps(record,ensure_ascii=False,sort_keys=True,separators=(',',':')),parser_version=VERSION,
        identity_state='explicit-company-match',provenance=(provenance,)))


def extract(content:bytes, *, name:str, tax_id:str, document_id:str, source_id:str, ocr=None):
    if not isinstance(content,bytes) or not 0<len(content)<=MAX_DOCUMENT: fail('EXTRACTION_SIZE_LIMIT')
    digest=hashlib.sha256(content).hexdigest()
    def make(records):
        if not isinstance(records,list) or len(records)>MAX_RECORDS: fail('EXTRACTION_RECORD_LIMIT')
        return [fact(r,tax_id=tax_id,document_id=document_id,sha256=digest,source_id=source_id,locator=where) for r,where in records]
    suffix=name.lower().rsplit('.',1)[-1]
    known={'json','csv','ofx','xml','xlsx','pdf','png','jpg','jpeg','tif','tiff'}
    if suffix not in known:
        stripped=content.lstrip()
        if stripped.startswith(b'{'):suffix='json'
        elif stripped.startswith(b'%PDF-'):suffix='pdf'
        elif stripped.startswith(b'PK\x03\x04'):suffix='xlsx'
        elif stripped.startswith(b'OFXHEADER') or b'<OFX>' in stripped[:1024]:suffix='ofx'
        elif stripped.startswith(b'<'):suffix='xml'
        elif stripped.startswith(b'company_tax_id;'):suffix='csv'
    if suffix=='json':
        def pairs(items):
            result={}
            for key,value in items:
                if key in result:fail()
                result[key]=value
            return result
        raw=json.loads(content,object_pairs_hook=pairs,parse_constant=lambda _:fail())
        if not isinstance(raw,dict) or set(raw)!={'schema','company_tax_id','records'} or raw['schema']!='pari-evidence-1': fail()
        if raw['company_tax_id']!=tax_id: fail('EXTRACTION_COMPANY_MISMATCH')
        if not isinstance(raw['records'],list) or len(raw['records'])>MAX_RECORDS:fail('EXTRACTION_RECORD_LIMIT')
        return {'facts':make([(r,f'/records/{i}') for i,r in enumerate(raw['records'])]),'status':'parsed','parser':VERSION}
    if suffix=='ofx':
        text=content.decode('utf-8-sig')
        def one(tag,part):
            found=re.findall(r'<'+tag+r'>\s*([^<\r\n]+)',part,re.I)
            if len(found)!=1:fail('OFX_FIELD_REQUIRED')
            return found[0].strip()
        if one('TAXID',text)!=tax_id:fail('EXTRACTION_COMPANY_MISMATCH')
        account='-'.join([one('BANKID',text),one('BRANCHID',text),one('ACCTID',text)])
        records=[]
        for index,block in enumerate(re.findall(r'<STMTTRN>(.*?)</STMTTRN>',text,re.I|re.S),1):
            day=one('DTPOSTED',block)[:8]
            if not re.fullmatch(r'\d{8}',day):fail()
            reference=re.findall(r'<CHECKNUM>\s*([^<\r\n]+)',block,re.I)
            records.append(({'kind':'bank','external_id':one('FITID',block),'date':f'{day[:4]}-{day[4:6]}-{day[6:]}',
                'bank_account':account,'amount_minor':cents(one('TRNAMT',block)),'reference':reference[0].strip() if len(reference)==1 else None},f'STMTTRN:{index}'))
            if len(records)>MAX_RECORDS:fail('EXTRACTION_RECORD_LIMIT')
        if not records:fail('OFX_FIELD_REQUIRED')
        return {'facts':make(records),'status':'parsed','parser':'bank-ofx-1.0'}
    if suffix=='csv':
        reader=csv.DictReader(StringIO(content.decode('utf-8-sig')),delimiter=';')
        if reader.fieldnames!=['company_tax_id','bank_account','external_id','date','amount','reference','description']: fail()
        records=[]
        for row in reader:
            if len(records)>=MAX_RECORDS: fail('EXTRACTION_RECORD_LIMIT')
            if row['company_tax_id']!=tax_id: fail('EXTRACTION_COMPANY_MISMATCH')
            records.append(({'kind':'bank','external_id':row['external_id'],'date':row['date'],'bank_account':row['bank_account'],
                'amount_minor':cents(row['amount']),'reference':row['reference'] or None,'description':row['description']},f'line:{reader.line_num}'))
        return {'facts':make(records),'status':'parsed','parser':'bank-csv-1.0'}
    if suffix=='xml':
        from defusedxml.ElementTree import fromstring
        root=fromstring(content)
        schemas={'nfeProc':'procNFe_v4.00.xsd','resNFe':'resNFe_v1.01.xsd','procEventoNFe':'procEventoNFe_v1.00.xsd','resEvento':'resEvento_v1.01.xsd'}
        local=root.tag.rsplit('}',1)[-1]
        meta=document_metadata(content,schemas.get(local,''),tax_id)
        if local=='nfeProc' and meta['accounting_scope']!='selected-company':
            return {'facts':[],'status':'third-party','parser':'nfe-1.0'}
        if local!='nfeProc':
            return {'facts':[],'status':'insufficient-document','parser':'nfe-1.0'}
        info=root.find('n:NFe/n:infNFe',NS)
        def value(path):return info.findtext(path,namespaces=NS)
        items=[]
        for item in info.findall('n:det',NS):
            total=item.findtext('n:prod/n:vProd',namespaces=NS)
            items.append({'item':item.attrib.get('nItem'),'description':item.findtext('n:prod/n:xProd',namespaces=NS),'amount_minor':cents(total) if total is not None else None})
        withheld={}
        for tag in ['vRetPIS','vRetCOFINS','vRetCSLL','vIRRF','vRetPrev']:
            total=value('n:total/n:retTrib/n:'+tag)
            if total is not None: withheld[tag]=cents(total)
        record={'kind':'invoice','external_id':meta['fiscal_key'],'date':meta['issued_on'],'amount_minor':meta['total_minor'],
            'issuer':meta['business_parties'].get('issuer'),'recipient':meta['business_parties'].get('recipient'),
            'items':items,'withholdings':withheld,'signature_state':'unverified'}
        return {'facts':make([(record,'/nfeProc/NFe/infNFe')]),'status':'parsed','parser':'nfe-1.0'}
    if suffix=='xlsx':
        from openpyxl import load_workbook
        with ZipFile(BytesIO(content)) as archive:
            if len(archive.infolist())>500 or sum(i.file_size for i in archive.infolist())>64*1024*1024:fail('EXTRACTION_SIZE_LIMIT')
        book=load_workbook(BytesIO(content),read_only=True,data_only=False,keep_links=False)
        try:
            if book.sheetnames!=['Movimentos']: fail()
            rows=book['Movimentos'].iter_rows()
            header=next(rows)
            expected=['company_tax_id','bank_account','external_id','date','amount','reference','description']
            if [c.value for c in header]!=expected: fail()
            records=[]
            for index,cells in enumerate(rows,2):
                if len(records)>=MAX_RECORDS or len(cells)!=len(expected): fail('EXTRACTION_RECORD_LIMIT')
                if any(c.data_type=='f' for c in cells):fail('EXTRACTION_FORMULA_REJECTED')
                row={k:c.value for k,c in zip(expected,cells)}
                if all(v is None for v in row.values()):continue
                if row['company_tax_id']!=tax_id: fail('EXTRACTION_COMPANY_MISMATCH')
                # Texto evita arredondamento de números Excel e perda de zeros em contas/IDs.
                if any(not isinstance(row[k],str) for k in expected[:5]):fail()
                records.append(({'kind':'bank','external_id':row['external_id'],'date':row['date'],'bank_account':row['bank_account'],
                    'amount_minor':cents(row['amount']),'reference':row['reference'] or None,'description':row['description']},f'Movimentos!A{index}:G{index}'))
            return {'facts':make(records),'status':'parsed','parser':'bank-xlsx-1.0'}
        finally:book.close()
    if suffix in {'pdf','png','jpg','jpeg','tif','tiff'}:
        pages=[]
        if suffix=='pdf':
            try:
                from pypdf import PdfReader
            except ImportError:fail('PDF_RUNTIME_REQUIRED')
            reader=PdfReader(BytesIO(content),strict=True)
            if reader.is_encrypted: fail('DOCUMENT_PASSWORD_REQUIRED')
            if len(reader.pages)>100:fail('EXTRACTION_PAGE_LIMIT')
            for index,page in enumerate(reader.pages,1):
                text=page.extract_text() or ''
                if len(text)>200000:fail('EXTRACTION_TEXT_LIMIT')
                pages.append({'page':index,'text':text,'method':'text' if text.strip() else 'ocr-required'})
        else:pages=[{'page':1,'text':'','method':'ocr-required'}]
        if ocr is not None and sum(p['method']=='ocr-required' for p in pages)>10:fail('OCR_PAGE_LIMIT')
        for page in pages:
            if page['method']=='ocr-required' and ocr is not None:
                result=ocr(content,suffix,page['page'])
                confidence=result.get('confidence') if isinstance(result,dict) else None
                if not isinstance(result,dict) or not isinstance(result.get('text'),str) or len(result['text'])>200000 or (confidence is not None and (type(confidence) not in {int,float} or not 0<=confidence<=1)):fail('OCR_RESPONSE_INVALID')
                page.update(text=result['text'],method='ocr',confidence=result['confidence'])
        return {'facts':[],'status':'review-required' if all(p['method']!='ocr-required' for p in pages) else 'ocr-required',
            'parser':'document-text-1.0','pages':pages}
    return {'facts':[],'status':'unsupported','parser':VERSION}
