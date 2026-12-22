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
    # The matching company is after the first page. Other companies have large
    # historical trees that must not delay the unique nearest-level match.
    for index in range(120):(single/f'Cliente demonstrativo {index:03d}'/'Documentos'/'2019').mkdir(parents=True)
    for year in [2019,2020,2025]:
        period=single/'Empresa sintética'/str(year);period.mkdir()
        (period/'evidence.json').write_bytes((folder/'evidence.json').read_bytes() if year==2025 else b'{"archive":"not requested"}')
    for label,path in [('Arquivo de empresas',ambiguous),('Pasta identificável',single),('Fonte vazia',empty)]:
        app.repositories.create({'label':label,'root_path':str(path)})
finally:app.close()
