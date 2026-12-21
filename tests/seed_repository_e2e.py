"""Seed an isolated synthetic authorization fixture, never the operational database."""
from datetime import datetime,timedelta,timezone
from pathlib import Path
import sys

from pari_core.local_app import LocalApplication
from pari_models.accounting import CustomerEligibility,EligibilityStatus,FiscalIdentity
from pari_models.accounting import ValidationResult
from pari_core.packages import create_package

directory=Path(sys.argv[1]).resolve()
if 'pari-repository-e2e-' not in str(directory) or (directory/'pari.sqlite3').exists():
    raise SystemExit('Use apenas uma pasta temporária nova do teste de repositórios.')
app=LocalApplication(directory)
try:
    app.dispatch('setup.save',{'workspace_name':'Documentos sintéticos','default_year':datetime.now().year,'mode':'empty'})
    app.install_connector({'connector_id':'alterdata.postgres','label':'Autorização sintética sem rede','sample_size':3,'host':'192.0.2.10','database':'ledger',
        'username':'DEMO_READER','port':5432,'sslmode':'require','sslrootcert':None})
    instance=app.instances()[0]['id']
    now=datetime.now(timezone.utc)
    app.source_context.import_profile(instance,{'version':1,'database':'ledger','reviewed_at':now.isoformat(),
        'directory':{'schema':'registry','relation':'companies','code':'code','name':'name','tax_id':'tax_id'},
        'schema_modules':{},'families':{},'shared':{},'suffix_width':5,'eligibility_provider':'synthetic.provider'})
    app.db.execute('INSERT INTO source_company_directory VALUES(?,?,?,?,?,?)',(instance,'42','Empresa sintética','04252011000110','unique_valid_format',now.isoformat()))
    checked=datetime.now(timezone.utc)
    app.source_context.apply_eligibility(instance,'synthetic.provider',(CustomerEligibility(
        fiscal_identity=FiscalIdentity(country='BR',scheme='CNPJ',value='04252011000110',verified=True),
        status=EligibilityStatus.ACTIVE,provider_id='synthetic.provider',checked_at=checked,valid_until=checked+timedelta(minutes=15)),),'a'*64)
    if len(sys.argv)>2:
        package_base=Path(sys.argv[2]).resolve()
        if 'pari-repository-e2e-' not in str(package_base):raise SystemExit('Pacote sintético exige a pasta temporária do teste.')
        gates=tuple(ValidationResult(rule_id=name,status='PASS',evidence_ids=('synthetic-evidence',),message='Synthetic fixture') for name in ['accounting','coverage','evidence','duplicates'])
        create_package(package_base,package_id='approved-test',reconciliation_id='reconciliation-test',company_id='42',fiscal_period='2025-01',revision=1,
            artifacts={'report.csv':b'synthetic,value\nfixture,100\n'},validations=gates)
finally:
    app.close()
