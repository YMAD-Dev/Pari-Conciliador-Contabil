"""Entrega opcional em pasta escolhida pelo usuário, sem substituir pacotes.

O recibo confirma os bytes entregues. Aprovação contábil e autorização da
empresa continuam sendo responsabilidades do core antes de chamar deliver.
"""
import ctypes
from collections.abc import Mapping
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import unicodedata
from uuid import uuid4

from .contracts import ConnectorContext, ConnectorError, DeliveryReceipt, HealthStatus
from .filesystem import DOCUMENT_SUFFIXES, MAX_DOCUMENT_BYTES, FilesystemDocumentRepository, file_version, is_link, relative_parts

MANIFEST = 'pari-delivery.json'
MAX_FILES = 100
MAX_TOTAL_BYTES = MAX_DOCUMENT_BYTES


def _encoded(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def _publish_directory(source: Path, destination: Path):
    """Rename atomically only on platforms with an explicit no-replace guarantee."""
    if os.name == 'nt':
        # Windows os.rename fails when the destination already exists.
        os.rename(source, destination)
        return
    if sys.platform.startswith('linux'):
        library = ctypes.CDLL(None, use_errno=True)
        rename = getattr(library, 'renameat2', None)
        if rename is not None:
            rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
            rename.restype = ctypes.c_int
            if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1) == 0:
                return
            error = ctypes.get_errno()
            raise OSError(error, 'OUTPUT_ATOMIC_PUBLICATION_FAILED')
    raise ConnectorError(code='OUTPUT_ATOMIC_PUBLICATION_UNAVAILABLE')


class FilesystemOutputRepository:
    def __init__(self, root: Path, *, organization_id: str, repository_id: str, instance_id: str,
                 root_identity: tuple[int, int] | None = None):
        self.reader = FilesystemDocumentRepository(root, organization_id=organization_id,
            repository_id=repository_id, instance_id=instance_id, root_identity=root_identity)
        self.root = self.reader.root
        self.repository_id = repository_id

    def test_connection(self, context: ConnectorContext) -> HealthStatus:
        self.reader._authorize(context, 'outputs.deliver')
        # No test writes: directory metadata is not proof of successful delivery.
        return HealthStatus(status='available', code='OUTPUT_ROOT_AVAILABLE_UNTESTED_WRITE')

    def health(self, context: ConnectorContext) -> HealthStatus:
        return self.test_connection(context)

    def _inventory(self, files):
        if not isinstance(files, Mapping) or not 1 <= len(files) <= MAX_FILES:
            raise ConnectorError(code='OUTPUT_FILE_LIMIT_EXCEEDED')
        inventory, seen, total = [], set(), 0
        for name, content in files.items():
            relative_parts(name)
            key = unicodedata.normalize('NFC', name).casefold()
            if (key == MANIFEST or key in seen or Path(name).suffix.lower() not in DOCUMENT_SUFFIXES
                or not isinstance(content, bytes) or len(content) > MAX_DOCUMENT_BYTES):
                raise ConnectorError(code='OUTPUT_INVALID_FILE')
            seen.add(key)
            total += len(content)
            inventory.append({'path': name, 'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest()})
        if total > MAX_TOTAL_BYTES:
            raise ConnectorError(code='OUTPUT_TOTAL_LIMIT_EXCEEDED')
        for key in seen:
            if any('/'.join(key.split('/')[:i]) in seen for i in range(1, len(key.split('/')))):
                raise ConnectorError(code='OUTPUT_PATH_COLLISION')
        return sorted(inventory, key=lambda item: item['path'])

    def _read(self, resource_id: str, maximum: int = MAX_DOCUMENT_BYTES) -> bytes:
        with self.reader._open(resource_id) as (stream, before):
            if before.st_size > maximum:
                raise ConnectorError(code='OUTPUT_VERIFICATION_FAILED')
            content = stream.read(maximum + 1)
            if len(content) != before.st_size or len(content) > maximum or file_version(os.fstat(stream.fileno())) != file_version(before):
                raise ConnectorError(code='OUTPUT_VERIFICATION_FAILED')
            return content

    def _verified(self, receipt: DeliveryReceipt):
        if (not isinstance(receipt, DeliveryReceipt) or receipt.destination_id != self.repository_id
            or not receipt.verified or receipt.version != receipt.sha256
            or len(relative_parts(receipt.resource_id)) != 1):
            raise ConnectorError(code='OUTPUT_INVALID_RECEIPT')
        raw = self._read(receipt.resource_id + '/' + MANIFEST, 128 * 1024)
        if len(raw) > 128 * 1024 or hashlib.sha256(raw).hexdigest() != receipt.sha256:
            raise ConnectorError(code='OUTPUT_VERIFICATION_FAILED')
        manifest = json.loads(raw)
        if (not isinstance(manifest, dict) or set(manifest) != {'version', 'package_id', 'idempotency_hash', 'files'}
            or manifest['version'] != 1 or not isinstance(manifest['files'], list)
            or not 1 <= len(manifest['files']) <= MAX_FILES):
            raise ConnectorError(code='OUTPUT_INVALID_MANIFEST')
        expected = {MANIFEST}
        total = 0
        for item in manifest['files']:
            if not isinstance(item, dict) or set(item) != {'path', 'bytes', 'sha256'}:
                raise ConnectorError(code='OUTPUT_INVALID_MANIFEST')
            relative_parts(item['path'])
            if item['path'] in expected or type(item['bytes']) is not int or not 0 <= item['bytes'] <= MAX_DOCUMENT_BYTES:
                raise ConnectorError(code='OUTPUT_INVALID_MANIFEST')
            total += item['bytes']
            if total > MAX_TOTAL_BYTES:
                raise ConnectorError(code='OUTPUT_TOTAL_LIMIT_EXCEEDED')
            content = self._read(receipt.resource_id + '/' + item['path'])
            if len(content) != item['bytes'] or hashlib.sha256(content).hexdigest() != item['sha256']:
                raise ConnectorError(code='OUTPUT_VERIFICATION_FAILED')
            expected.add(item['path'])
        actual = set()
        folder = self.reader._path(receipt.resource_id)
        walked = 0
        def unreadable(error):
            raise error
        for parent, directories, filenames in os.walk(folder, followlinks=False, onerror=unreadable):
            walked += 1
            if walked > MAX_FILES * 10:
                raise ConnectorError(code='OUTPUT_FILE_LIMIT_EXCEEDED')
            for name in directories + filenames:
                path = Path(parent) / name
                if is_link(path.lstat()):
                    raise ConnectorError(code='OUTPUT_LINK_BLOCKED')
            for name in filenames:
                actual.add((Path(parent) / name).relative_to(folder).as_posix())
                if len(actual) > MAX_FILES + 1:
                    raise ConnectorError(code='OUTPUT_FILE_LIMIT_EXCEEDED')
        if actual != expected:
            raise ConnectorError(code='OUTPUT_VERIFICATION_FAILED')

    def verify_delivery(self, context: ConnectorContext, receipt: DeliveryReceipt) -> bool:
        self.reader._authorize(context, 'outputs.verify')
        try:
            self._verified(receipt)
            self.reader._authorize(context, 'outputs.verify')
            return True
        except (ConnectorError, OSError, ValueError, TypeError, KeyError):
            return False

    def deliver(self, context: ConnectorContext, *, package_id: str, idempotency_key: str,
                files, expected_version: str | None) -> DeliveryReceipt:
        self.reader._authorize(context, 'outputs.deliver')
        self.reader._authorize(context, 'outputs.verify')
        if len(relative_parts(package_id)) != 1 or len(package_id) > 80:
            raise ConnectorError(code='OUTPUT_INVALID_PACKAGE_ID')
        if not isinstance(idempotency_key, str) or not 1 <= len(idempotency_key) <= 200:
            raise ConnectorError(code='OUTPUT_IDEMPOTENCY_REQUIRED')
        inventory = self._inventory(files)
        key = hashlib.sha256(idempotency_key.encode()).hexdigest()
        manifest = _encoded({'version': 1, 'package_id': package_id, 'idempotency_hash': key, 'files': inventory})
        digest = hashlib.sha256(manifest).hexdigest()
        if expected_version is not None and expected_version != digest:
            raise ConnectorError(code='OUTPUT_VERSION_CONFLICT')
        resource = package_id + '-' + key[:24]
        receipt = DeliveryReceipt(destination_id=self.repository_id, resource_id=resource, version=digest, sha256=digest, verified=True)
        destination = self.root / resource
        if destination.exists():
            if self.verify_delivery(context, receipt):
                return receipt
            raise ConnectorError(code='OUTPUT_DESTINATION_CONFLICT')
        staging = self.root / ('.pari-output-' + str(uuid4()))
        staging.mkdir(exist_ok=False)
        try:
            for item in inventory:
                target = staging.joinpath(*relative_parts(item['path']))
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open('xb') as stream:
                    stream.write(files[item['path']])
                    stream.flush()
                    os.fsync(stream.fileno())
            with (staging / MANIFEST).open('xb') as stream:
                stream.write(manifest)
                stream.flush()
                os.fsync(stream.fileno())
            self.reader._authorize(context, 'outputs.deliver')
            try:
                _publish_directory(staging, destination)
            except FileExistsError:
                if not self.verify_delivery(context, receipt):
                    raise ConnectorError(code='OUTPUT_DESTINATION_CONFLICT') from None
            if not self.verify_delivery(context, receipt):
                raise ConnectorError(code='OUTPUT_VERIFICATION_FAILED')
            return receipt
        except OSError:
            raise ConnectorError(code='OUTPUT_WRITE_FAILED', retryable=True) from None
        finally:
            # Clean only our unpublished temporary tree while the pinned root still matches.
            try:
                self.reader._authorize(context, 'outputs.deliver')
                if staging.exists() and not is_link(staging.lstat()):
                    shutil.rmtree(staging)
            except (OSError, ConnectorError):
                pass
