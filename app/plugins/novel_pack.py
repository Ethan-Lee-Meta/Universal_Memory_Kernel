"""
Novel Pack - Domain pack for creative writing/novel projects.
Provides schema, extraction, and budget rules optimized for fiction.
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


class NovelSchemaPlugin(SchemaPlugin):
    """Schema plugin for novel/creative writing domain."""
    
    @property
    def name(self) -> str:
        return "novel_schema"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    @property
    def description(self) -> str:
        return "Schema for creative writing and fiction"
    
    def get_entity_types(self) -> List[Dict[str, Any]]:
        return [
            {
                "type": "character",
                "description": "Story character",
                "properties": ["name", "aliases", "description", "role", "traits", "relationships"]
            },
            {
                "type": "location",
                "description": "Story location or setting",
                "properties": ["name", "description", "type", "features"]
            },
            {
                "type": "event",
                "description": "Plot event or scene",
                "properties": ["name", "description", "participants", "location", "time"]
            },
            {
                "type": "timeline_point",
                "description": "Point in story timeline",
                "properties": ["label", "chapter", "relative_order", "description"]
            },
            {
                "type": "canon",
                "description": "Canonical story fact (locked)",
                "properties": ["statement", "source", "chapter", "locked"]
            },
            {
                "type": "thread",
                "description": "Plot thread or arc",
                "properties": ["name", "status", "related_events", "resolution"]
            },
            {
                "type": "chapter",
                "description": "Chapter or section",
                "properties": ["number", "title", "summary", "word_count", "status"]
            },
        ]
    
    def get_relation_types(self) -> List[Dict[str, Any]]:
        return [
            {"predicate": "knows", "source_types": ["character"], "target_types": ["character"]},
            {"predicate": "located_in", "source_types": ["character", "event"], "target_types": ["location"]},
            {"predicate": "participates_in", "source_types": ["character"], "target_types": ["event"]},
            {"predicate": "causes", "source_types": ["event"], "target_types": ["event"]},
            {"predicate": "part_of", "source_types": ["event"], "target_types": ["thread"]},
            {"predicate": "before", "source_types": ["timeline_point"], "target_types": ["timeline_point"]},
            {"predicate": "contains", "source_types": ["chapter"], "target_types": ["event"]},
        ]


class NovelExtractorPlugin(ExtractorPlugin):
    """Extractor plugin for novel domain using rules."""
    
    @property
    def name(self) -> str:
        return "novel_extractor"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def extract(self, text: str, context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """Extract story-related information using patterns."""
        extractions = []
        
        # Extract character mentions (capitalized words that appear multiple times)
        words = re.findall(r'\b[A-Z][a-z]+\b', text)
        word_counts = {}
        for w in words:
            word_counts[w] = word_counts.get(w, 0) + 1
        
        for name, count in word_counts.items():
            if count >= 2:  # Appears at least twice
                extractions.append({
                    "type": "character",
                    "name": name,
                    "mentions": count,
                    "confidence": min(0.9, 0.5 + count * 0.1)
                })
        
        # Extract quoted dialogue
        dialogue_pattern = r'"([^"]+)"'
        for match in re.finditer(dialogue_pattern, text):
            if len(match.group(1)) > 20:  # Significant dialogue
                extractions.append({
                    "type": "event",
                    "kind": "dialogue",
                    "content": match.group(1)[:100],
                    "span": (match.start(), match.end()),
                    "confidence": 0.7
                })
        
        # Extract chapter/section markers
        chapter_pattern = r'(?:Chapter|CHAPTER|Part|PART)\s+(\d+|[IVXLC]+)'
        for match in re.finditer(chapter_pattern, text):
            extractions.append({
                "type": "chapter",
                "number": match.group(1),
                "span": (match.start(), match.end()),
                "confidence": 0.95
            })
        
        # Extract location mentions with "in/at" prepositions
        location_pattern = r'(?:in|at|to)\s+(?:the\s+)?([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)'
        for match in re.finditer(location_pattern, text):
            extractions.append({
                "type": "location",
                "name": match.group(1),
                "span": (match.start(), match.end()),
                "confidence": 0.6
            })
        
        return extractions


class NovelBudgetPlugin(BudgetPlugin):
    """Budget plugin for novel domain."""
    
    @property
    def name(self) -> str:
        return "novel_budget"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def allocate(self, total_tokens: int, task_type: str,
                 context: Dict[str, Any]) -> Dict[str, int]:
        """Allocate budget with never_trim for canon."""
        max_tokens, normalized_task = _normalize_budget_inputs(total_tokens, task_type, context)
        if normalized_task == "write_chapter":
            return {
                "canon": int(max_tokens * 0.20),
                "character_cards": int(max_tokens * 0.25),
                "recent_events": int(max_tokens * 0.20),
                "chapter_outline": int(max_tokens * 0.15),
                "constraints": int(max_tokens * 0.10),
                "timeline": int(max_tokens * 0.10),
            }
        elif normalized_task == "continuity_check":
            return {
                "canon": int(max_tokens * 0.35),
                "timeline": int(max_tokens * 0.25),
                "character_cards": int(max_tokens * 0.20),
                "recent_events": int(max_tokens * 0.20),
            }
        else:  # default
            return {
                "canon": int(max_tokens * 0.25),
                "character_cards": int(max_tokens * 0.20),
                "recent_events": int(max_tokens * 0.20),
                "world_building": int(max_tokens * 0.15),
                "timeline": int(max_tokens * 0.10),
                "threads": int(max_tokens * 0.10),
            }
    
    def get_priority_order(self, task_type: str) -> List[str]:
        """Return priority order (higher = trimmed last)."""
        return ["threads", "world_building", "timeline", 
                "recent_events", "character_cards", "canon"]
    
    def get_never_trim(self, task_type: str) -> List[str]:
        """Canon and constraints should never be trimmed."""
        return ["canon", "constraints"]


class NovelConflictPlugin(ConflictPlugin):
    """Conflict plugin for novel domain."""
    
    @property
    def name(self) -> str:
        return "novel_conflict"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def detect_conflicts(self, new_item: Dict, existing_items: List[Dict]) -> List[Dict]:
        """Detect continuity conflicts."""
        conflicts = []
        
        new_type = new_item.get("type", "")
        new_name = new_item.get("name", "").lower()
        
        for existing in existing_items:
            # Canon conflicts are serious
            if existing.get("type") == "canon" and existing.get("locked"):
                # Check if new item contradicts canon
                existing_statement = existing.get("statement", "").lower()
                new_statement = new_item.get("statement", "").lower()
                
                # Simple overlap check (in real impl, would use semantic comparison)
                if new_name and new_name in existing_statement:
                    conflicts.append({
                        "type": "potential_canon_conflict",
                        "existing_id": existing.get("id"),
                        "existing_canon": existing.get("statement"),
                        "new_item": new_item,
                        "severity": "critical"
                    })
            
            # Duplicate character names
            elif (new_type == "character" and 
                  existing.get("type") == "character" and
                  existing.get("name", "").lower() == new_name):
                conflicts.append({
                    "type": "duplicate_character",
                    "existing_id": existing.get("id"),
                    "severity": "medium"
                })
        
        return conflicts
    
    def resolve(self, conflict: Dict, strategy: str) -> Dict[str, Any]:
        """Resolve conflict - canon conflicts require manual review."""
        severity = conflict.get("severity", "low")
        
        if severity == "critical":
            # Canon conflicts always require manual review
            return {"action": "manual_review", "conflict": conflict}
        elif strategy == "replace":
            return {"action": "replace", "item_id": conflict.get("existing_id")}
        elif strategy == "merge":
            return {"action": "merge", "item_id": conflict.get("existing_id")}
        else:
            return {"action": "manual_review", "conflict": conflict}
    
    def get_strategies(self) -> List[str]:
        return ["merge", "replace", "keep_existing", "manual"]


class NovelEvaluationPlugin(EvaluationPlugin):
    """Evaluation plugin for novel domain."""
    
    @property
    def name(self) -> str:
        return "novel_evaluation"
    
    @property
    def version(self) -> str:
        return "1.0.0"
    
    def evaluate_write(self, item: Dict, evidence: List[Dict]) -> Dict[str, Any]:
        """Evaluate write quality for story artifacts."""
        score = 0.5
        issues = []
        
        item_type = item.get("type", "")
        
        # Character completeness
        if item_type == "character":
            if item.get("name"):
                score += 0.1
            if item.get("description"):
                score += 0.1
            if item.get("traits"):
                score += 0.1
            if item.get("relationships"):
                score += 0.1
        
        # Evidence support
        if len(evidence) >= 1:
            score += 0.1
        
        return {
            "score": min(1.0, score),
            "verdict": "pass" if score >= 0.6 else "needs_review",
            "details": {"issues": issues}
        }
    
    def evaluate_context(self, context_pack: Dict, query: str) -> Dict[str, Any]:
        """Evaluate context pack for writing tasks."""
        sections = context_pack.get("sections", {})
        
        # Check for critical sections
        has_canon = "canon" in sections
        has_characters = "character_cards" in sections
        
        constraint_coverage = 0.6
        if has_canon:
            constraint_coverage += 0.2
        if has_characters:
            constraint_coverage += 0.1
        
        noise_ratio = 0.15  # Some noise expected in creative tasks
        
        return {
            "score": constraint_coverage,
            "constraint_coverage": constraint_coverage,
            "noise_ratio": noise_ratio
        }


def register_novel_pack():
    """Register all novel pack plugins."""
    registry = get_registry()
    registry.register_schema(NovelSchemaPlugin())
    registry.register_extractor(NovelExtractorPlugin())
    registry.register_budget(NovelBudgetPlugin())
    registry.register_conflict(NovelConflictPlugin())
    registry.register_evaluation(NovelEvaluationPlugin())
