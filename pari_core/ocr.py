"""OCR local opcional com o componente licenciado do Windows; sem serviços pagos."""
import base64
import json
import os
from pathlib import Path
import subprocess
from pari_sdk.contracts import ConnectorError


def windows_ocr(content,format,page):
    if os.name!='nt':raise ConnectorError(code='OCR_RUNTIME_REQUIRED')
    executable=Path(os.environ.get('SystemRoot','C:/Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    script=Path(__file__).with_name('windows_ocr.ps1')
    try:
        result=subprocess.run([str(executable),'-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',str(script)],
            input=json.dumps({'content':base64.b64encode(content).decode('ascii'),'format':format,'page':page}).encode(),
            capture_output=True,timeout=30,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode or len(result.stdout)>1000000:raise ValueError()
        parsed=json.loads(result.stdout.decode('utf-8-sig'))
        if parsed.get('provider')!='windows-media-ocr':raise ValueError()
        return parsed
    except (ValueError,OSError,subprocess.TimeoutExpired):
        raise ConnectorError(code='OCR_RUNTIME_REQUIRED_OR_DOCUMENT_UNSUPPORTED') from None
