"""Gera os schemas públicos a partir dos contratos tipados de domínio."""
from dataclasses import fields, is_dataclass
from datetime import date, datetime
from enum import Enum
import json
from pathlib import Path
import sys
from types import UnionType
from typing import get_args, get_origin, get_type_hints

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pari_models import accounting  # noqa: E402
from pari_models import reconciliation  # noqa: E402


def schema_for(annotation):
    origin, args = get_origin(annotation), get_args(annotation)
    if origin is UnionType:
        return {"anyOf": [schema_for(item) for item in args]}
    if origin is tuple:
        if len(args) == 2 and args[1] is Ellipsis:
            return {"type": "array", "items": schema_for(args[0])}
        return {"type": "array", "prefixItems": [schema_for(item) for item in args],
                "minItems": len(args), "maxItems": len(args)}
    if annotation in (str, int, bool, type(None)):
        return {"type": {str: "string", int: "integer", bool: "boolean", type(None): "null"}[annotation]}
    if annotation in (date, datetime):
        return {"type": "string", "format": "date" if annotation is date else "date-time"}
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        return {"type": "string", "enum": [v.value for v in annotation]}
    if is_dataclass(annotation):
        return {"$ref": f"#/$defs/{annotation.__name__}"}
    raise TypeError(f"Contrato não suportado: {annotation}")


def main():
    definitions = {}
    for name, model in {**vars(accounting),**vars(reconciliation)}.items():
        if isinstance(model, type) and is_dataclass(model) and model.__module__ in {accounting.__name__,reconciliation.__name__}:
            hints = get_type_hints(model)
            definitions[name] = {"type": "object", "additionalProperties": False,
                                 "properties": {f.name: schema_for(hints[f.name]) for f in fields(model)},
                                 "required": [f.name for f in fields(model)]}
    definitions["Money"]["properties"]["currency"]["pattern"] = "^[A-Z]{3}$"
    definitions["Provenance"]["properties"]["sha256"]["pattern"] = "^[a-f0-9]{64}$"
    definitions["Entity"]["properties"]["provenance"]["minItems"] = 1
    output = {"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Pari — modelos canônicos v1",
              "$defs": definitions, "oneOf": [{"$ref": f"#/$defs/{name}"} for name in definitions if name != "Entity"]}
    target = Path(__file__).resolve().parents[1] / "schemas" / "canonical-models.v1.schema.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Schema canônico gerado: {len(definitions)} entidades/objetos.")


if __name__ == "__main__":
    main()
