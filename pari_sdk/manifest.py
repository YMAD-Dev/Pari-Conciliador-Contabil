"""Validação estrita de metadados; registrar não equivale a executar um plugin."""
from dataclasses import dataclass
import re
from typing import Mapping

from pari_models.accounting import require_id
from .contracts import ConnectorCategory, ConnectorContext, ConnectorError

SEMVER = re.compile(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)")
SHA256 = re.compile(r"[a-f0-9]{64}")
FIELDS = {"schema_version", "id", "name", "version", "author", "license", "sdk_major",
          "category", "entry_point", "capabilities", "configuration_schema", "authentication",
          "required_permissions", "dependencies", "integrity", "distribution"}


@dataclass(frozen=True, kw_only=True)
class ConnectorManifest:
    id: str
    name: str
    version: str
    category: ConnectorCategory
    capabilities: frozenset[str]
    required_permissions: frozenset[str]
    distribution: str

    @classmethod
    def parse(cls, value: Mapping[str, object]) -> "ConnectorManifest":
        if set(value) != FIELDS:
            raise ConnectorError(code="INVALID_MANIFEST_FIELDS")
        if value["schema_version"] != "1.0.0" or type(value["sdk_major"]) is not int or value["sdk_major"] != 1:
            raise ConnectorError(code="INCOMPATIBLE_SDK")
        for key in ("id", "name", "version", "author", "license", "entry_point"):
            if not isinstance(value[key], str) or not value[key] or len(value[key]) > 256:
                raise ConnectorError(code="INVALID_MANIFEST_VALUE")
        require_id(str(value["id"]))
        if not SEMVER.fullmatch(str(value["version"])):
            raise ConnectorError(code="INVALID_VERSION")
        if not isinstance(value["distribution"], str) or value["distribution"] not in {"public", "private"}:
            raise ConnectorError(code="INVALID_DISTRIBUTION")
        for key in ("capabilities", "required_permissions", "authentication", "dependencies"):
            items = value[key]
            if not isinstance(items, list) or any(not isinstance(item, str) or not item for item in items):
                raise ConnectorError(code="INVALID_MANIFEST_LIST")
            if len(items) != len(set(items)):
                raise ConnectorError(code="DUPLICATE_MANIFEST_VALUE")
        config = value["configuration_schema"]
        if not isinstance(config, dict) or config.get("type") != "object" or config.get("additionalProperties") is not False:
            raise ConnectorError(code="INVALID_CONFIGURATION_SCHEMA")
        integrity = value["integrity"]
        if not isinstance(integrity, dict) or set(integrity) != {"algorithm", "digest"} or integrity.get("algorithm") != "sha256" or not isinstance(integrity.get("digest"), str) or not SHA256.fullmatch(integrity["digest"]):
            raise ConnectorError(code="INVALID_INTEGRITY")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+:[A-Za-z0-9_.-]+", str(value["entry_point"])):
            raise ConnectorError(code="INVALID_ENTRY_POINT")
        try:
            category = ConnectorCategory(value["category"])
        except (ValueError, TypeError):
            raise ConnectorError(code="INVALID_CATEGORY") from None
        return cls(id=str(value["id"]), name=str(value["name"]), version=str(value["version"]),
                   category=category, capabilities=frozenset(value["capabilities"]),
                   required_permissions=frozenset(value["required_permissions"]),
                   distribution=str(value["distribution"]))


class ConnectorRegistry:
    def __init__(self) -> None:
        self._instances: dict[str, ConnectorManifest] = {}

    def register(self, manifest: ConnectorManifest, context: ConnectorContext) -> None:
        if context.instance_id in self._instances:
            raise ConnectorError(code="INSTANCE_ALREADY_REGISTERED")
        if not manifest.required_permissions <= context.granted_permissions:
            raise ConnectorError(code="MISSING_PERMISSION")
        self._instances[context.instance_id] = manifest

    def require_capability(self, instance_id: str, capability: str) -> None:
        manifest = self._instances.get(instance_id)
        if manifest is None or capability not in manifest.capabilities:
            raise ConnectorError(code="UNSUPPORTED_CAPABILITY")

    def catalog(self) -> tuple[ConnectorManifest, ...]:
        # Instâncias privadas não saem para o catálogo público.
        return tuple(m for m in self._instances.values() if m.distribution == "public")
