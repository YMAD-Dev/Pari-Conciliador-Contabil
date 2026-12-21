"""Certificado e planilha inteiramente sintéticos; nada é enviado à SEFAZ."""
from datetime import datetime,timedelta,timezone
from io import BytesIO
from pathlib import Path
import sys
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs12
from cryptography.x509.oid import NameOID,ObjectIdentifier
from openpyxl import Workbook
from msoffcrypto.format.ooxml import OOXMLFile


def create(directory):
    directory=Path(directory).resolve()
    if 'pari-repository-e2e-' not in str(directory):raise ValueError('Use uma pasta temporária do teste.')
    now=datetime.now(timezone.utc)
    key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
    name=x509.Name([x509.NameAttribute(NameOID.COMMON_NAME,'Pari synthetic certificate')])
    cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(now-timedelta(days=1)).not_valid_after(now+timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.OtherName(ObjectIdentifier('2.16.76.1.3.3'),b'\x0c\x0e04252011000110')]),critical=False).sign(key,hashes.SHA256()))
    password='synthetic-certificate-password'
    (directory/'synthetic.pfx').write_bytes(pkcs12.serialize_key_and_certificates(b'pari',key,cert,None,serialization.BestAvailableEncryption(password.encode())))
    workbook=Workbook();workbook.active.append(['CNPJ','SENHA']);workbook.active.append(['04252011000110',password]);plain=BytesIO();workbook.save(plain)
    encrypted=BytesIO();OOXMLFile(BytesIO(plain.getvalue())).encrypt('synthetic-known-workbook-password',encrypted)
    (directory/'passwords.xlsx').write_bytes(encrypted.getvalue())


if __name__=='__main__':create(sys.argv[1])
