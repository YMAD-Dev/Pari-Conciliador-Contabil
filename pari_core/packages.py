"""Pacotes portáteis v1: publicação local sem sobrescrita e inspeção sem banco."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import unicodedata
from typing import Mapping

from pari_models.accounting import ValidationResult, require_id
from . import __version__

MAX_FILE_BYTES = 100 * 1024 * 1024
MAX_PACKAGE_BYTES = 500 * 1024 * 1024
MAX_MANIFEST_BYTES = 2 * 1024 * 1024
MAX_FILES = 1000
REQUIRED_GATES = frozenset({"accounting", "coverage", "evidence", "duplicates"})
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
ALLOWED_SUFFIXES = {".json", ".csv", ".xml", ".pdf", ".xlsx", ".parquet", ".txt"}
SECRET_MARKERS = (b"-----BEGIN PRIVATE KEY", b"-----BEGIN RSA PRIVATE KEY", b"-----BEGIN EC PRIVATE KEY",
                  b"-----BEGIN OPENSSH PRIVATE KEY", b"-----BEGIN ENCRYPTED PRIVATE KEY", b'"access_token"',
                  b'"refresh_token"', b'"client_secret"', b'"password"')
MANIFEST_FIELDS = {"schema_version", "application_version", "package_id", "reconciliation_id", "company_id",
                   "fiscal_period", "revision", "created_at", "completed_at", "sources", "files", "validations",
                   "rule_versions", "connector_versions", "export_versions", "delivery_status", "audit_refs"}


class PackageError(ValueError):
    pass


def safe_relative_path(value: str) -> PurePosixPath:
    if not isinstance(value, str) or not value or len(value) > 240 or "\\" in value:
        raise PackageError("Caminho relativo inválido.")
    parts = value.split("/")
    for part in parts:
        if not part or part in {".", ".."} or part.endswith((".", " ")) or any(ord(c) < 32 or c in '<>:"|?*' for c in part):
            raise PackageError("Caminho inseguro.")
        if part.split(".")[0].upper() in RESERVED:
            raise PackageError("Nome reservado pelo sistema operacional.")
    path = PurePosixPath(value)
    if path.is_absolute() or path.suffix.lower() not in ALLOWED_SUFFIXES or path.name.lower() == "manifest.json":
        raise PackageError("Tipo ou nome de artefato não permitido.")
    return path


def _path_key(value: str) -> str:
    return unicodedata.normalize("NFC", value).casefold()


def _validate_period(value: str) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{3}-(0[1-9]|1[0-2])", value):
        raise PackageError("Competência exige AAAA-MM.")


def _verify_gates(validations: list[dict[str, object]]) -> None:
    if not isinstance(validations, list) or not validations:
        raise PackageError("Validações obrigatórias ausentes.")
    ids = []
    for gate in validations:
        if not isinstance(gate, dict) or set(gate) != {"id", "status", "evidence_ids"}:
            raise PackageError("Gate inválido.")
        require_id(gate["id"])
        if gate["status"] != "PASS" or not isinstance(gate["evidence_ids"], list) or not gate["evidence_ids"]:
            raise PackageError("Gate sem aprovação ou evidência.")
        for evidence in gate["evidence_ids"]:
            require_id(evidence)
        ids.append(gate["id"])
    if len(ids) != len(set(ids)) or not REQUIRED_GATES <= set(ids):
        raise PackageError("Gates incompletos ou repetidos.")


def _no_duplicate_json_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise PackageError("Chave JSON duplicada.")
        result[key] = value
    return result


def create_package(destination: Path, *, package_id: str, reconciliation_id: str, company_id: str,
                   fiscal_period: str, revision: int, artifacts: Mapping[str, bytes],
                   validations: tuple[ValidationResult, ...]) -> Path:
    for value in (package_id, reconciliation_id, company_id):
        require_id(value)
    _validate_period(fiscal_period)
    if type(revision) is not int or revision < 1:
        raise PackageError("Revisão inválida.")
    gates = [{"id": g.rule_id, "status": g.status, "evidence_ids": list(g.evidence_ids)} for g in validations]
    _verify_gates(gates)
    if not artifacts or len(artifacts) > MAX_FILES:
        raise PackageError("Inventário de artefatos inválido.")
    seen: set[str] = set()
    inventory = []
    total = 0
    for name, content in artifacts.items():
        safe_relative_path(name)
        key = _path_key(name)
        if key in seen or not isinstance(content, bytes) or len(content) > MAX_FILE_BYTES:
            raise PackageError("Colisão de caminho ou tamanho inválido.")
        seen.add(key)
        total += len(content)
        if any(marker in content.lower() for marker in (m.lower() for m in SECRET_MARKERS)):
            raise PackageError("Artefato contém marcador de credencial; exportação bloqueada.")
        inventory.append({"path": name, "bytes": len(content), "sha256": hashlib.sha256(content).hexdigest()})
    if total > MAX_PACKAGE_BYTES:
        raise PackageError("Pacote excede limite local.")
    timestamp = datetime.now(timezone.utc).isoformat()
    manifest = {"schema_version": "1.0.0", "application_version": __version__, "package_id": package_id,
                "reconciliation_id": reconciliation_id, "company_id": company_id, "fiscal_period": fiscal_period,
                "revision": revision, "created_at": timestamp, "completed_at": timestamp,
                "sources": [], "files": inventory, "validations": gates,
                "rule_versions": {g.rule_id: "1.0.0" for g in validations}, "connector_versions": {},
                "export_versions": {"portable-package": "1.0.0"}, "delivery_status": [], "audit_refs": []}
    # O diretório pai é de confiança e exclusivo do aplicativo; não é pasta de entrada de plugins.
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    root = destination / package_id
    root.mkdir(exist_ok=False)
    for name, content in artifacts.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(content)
    # Manifesto por último: um diretório sem manifesto nunca é entrega concluída.
    with (root / "manifest.json").open("x", encoding="utf-8") as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    verify_package(root)
    return root


def verify_package(root: Path) -> dict[str, object]:
    if root.is_symlink() or (hasattr(root, "is_junction") and root.is_junction()):
        raise PackageError("Pacote não pode ser link simbólico.")
    root = root.resolve(strict=True)
    manifest_path = root / "manifest.json"
    if manifest_path.is_symlink() or manifest_path.stat().st_nlink != 1 or manifest_path.stat().st_size > MAX_MANIFEST_BYTES:
        raise PackageError("Manifesto inválido.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"), object_pairs_hook=_no_duplicate_json_keys)
    if not isinstance(manifest, dict) or set(manifest) != MANIFEST_FIELDS or manifest.get("schema_version") != "1.0.0":
        raise PackageError("Versão ou estrutura de manifesto incompatível.")
    for key in ("package_id", "reconciliation_id", "company_id"):
        require_id(manifest[key])
    _validate_period(manifest["fiscal_period"])
    if type(manifest["revision"]) is not int or manifest["revision"] < 1:
        raise PackageError("Revisão de manifesto inválida.")
    for key in ("created_at", "completed_at"):
        timestamp = datetime.fromisoformat(manifest[key])
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise PackageError("Data de manifesto sem fuso.")
    _verify_gates(manifest["validations"])
    files = manifest.get("files")
    if not isinstance(files, list) or not files or len(files) > MAX_FILES:
        raise PackageError("Inventário inválido.")
    seen: set[str] = set()
    expected = {"manifest.json"}
    total = 0
    for row in files:
        if not isinstance(row, dict) or set(row) != {"path", "bytes", "sha256"}:
            raise PackageError("Artefato inválido.")
        relative = safe_relative_path(row["path"])
        key = _path_key(row["path"])
        if key in seen or type(row["bytes"]) is not int or not 0 <= row["bytes"] <= MAX_FILE_BYTES:
            raise PackageError("Artefato repetido ou tamanho inválido.")
        if not isinstance(row["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"]):
            raise PackageError("Hash de artefato inválido.")
        seen.add(key)
        expected.add(relative.as_posix())
        target = root
        for component in relative.parts:
            target = target / component
            if target.is_symlink() or (hasattr(target, "is_junction") and target.is_junction()):
                raise PackageError("Links não são permitidos em pacotes.")
        if not target.resolve().is_relative_to(root) or not target.is_file() or target.stat().st_nlink != 1 or target.stat().st_size != row["bytes"]:
            raise PackageError("Artefato ausente ou alterado.")
        total += row["bytes"]
        if total > MAX_PACKAGE_BYTES:
            raise PackageError("Pacote excede limite local.")
        if hashlib.sha256(target.read_bytes()).hexdigest() != row["sha256"]:
            raise PackageError("Hash divergente.")
    actual = set()
    for path in root.rglob("*"):
        if path.is_symlink() or (hasattr(path, "is_junction") and path.is_junction()):
            raise PackageError("Links não são permitidos em pacotes.")
        if path.is_file():
            actual.add(path.relative_to(root).as_posix())
        if len(actual) > MAX_FILES + 1:
            raise PackageError("Inventário excede limite.")
    if actual != expected:
        raise PackageError("Arquivos fora do manifesto.")
    return manifest
