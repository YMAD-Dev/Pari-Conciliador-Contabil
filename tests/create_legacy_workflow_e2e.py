"""Prepara histórico sintético anterior à Fase 0 para teste de interoperabilidade."""
import sys
from pathlib import Path
from pari_core.local_app import LocalApplication
from legacy_workflow_fixture import create_legacy

app=LocalApplication(Path(sys.argv[1]))
try:
    source=next(s for s in app.instances() if s['connector_id']=='alterdata.postgres')
    create_legacy(app.workflow,{'source_instance_id':source['id'],'company_code':'42','years':[2024,2025],'fiscal_authorized':False})
finally:app.close()
