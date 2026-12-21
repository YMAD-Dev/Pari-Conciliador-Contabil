"""Instala runtime fiscal isolado, sem modificar PATH ou serviços do Windows."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import urllib.request
import zipfile


def install():
    if os.name != 'nt':
        raise SystemExit('O pacote portátil atual exige Windows x64. Consulte docs/FISCAL.md para outros ambientes.')
    root = Path(__file__).resolve().parents[1]
    worker = root/'workers/fiscal'
    lock = json.loads((worker/'runtime-lock.json').read_text('utf-8'))
    target = root/'private-runtime'
    target.mkdir(exist_ok=True)

    def download(url, digest, path):
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
            return
        with urllib.request.urlopen(url, timeout=90) as response:
            content = response.read(64 * 1024 * 1024 + 1)
        if len(content) > 64 * 1024 * 1024 or hashlib.sha256(content).hexdigest() != digest:
            raise SystemExit('Integridade do runtime não confirmada. Nenhum binário foi executado.')
        path.write_bytes(content)

    archive = target/'php.zip'
    download(lock['php_url'],lock['php_sha256'],archive)
    php = target/'php'
    php.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as package:
        if any('..' in Path(i.filename).parts or Path(i.filename).is_absolute() for i in package.infolist()):
            raise SystemExit('Pacote de runtime inválido.')
        package.extractall(php)
    (php/'php.ini').write_text('extension_dir="ext"\n'+''.join('extension='+x+'\n' for x in ['openssl','curl','soap','mbstring','zip'])+'display_errors=Off\nlog_errors=Off\nmemory_limit=256M\n','utf-8')
    composer = target/'composer.phar'
    download(lock['composer_url'],lock['composer_sha256'],composer)
    download(lock['ca_url'],lock['ca_sha256'],worker/'cacert.pem')
    subprocess.run([str(php/'php.exe'),str(composer),'install','--working-dir='+str(worker),
        '--no-dev','--no-interaction','--no-plugins','--no-scripts','--prefer-dist'],cwd=php,check=True)
    print('Runtime fiscal instalado e dependências fixadas pelo composer.lock.')


if __name__ == '__main__':
    install()
