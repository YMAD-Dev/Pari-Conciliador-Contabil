"""Somente arquivos sintéticos em pasta temporária de homologação."""
from pathlib import Path
import sys

folder=Path(sys.argv[1]).resolve()
if 'pari-repository-e2e-' not in str(folder):raise SystemExit('Use a pasta isolada de teste.')
sys.path.insert(0,str(Path(__file__).parent))
from test_accounting_engine import document,chart,invoice,bank,entry
content=document([chart(),invoice(),bank(),entry('entry-a',6000),entry('entry-b',4000)])
for name in ['evidence.json','same-evidence.json']:(folder/name).write_bytes(content)
