"""
Coding Pack - Domain pack for programming/coding projects.
Provides schema, extraction, and budget rules optimized for code.
"""
from typing import List, Dict, Any
from .base import (
    SchemaPlugin, ExtractorPlugin, BudgetPlugin, 
    ConflictPlugin, EvaluationPlugin, get_registry
)
import re


def _normalize_budget_inputs(total_tokens: Any, task_type: Any, context: Dict[str, Any]) -> tuple[int, str]:
    ctx = context or {}
    max_tokens = total_tokens
    if isinstance(total_tokens, dict):
        max_tokens = total_tokens.get("max_tokens") or total_tokens.get("maxTokens") or total_tokens.get("tokens")
    try:
        max_tokens = int(max_tokens)
    except (TypeError, ValueError):
        max_tokens = 0
    normalized_task = task_type if isinstance(task_type, str) else ""
    if not normalized_task and isinstance(task_type, dict):
        normalized_task = str(task_type.get("mode") or task_type.get("task_type") or "")
    if not normalized_task:
        normalized_task = str(ctx.get("mode") or ctx.get("task_type") or "")
    if not normalized_task:
        normalized_task = "general"
    return max_tokens, normalized_task


class CodingSchemaPlugin(SchemaPlugin):
    """Schema plugin for coding domain."""
    
    @property
    def name(self) -> str:
        return "coding_schema"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    @property
    def description(self) -> str:
        return "Schema for programming and software development"
    
    def get_entity_types(self) -> List[Dict[str, Any]]:
        return [
            {
                "type": "module",
                "description": "Code module or package",
                "properties": ["name", "path", "language", "dependencies"]
            },
            {
                "type": "symbol",
                "description": "Function, class, or variable",
                "properties": ["name", "kind", "signature", "docstring", "file", "line"]
            },
            {
                "type": "test",
                "description": "Test case or test suite",
                "properties": ["name", "status", "coverage", "file"]
            },
            {
                "type": "error",
                "description": "Error, bug, or issue",
                "properties": ["type", "message", "stacktrace", "file", "line"]
            },
            {
                "type": "adr",
                "description": "Architecture Decision Record",
                "properties": ["title", "status", "decision", "rationale", "consequences"]
            },
            {
                "type": "tooling",
                "description": "Build tool, dependency, or configuration",
                "properties": ["name", "version", "purpose", "config_file"]
            },
        ]
    
    def get_relation_types(self) -> List[Dict[str, Any]]:
        return [
            {"predicate": "imports", "source_types": ["module"], "target_types": ["module"]},
            {"predicate": "defines", "source_types": ["module"], "target_types": ["symbol"]},
            {"predicate": "calls", "source_types": ["symbol"], "target_types": ["symbol"]},
            {"predicate": "tests", "source_types": ["test"], "target_types": ["symbol", "module"]},
            {"predicate": "causes", "source_types": ["symbol"], "target_types": ["error"]},
            {"predicate": "uses", "source_types": ["module"], "target_types": ["tooling"]},
        ]


class CodingExtractorPlugin(ExtractorPlugin):
    """Extractor plugin for coding domain using rules."""
    
    @property
    def name(self) -> str:
        return "coding_extractor"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def extract(self, text: str, context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract code-related information using patterns."""
        extractions = []
        
        # Extract function definitions (Python-like)
        func_pattern = r'def\s+(\w+)\s*\([^)]*\):'
        for match in re.finditer(func_pattern, text):
            extractions.append({
                "type": "symbol",
                "kind": "function",
                "name": match.group(1),
                "span": (match.start(), match.end()),
                "confidence": 0.9
            })
        
        # Extract class definitions
        class_pattern = r'class\s+(\w+)\s*[:\(]'
        for match in re.finditer(class_pattern, text):
            extractions.append({
                "type": "symbol",
                "kind": "class",
                "name": match.group(1),
                "span": (match.start(), match.end()),
                "confidence": 0.9
            })
        
        # Extract imports
        import_pattern = r'(?:from\s+(\S+)\s+)?import\s+(\S+)'
        for match in re.finditer(import_pattern, text):
            module = match.group(1) or match.group(2)
            extractions.append({
                "type": "module",
                "name": module,
                "span": (match.start(), match.end()),
                "confidence": 0.85
            })
        
        # Extract error patterns
        error_pattern = r'(?:Error|Exception|Traceback)[^\n]*'
        for match in re.finditer(error_pattern, text):
            extractions.append({
                "type": "error",
                "message": match.group(0),
                "span": (match.start(), match.end()),
                "confidence": 0.7
            })
        
        return extractions


class CodingBudgetPlugin(BudgetPlugin):
    """Budget plugin for coding domain."""
    
    @property
    def name(self) -> str:
        return "coding_budget"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def allocate(self, total_tokens: int, task_type: str,
                 context: Dict[str, Any]) -> Dict[str, int]:
        """Allocate budget with emphasis on tooling and location info."""
        max_tokens, normalized_task = _normalize_budget_inputs(total_tokens, task_type, context)
        if normalized_task == "debug":
            return {
                "error_context": int(max_tokens * 0.35),
                "relevant_code": int(max_tokens * 0.30),
                "tooling": int(max_tokens * 0.15),
                "documentation": int(max_tokens * 0.10),
                "history": int(max_tokens * 0.10),
            }
        elif normalized_task == "implement":
            return {
                "specification": int(max_tokens * 0.25),
                "relevant_code": int(max_tokens * 0.35),
                "patterns": int(max_tokens * 0.15),
                "tooling": int(max_tokens * 0.15),
                "constraints": int(max_tokens * 0.10),
            }
        else:  # default
            return {
                "relevant_code": int(max_tokens * 0.40),
                "documentation": int(max_tokens * 0.20),
                "tooling": int(max_tokens * 0.15),
                "context": int(max_tokens * 0.15),
                "history": int(max_tokens * 0.10),
            }
    
    def get_priority_order(self, task_type: str) -> List[str]:
        """Return priority order (higher = trimmed last)."""
        if task_type == "debug":
            return ["history", "documentation", "tooling", "relevant_code", "error_context"]
        else:
            return ["history", "context", "documentation", "patterns", "relevant_code"]
    
    def get_never_trim(self, task_type: str) -> List[str]:
        """Critical sections that should never be trimmed."""
        return ["error_context", "specification"]


class CodingConflictPlugin(ConflictPlugin):
    """Conflict plugin for coding domain."""
    
    @property
    def name(self) -> str:
        return "coding_conflict"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def detect_conflicts(self, new_item: Dict, existing_items: List[Dict]) -> List[Dict]:
        """Detect conflicts based on file location and symbol names."""
        conflicts = []
        
        new_file = new_item.get("file", "")
        new_line = new_item.get("line", 0)
        new_name = new_item.get("name", "")
        
        for existing in existing_items:
            # Same symbol name in same file
            if (existing.get("name") == new_name and 
                existing.get("file") == new_file):
                conflicts.append({
                    "type": "duplicate_symbol",
                    "existing_id": existing.get("id"),
                    "new_item": new_item,
                    "severity": "high"
                })
            
            # Overlapping line ranges
            elif (existing.get("file") == new_file and
                  abs(existing.get("line", 0) - new_line) < 5):
                conflicts.append({
                    "type": "proximity",
                    "existing_id": existing.get("id"),
                    "new_item": new_item,
                    "severity": "low"
                })
        
        return conflicts
    
    def resolve(self, conflict: Dict, strategy: str) -> Dict[str, Any]:
        """Resolve conflict using strategy."""
        if strategy == "replace":
            return {"action": "replace", "item_id": conflict.get("existing_id")}
        elif strategy == "merge":
            return {"action": "merge", "item_id": conflict.get("existing_id")}
        elif strategy == "keep_existing":
            return {"action": "skip"}
        else:
            return {"action": "manual_review", "conflict": conflict}


class CodingEvaluationPlugin(EvaluationPlugin):
    """Evaluation plugin for coding domain."""
    
    @property
    def name(self) -> str:
        return "coding_evaluation"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def evaluate_write(self, item: Dict, evidence: List[Dict]) -> Dict[str, Any]:
        """Evaluate write quality for code artifacts."""
        score = 0.5
        issues = []
        
        # Check for required fields
        if item.get("file"):
            score += 0.1
        if item.get("line"):
            score += 0.1
        if item.get("name"):
            score += 0.1
        
        # Check evidence quality
        if len(evidence) >= 1:
            score += 0.1
        if len(evidence) >= 3:
            score += 0.1
        
        return {
            "score": min(1.0, score),
            "verdict": "pass" if score >= 0.7 else "needs_review",
            "details": {"issues": issues}
        }
    
    def evaluate_context(self, context_pack: Dict, query: str) -> Dict[str, Any]:
        """Evaluate context pack for coding tasks."""
        sections = context_pack.get("sections", {})
        
        # Check if relevant sections exist
        has_code = "relevant_code" in sections or "code" in sections
        has_tooling = "tooling" in sections
        
        constraint_coverage = 0.8 if has_code else 0.4
        if has_tooling:
            constraint_coverage += 0.1
        
        # Estimate noise (sections that might not be relevant)
        noise_ratio = 0.1  # Default low noise
        
        return {
            "score": constraint_coverage,
            "constraint_coverage": constraint_coverage,
            "noise_ratio": noise_ratio
        }


def register_coding_pack():
    """Register all coding pack plugins."""
    registry = get_registry()
    registry.register_schema(CodingSchemaPlugin())
    registry.register_extractor(CodingExtractorPlugin())
    registry.register_budget(CodingBudgetPlugin())
    registry.register_conflict(CodingConflictPlugin())
    registry.register_evaluation(CodingEvaluationPlugin())
