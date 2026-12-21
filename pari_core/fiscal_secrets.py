"""Canal privado de uma chamada do broker; nunca exposto ao renderer."""
import base64
import json
import sys
from pari_sdk.certificates import spreadsheet_password
from pari_sdk.contracts import ConnectorError


def main():
    try:
        raw = sys.stdin.buffer.readline(24 * 1024 * 1024 + 1)
        if len(raw) > 24 * 1024 * 1024:
            raise ValueError()
        request = json.loads(raw)
        if set(request) != {'protocol', 'operation', 'content', 'tax_id', 'workbook_password', 'sheet', 'identity_column', 'password_column'} or request['protocol'] != 1 or request['operation'] != 'spreadsheet-password':
            raise ValueError()
        result = spreadsheet_password(base64.b64decode(request['content'], validate=True), tax_id=request['tax_id'],
            workbook_password=request['workbook_password'], sheet=request['sheet'],
            identity_column=request['identity_column'], password_column=request['password_column'])
        print(json.dumps({'protocol': 1, 'ok': True, 'password': result}))
    except Exception as error:
        print(json.dumps({'protocol': 1, 'ok': False, 'error': error.code if isinstance(error, ConnectorError) else 'FISCAL_SECRET_REQUEST_INVALID'}))
