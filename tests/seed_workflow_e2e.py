"""Vínculo explícito de uma pasta sintética para o coordenador empacotado."""
from pathlib import Path
import sys
from pari_core.local_app import LocalApplication

folder=Path(sys.argv[1]).resolve()
if 'pari-repository-e2e-' not in str(folder):raise SystemExit('Use a pasta isolada de teste.')
app=LocalApplication(folder/'LocalAppData/Pari/Studio/Database')
try:
    source=app.instances()[0]['id']
    input_folder=folder/'Input';nested=input_folder/'Nested';nested.mkdir(parents=True)
    for name,target in [('evidence.json',input_folder),('same-evidence.json',nested)]:
        (target/name).write_bytes((folder/name).read_bytes())
    repo=app.repositories.create({'label':'Documentos da empresa sintética','root_path':str(input_folder)})
    app.repository_index.map_folder({'id':repo['id'],'folder_id':'','source_instance_id':source,'company_code':'42'})
finally:app.close()
