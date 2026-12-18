"""Optional, strictly read-only PostgreSQL session for source discovery."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import re
from typing import Iterator


@dataclass(frozen=True, slots=True)
class PostgresConnectionConfig:
    host: str
    database: str | None
    username: str
    port: int = 5432
    sslmode: str = "verify-full"
    sslrootcert: str | None = None

    def __post_init__(self) -> None:
        for name, value, limit in (("host", self.host, 253), ("username", self.username, 63)):
            if not isinstance(value, str) or not value or len(value) > limit or any(ord(char) < 32 for char in value):
                raise ValueError(f"Invalid PostgreSQL {name}")
        if self.database is not None and (not isinstance(self.database, str) or not self.database or len(self.database) > 63 or any(ord(char) < 32 for char in self.database)):
            raise ValueError("Invalid PostgreSQL database")
        if self.host.startswith(("-", "/")) or "://" in self.host:
            raise ValueError("PostgreSQL host must be a hostname or IP address")
        if type(self.port) is not int or not 1 <= self.port <= 65535:
            raise ValueError("Invalid PostgreSQL port")
        if self.sslmode not in {"prefer", "require", "verify-full", "verify-ca"}:
            raise ValueError("Unsupported PostgreSQL TLS mode")
        if self.sslrootcert is not None:
            if not isinstance(self.sslrootcert, str) or not self.sslrootcert or len(self.sslrootcert) > 1024:
                raise ValueError("Invalid PostgreSQL CA certificate path")
            if re.search(r"[\x00-\x1f]", self.sslrootcert):
                raise ValueError("Invalid PostgreSQL CA certificate path")


class PostgresConnectionError(RuntimeError):
    """A classified error with fixed messages, never raw driver details."""

    def __init__(self, code: str):
        self.code = code
        messages = {
            "TLS_UNAVAILABLE": "O servidor nao oferece TLS, mas a conexao exige criptografia. Em Detalhes tecnicos, escolha TLS quando disponivel somente se confiar na rede. Essa opcao pode transmitir os dados sem criptografia.",
            "AUTH_FAILED": "O servidor recusou o usuario ou a senha do PostgreSQL. Confira as credenciais de acesso ao banco.",
            "DATABASE_MISSING": "O banco informado nao existe. Revise o nome em Detalhes tecnicos ou deixe o campo vazio para localizar automaticamente.",
            "CONNECTION_FAILED": "PostgreSQL read-only connection failed. Confira o servidor, a porta e as permissoes de rede.",
        }
        super().__init__(messages.get(code, messages["CONNECTION_FAILED"]))


@contextmanager
def connect_read_only(config: PostgresConnectionConfig, password: str) -> Iterator[object]:
    """Open a TLS-configured session whose transaction cannot write.

    The password is accepted only for the duration of this call and is never
    returned, serialized, logged, or stored by this module. The optional
    psycopg driver is imported lazily so the universal core stays dependency-free.
    """
    if not isinstance(password, str) or not password or len(password) > 16000:
        raise ValueError("A database credential is required")
    try:
        import psycopg
    except ImportError:
        raise RuntimeError("Install the optional pari-core[alterdata] dependency to connect to PostgreSQL.") from None

    parameters = {
        "host": config.host,
        "port": config.port,
        "dbname": config.database or "postgres",
        "user": config.username,
        "password": password,
        "sslmode": config.sslmode,
        "connect_timeout": 10,
        "autocommit": False,
        "options": "-c default_transaction_read_only=on -c statement_timeout=30000 -c lock_timeout=3000",
    }
    if config.sslrootcert:
        parameters["sslrootcert"] = config.sslrootcert

    try:
        connection = psycopg.connect(**parameters)
    except Exception as error:
        # Inspect internally, but never forward server text or identifiers.
        raw = str(error).lower()
        sqlstate = getattr(error, "sqlstate", None)
        code = "CONNECTION_FAILED"
        if "does not support ssl" in raw or "does not support tls" in raw:
            code = "TLS_UNAVAILABLE"
        elif sqlstate == "28P01" or "password authentication failed" in raw:
            code = "AUTH_FAILED"
        elif sqlstate == "3D000":
            code = "DATABASE_MISSING"
        raise PostgresConnectionError(code) from None

    try:
        with connection.transaction():
            connection.execute("SET TRANSACTION READ ONLY")
            row = connection.execute("SELECT current_setting('transaction_read_only') AS read_only").fetchone()
            if not row or str(row[0]).lower() != "on":
                raise RuntimeError("PostgreSQL did not confirm a read-only transaction")
            try:
                yield connection
            except psycopg.Error:
                # Driver exceptions can include host, username, database,
                # certificate path, or query details.
                raise RuntimeError("PostgreSQL discovery failed.") from None
    except psycopg.Error:
        raise RuntimeError("PostgreSQL read-only session failed.") from None
    finally:
        try:
            connection.close()
        except Exception:
            pass
