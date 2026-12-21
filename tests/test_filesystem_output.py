from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pari_sdk.contracts import ConnectorContext, ConnectorError
from pari_sdk.filesystem_output import FilesystemOutputRepository, _publish_directory


class FilesystemOutputTests(unittest.TestCase):
    def setUp(self):
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.provider = FilesystemOutputRepository(self.root, organization_id='org', repository_id='destination', instance_id='output')
        self.context = ConnectorContext(organization_id='org', instance_id='output', company_ids=frozenset({'company'}),
            granted_permissions=frozenset({'outputs.deliver', 'outputs.verify'}))
        self.files = {'relatórios/balanço.txt': 'Conteúdo sintético'.encode(), 'resultado.json': b'{"synthetic":true}'}

    def deliver(self, **changes):
        return self.provider.deliver(self.context, **{'package_id': 'pacote-1', 'idempotency_key': 'transfer-1',
            'files': self.files, 'expected_version': None, **changes})

    def test_verified_idempotent_delivery_preserves_bytes(self):
        receipt = self.deliver()
        self.assertTrue(receipt.verified)
        self.assertTrue(self.provider.verify_delivery(self.context, receipt))
        original = (self.root / receipt.resource_id / 'resultado.json').stat().st_mtime_ns
        self.assertEqual(self.deliver(), receipt)
        self.assertEqual((self.root / receipt.resource_id / 'resultado.json').stat().st_mtime_ns, original)
        self.assertEqual(len(list(self.root.iterdir())), 1)

    def test_same_key_with_changed_content_never_overwrites(self):
        receipt = self.deliver()
        with self.assertRaisesRegex(ConnectorError, 'OUTPUT_DESTINATION_CONFLICT'):
            self.deliver(files={'resultado.json': b'{"changed":true}'})
        self.assertEqual((self.root / receipt.resource_id / 'resultado.json').read_bytes(), self.files['resultado.json'])

    def test_tampering_and_wrong_destination_are_not_verified(self):
        receipt = self.deliver()
        self.assertFalse(self.provider.verify_delivery(self.context, replace(receipt, destination_id='other')))
        (self.root / receipt.resource_id / 'resultado.json').write_bytes(b'changed')
        self.assertFalse(self.provider.verify_delivery(self.context, receipt))
        with self.assertRaisesRegex(ConnectorError, 'OUTPUT_DESTINATION_CONFLICT'):
            self.deliver()

    def test_extra_file_prevents_verified_receipt(self):
        receipt = self.deliver()
        (self.root / receipt.resource_id / 'extra.exe').write_bytes(b'synthetic')
        self.assertFalse(self.provider.verify_delivery(self.context, receipt))

    def test_invalid_paths_case_collisions_types_and_versions_write_nothing(self):
        for files in ({'../escape.txt': b'x'}, {'CON.txt': b'x'}, {'secret.pfx': b'x'},
                      {'A.txt': b'x', 'a.txt': b'y'}, {'pari-delivery.json': b'x'}, {'a.txt': 'not bytes'},
                      {'a.txt': b'x', 'a.txt/b.txt': b'y'}):
            with self.subTest(files=tuple(files)):
                with self.assertRaises(ConnectorError):
                    self.deliver(files=files)
                self.assertEqual(list(self.root.iterdir()), [])
        with self.assertRaisesRegex(ConnectorError, 'OUTPUT_VERSION_CONFLICT'):
            self.deliver(expected_version='outdated')
        self.assertEqual(list(self.root.iterdir()), [])

    def test_permissions_and_instance_rechecked(self):
        for context in (replace(self.context, instance_id='another'), replace(self.context, organization_id='another'),
                        replace(self.context, granted_permissions=frozenset({'outputs.deliver'}))):
            with self.assertRaises(ConnectorError):
                self.provider.deliver(context, package_id='p', idempotency_key='key', files=self.files, expected_version=None)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_interrupted_publication_never_exposes_partial_destination(self):
        with patch('pari_sdk.filesystem_output._publish_directory', side_effect=OSError('synthetic failure')):
            with self.assertRaisesRegex(ConnectorError, 'OUTPUT_WRITE_FAILED'):
                self.deliver()
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertTrue(self.deliver().verified)

    def test_racing_publication_does_not_replace_existing_directory(self):
        def race(source, destination):
            destination.mkdir()
            (destination / 'existing.txt').write_bytes(b'preserve')
            _publish_directory(source, destination)
        with patch('pari_sdk.filesystem_output._publish_directory', side_effect=race):
            with self.assertRaises(ConnectorError):
                self.deliver()
        folders = list(self.root.iterdir())
        self.assertEqual(len(folders), 1)
        self.assertEqual((folders[0] / 'existing.txt').read_bytes(), b'preserve')


if __name__ == '__main__':
    unittest.main()
