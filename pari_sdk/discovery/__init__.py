"""Utilities for safe source discovery."""

from .postgres import (
    CatalogInventory,
    CatalogRelation,
    CompanyCoverage,
    EligibleCompany,
    ForeignKey,
    IndexInfo,
    PostgresCatalogScanner,
    SchemaColumn,
    classify_modules,
    map_company_coverage,
)

__all__ = [
    "CatalogInventory",
    "CatalogRelation",
    "CompanyCoverage",
    "EligibleCompany",
    "ForeignKey",
    "IndexInfo",
    "PostgresCatalogScanner",
    "SchemaColumn",
    "classify_modules",
    "map_company_coverage",
]
