from __future__ import annotations

import sys
import unittest
from unittest.mock import patch

from pari_core.postgres import PostgresConnectionConfig, connect_read_only


class FakeTransaction:
    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class FakeConnection:
    def __init__(self):
        self.statements = []
        self.closed = False

    def transaction(self):
        return FakeTransaction()

    def execute(self, query):
        self.statements.append(query)
        return self

    def fetchone(self):
        return ("on",)

    def close(self):
        self.closed = True


class PostgresSessionTests(unittest.TestCase):
    def setUp(self):
        self.config = PostgresConnectionConfig(host="127.0.0.1", database="ledger", username="reader")

    def test_connection_requires_verified_tls_and_read_only_transaction(self):
        import types

        connection = FakeConnection()
        captured = {}
        def connect(**kwargs):
            captured.update(kwargs)
            return connection
        driver = types.SimpleNamespace(connect=connect)
        with patch.dict(sys.modules, {"psycopg": driver}):
            with connect_read_only(self.config, "secret") as active:
                self.assertIs(active, connection)
                self.assertEqual(active.statements[0], "SET TRANSACTION READ ONLY")
                self.assertIn("transaction_read_only", active.statements[1])
        self.assertEqual(captured["dbname"], "ledger")
        self.assertEqual(captured["sslmode"], "verify-full")
        self.assertTrue(connection.closed)

    def test_connection_error_is_sanitized(self):
        import types

        def fail(**_kwargs):
            raise RuntimeError("reader@private-host password secret")

        driver = types.SimpleNamespace(connect=fail)
        with patch.dict(sys.modules, {"psycopg": driver}):
            with self.assertRaisesRegex(RuntimeError, "read-only connection failed") as raised:
                with connect_read_only(self.config, "secret"):
                    pass
        self.assertNotIn("private-host", str(raised.exception))
        self.assertNotIn("secret", str(raised.exception))

    def test_encrypted_tls_without_certificate_validation_is_supported_explicitly(self):
        config = PostgresConnectionConfig(host="db.internal", database=None, username="reader", sslmode="require")
        self.assertIsNone(config.database)

    def test_unencrypted_tls_modes_are_rejected(self):
        with self.assertRaises(ValueError):
            PostgresConnectionConfig(host="db.internal", database="ledger", username="reader", sslmode="disable")

    def test_tls_unavailable_is_classified_without_leaking_server_details(self):
        import types
        from pari_core.postgres import PostgresConnectionError
        def fail(**kwargs):
            raise RuntimeError("private-server: server does not support SSL, but SSL was required; secret")
        with patch.dict(sys.modules, {"psycopg": types.SimpleNamespace(connect=fail)}):
            with self.assertRaises(PostgresConnectionError) as result:
                with connect_read_only(self.config, "secret"):
                    pass
        self.assertEqual(result.exception.code, "TLS_UNAVAILABLE")
        self.assertNotIn("private-server", str(result.exception))
        self.assertNotIn("secret", str(result.exception))

    def test_dsn_like_host_is_rejected(self):
        with self.assertRaises(ValueError):
            PostgresConnectionConfig(host="postgres://user:password@db", database="ledger", username="reader")


if __name__ == "__main__":
    unittest.main()
