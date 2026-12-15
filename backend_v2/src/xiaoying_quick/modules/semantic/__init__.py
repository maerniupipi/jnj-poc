"""语义层：结构化的指标 / 维度 / 模型定义，以及把结构化查询编译成 SQL。"""

from .catalog import (
    caliber_lines,
    formula_text,
    lab_formulas,
    lab_glossary,
    prompt_catalog,
)
from .compiler import CompiledQuery, SemanticCompileError, compile_query
from .query import ResolvedQuery, SemanticQueryError, resolve_query, supported_dimensions
from .recall import Recall, index_items, lexical_recall, recall_catalog, vector_recall
from .schema import SemanticLayer, parse_layer
from .scope import (
    ScopeDenied,
    ScopeGrant,
    ScopeRule,
    SemanticScope,
    rewrite_sql_with_scope,
)
from .timewin import TimeSpec, TimeSpecError
from .validation import ValidationReport, validate_content, validate_layer

__all__ = [
    "CompiledQuery",
    "ResolvedQuery",
    "SemanticCompileError",
    "SemanticLayer",
    "SemanticQueryError",
    "ScopeDenied",
    "ScopeGrant",
    "ScopeRule",
    "SemanticScope",
    "TimeSpec",
    "Recall",
    "TimeSpecError",
    "ValidationReport",
    "caliber_lines",
    "compile_query",
    "formula_text",
    "lab_formulas",
    "index_items",
    "lab_glossary",
    "lexical_recall",
    "parse_layer",
    "prompt_catalog",
    "recall_catalog",
    "resolve_query",
    "rewrite_sql_with_scope",
    "supported_dimensions",
    "vector_recall",
    "validate_content",
    "validate_layer",
]
