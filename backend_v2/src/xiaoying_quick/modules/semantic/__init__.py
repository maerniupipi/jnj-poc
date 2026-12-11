"""语义层：结构化的指标 / 维度 / 模型定义，以及把结构化查询编译成 SQL。"""

from .catalog import formula_text, lab_formulas, lab_glossary, prompt_catalog
from .compiler import CompiledQuery, SemanticCompileError, compile_query
from .query import ResolvedQuery, SemanticQueryError, resolve_query, supported_dimensions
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
    "TimeSpecError",
    "ValidationReport",
    "compile_query",
    "formula_text",
    "lab_formulas",
    "lab_glossary",
    "parse_layer",
    "prompt_catalog",
    "resolve_query",
    "rewrite_sql_with_scope",
    "supported_dimensions",
    "validate_content",
    "validate_layer",
]
