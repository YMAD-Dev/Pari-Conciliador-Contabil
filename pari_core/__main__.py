"""Demonstração técnica sintética; configuração operacional será gráfica."""
import argparse
import json
from pathlib import Path
import tempfile

from pari_models.accounting import ValidationResult
from . import __version__
from .packages import REQUIRED_GATES, create_package, verify_package


def main() -> None:
    parser = argparse.ArgumentParser(description="Pari — fundação universal de conciliação")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("demo", help="Validar um pacote temporário com dados sintéticos")
    inspect = commands.add_parser("verificar", help="Verificar integridade de um pacote portátil")
    inspect.add_argument("path", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "demo":
            gates = tuple(ValidationResult(rule_id=name, status="PASS", evidence_ids=("evidence-demo",),
                                           message="Cenário exclusivamente sintético.") for name in sorted(REQUIRED_GATES))
            with tempfile.TemporaryDirectory(prefix="pari-demo-") as directory:
                root = create_package(Path(directory), package_id="demo", reconciliation_id="reconciliation-demo",
                                      company_id="company-demo", fiscal_period="2026-01", revision=1,
                                      artifacts={"Dados/records.json": b'{"synthetic": true, "amount_minor": 12345}'},
                                      validations=gates)
                result = verify_package(root)
                print(json.dumps({"resultado": "PASS", "modo": "demonstração sintética",
                                  "versao_pacote": result["schema_version"], "arquivos": len(result["files"])}, ensure_ascii=False))
        else:
            result = verify_package(args.path)
            print(json.dumps({"resultado": "PASS", "pacote": result["package_id"],
                              "observacao": "Integridade local; não atesta autoria nem homologação contábil."}, ensure_ascii=False))
    except (ValueError, OSError, TypeError, KeyError, RecursionError):
        parser.exit(1, "Não foi possível validar o pacote. Confira integridade, formato e permissões.\n")


if __name__ == "__main__":
    main()
