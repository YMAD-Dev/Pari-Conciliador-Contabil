"""RPC local por stdio: sem porta TCP, shell ou carregamento de plugin externo."""
import argparse
import json
from pathlib import Path
import sys

from .local_app import AppError, LocalApplication

MAX_MESSAGE = 256 * 1024


def main():
    parser = argparse.ArgumentParser(description="Processo local do Pari Studio")
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args()
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    application = LocalApplication(args.data_dir)
    try:
        while True:
            line = sys.stdin.buffer.readline(MAX_MESSAGE + 1)
            if not line:
                break
            identifier = None
            try:
                if len(line) > MAX_MESSAGE or not line.endswith(b"\n"):
                    # Encerra o protocolo desalin­hado; não interpreta fragmentos como novas chamadas.
                    break
                request = json.loads(line)
                if not isinstance(request, dict) or set(request) != {"id", "operation", "payload"}:
                    raise AppError("Solicitação local inválida.")
                identifier = request["id"]
                if type(identifier) is not int or identifier < 1 or not isinstance(request["operation"], str):
                    raise AppError("Identificador de solicitação inválido.")
                result = application.dispatch(request["operation"], request["payload"])
                response = {"id": identifier, "ok": True, "data": result}
            except AppError as exc:
                response = {"id": identifier, "ok": False, "error": str(exc)}
            except Exception:
                response = {"id": identifier, "ok": False, "error": "Não foi possível concluir a operação local. Confira os dados e tente novamente."}
            print(json.dumps(response, ensure_ascii=False))
    finally:
        application.close()


if __name__ == "__main__":
    main()
