"""Pastas exclusivamente sintéticas para homologar descoberta e confirmações."""
from pathlib import Path
import sys
from pari_core.local_app import LocalApplication

folder=Path(sys.argv[1]).resolve()
if 'pari-repository-e2e-' not in str(folder):raise SystemExit('Use o diretório temporário de teste.')
app=LocalApplication(folder/'LocalAppData/Pari/Studio/Database')
try:
    ambiguous=folder/'Sources/Ambiguous';single=folder/'Sources/Single';empty=folder/'Sources/Empty'
    matrix=ambiguous/'Empresa sintética Matriz';branch=ambiguous/'Empresa sintética Filial'
    for path in [matrix,branch,single/'Empresa sintética',empty]:path.mkdir(parents=True)
    (matrix/'evidence.json').write_bytes((folder/'evidence.json').read_bytes())
    for label,path in [('Arquivo de empresas',ambiguous),('Pasta identificável',single),('Fonte vazia',empty)]:
        app.repositories.create({'label':label,'root_path':str(path)})
finally:app.close()
