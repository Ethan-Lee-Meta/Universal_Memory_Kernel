"""
Domain Pack Plugin System - Extensible plugin framework for UMK.
Supports schema, extractor, budget, conflict, and evaluation plugins.
"""
import json
import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional, Type
from pathlib import Path
import logging

logger = logging.getLogger("umk.plugins")


# ===============================
# Plugin Interfaces
# ===============================

class Plugin(ABC):
    """Base plugin interface."""
    
    @property
    @abstractmethod
    def name(self) -> str:
        """Plugin name."""
        pass
    
    @property
    @abstractmethod
    def version(self) -> str:
        """Plugin version."""
        pass
    
    @property
    def description(self) -> str:
        """Plugin description."""
        return ""


class SchemaPlugin(Plugin):
    """
    Schema plugin - defines entity types and relationships for a domain.
    """
    
    @abstractmethod
    def get_entity_types(self) -> List[Dict[str, Any]]:
        """
        Return list of entity type definitions.
        Each dict: {type: str, description: str, properties: [...]}
        """
        pass
    
    @abstractmethod
    def get_relation_types(self) -> List[Dict[str, Any]]:
        """
        Return list of relation type definitions.
        Each dict: {predicate: str, source_types: [...], target_types: [...]}
        """
        pass

    def get_relations(self) -> List[Dict[str, Any]]:
        """Backwards-compatible alias for relation definitions."""
        return self.get_relation_types()
    
    def validate_entity(self, entity_type: str, props: Dict) -> bool:
        """Validate entity against schema."""
        return True  # Default: accept all


class ExtractorPlugin(Plugin):
    """
    Extractor plugin - extracts structured information from text.
    """
    
    @abstractmethod
    def extract(self, text: str, context: Dict[str, Any]) -> List[Dict[str, Any]]:
        """
        Extract candidates from text.
        Returns list of extraction results.
        """
        pass
    
    @property
    def requires_llm(self) -> bool:
        """Whether this extractor requires LLM."""
        return False


class BudgetPlugin(Plugin):
    """
    Budget plugin - defines context pack budget allocation rules.
    """
    
    @abstractmethod
    def allocate(self, total_tokens: int, task_type: str, 
                 context: Dict[str, Any]) -> Dict[str, int]:
        """
        Allocate budget across sections.
        Returns {section_name: tokens}.
        """
        pass
    
    @abstractmethod
    def get_priority_order(self, task_type: str) -> List[str]:
        """
        Return section priority order for trimming.
        Higher priority sections are trimmed last.
        """
        pass
    
    def get_never_trim(self, task_type: str) -> List[str]:
        """Return sections that should never be trimmed."""
        return []


class ConflictPlugin(Plugin):
    """
    Conflict plugin - defines conflict resolution rules.
    """
    
    @abstractmethod
    def detect_conflicts(self, new_item: Dict, existing_items: List[Dict]) -> List[Dict]:
        """
        Detect conflicts between new item and existing items.
        Returns list of conflict descriptors.
        """
        pass
    
    @abstractmethod
    def resolve(self, conflict: Dict, strategy: str) -> Dict[str, Any]:
        """
        Resolve a conflict using specified strategy.
        Returns resolution action.
        """
        pass
    
    def get_strategies(self) -> List[str]:
        """Return available resolution strategies."""
        return ["merge", "replace", "keep_existing", "manual"]


class EvaluationPlugin(Plugin):
    """
    Evaluation plugin - evaluates memory quality and consistency.
    """
    
    @abstractmethod
    def evaluate_write(self, item: Dict, evidence: List[Dict]) -> Dict[str, Any]:
        """
        Evaluate a write operation quality.
        Returns {score: float, verdict: str, details: {...}}.
        """
        pass
    
    @abstractmethod
    def evaluate_context(self, context_pack: Dict, query: str) -> Dict[str, Any]:
        """
        Evaluate context pack quality.
        Returns {score: float, constraint_coverage: float, noise_ratio: float}.
        """
        pass


# ===============================
# Plugin Registry
# ===============================

class PluginRegistry:
    """
    Registry for managing domain pack plugins.
    """
    
    def __init__(self):
        self._schemas: Dict[str, SchemaPlugin] = {}
        self._extractors: Dict[str, ExtractorPlugin] = {}
        self._budgets: Dict[str, BudgetPlugin] = {}
        self._conflicts: Dict[str, ConflictPlugin] = {}
        self._evaluations: Dict[str, EvaluationPlugin] = {}
    
    def register_schema(self, plugin: SchemaPlugin):
        """Register a schema plugin."""
        self._schemas[plugin.name] = plugin
        logger.info(f"Registered schema plugin: {plugin.name} v{plugin.version}")
    
    def register_extractor(self, plugin: ExtractorPlugin):
        """Register an extractor plugin."""
        self._extractors[plugin.name] = plugin
        logger.info(f"Registered extractor plugin: {plugin.name} v{plugin.version}")
    
    def register_budget(self, plugin: BudgetPlugin):
        """Register a budget plugin."""
        self._budgets[plugin.name] = plugin
        logger.info(f"Registered budget plugin: {plugin.name} v{plugin.version}")
    
    def register_conflict(self, plugin: ConflictPlugin):
        """Register a conflict plugin."""
        self._conflicts[plugin.name] = plugin
        logger.info(f"Registered conflict plugin: {plugin.name} v{plugin.version}")
    
    def register_evaluation(self, plugin: EvaluationPlugin):
        """Register an evaluation plugin."""
        self._evaluations[plugin.name] = plugin
        logger.info(f"Registered evaluation plugin: {plugin.name} v{plugin.version}")
    
    def get_schema(self, name: str) -> Optional[SchemaPlugin]:
        return self._schemas.get(name)
    
    def get_extractor(self, name: str) -> Optional[ExtractorPlugin]:
        return self._extractors.get(name)
    
    def get_budget(self, name: str) -> Optional[BudgetPlugin]:
        return self._budgets.get(name)
    
    def get_conflict(self, name: str) -> Optional[ConflictPlugin]:
        return self._conflicts.get(name)
    
    def get_evaluation(self, name: str) -> Optional[EvaluationPlugin]:
        return self._evaluations.get(name)
    
    def list_plugins(self) -> Dict[str, List[str]]:
        """List all registered plugins by type."""
        return {
            "schema": list(self._schemas.keys()),
            "extractor": list(self._extractors.keys()),
            "budget": list(self._budgets.keys()),
            "conflict": list(self._conflicts.keys()),
            "evaluation": list(self._evaluations.keys()),
        }


# ===============================
# Policy Manager
# ===============================

@dataclass
class DomainPolicy:
    """
    Domain policy configuration.
    Binds plugins together for a specific domain mode.
    """
    policy_id: str
    name: str
    version: str
    schema_plugin: str = "default"
    extractor_plugin: str = "rules_fallback"
    budget_plugin: str = "default"
    conflict_plugin: str = "default"
    evaluation_plugin: str = "default"
    config: Dict[str, Any] = field(default_factory=dict)
    
    def compute_digest(self) -> str:
        """Compute policy digest for reproducibility."""
        content = json.dumps({
            "policy_id": self.policy_id,
            "version": self.version,
            "schema": self.schema_plugin,
            "extractor": self.extractor_plugin,
            "budget": self.budget_plugin,
            "conflict": self.conflict_plugin,
            "evaluation": self.evaluation_plugin,
            "config": self.config,
        }, sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()[:16]


class PolicyManager:
    """
    Manages domain policies and their plugin bindings.
    """
    
    def __init__(self, registry: PluginRegistry):
        self.registry = registry
        self.policies: Dict[str, DomainPolicy] = {}
    
    def load_policy(self, policy_data: Dict[str, Any]) -> DomainPolicy:
        """Load a policy from configuration."""
        policy = DomainPolicy(
            policy_id=policy_data.get("policy_id", ""),
            name=policy_data.get("name", ""),
            version=policy_data.get("version", "1.0"),
            schema_plugin=policy_data.get("schema_plugin", "default"),
            extractor_plugin=policy_data.get("extractor_plugin", "rules_fallback"),
            budget_plugin=policy_data.get("budget_plugin", "default"),
            conflict_plugin=policy_data.get("conflict_plugin", "default"),
            evaluation_plugin=policy_data.get("evaluation_plugin", "default"),
            config=policy_data.get("config", {}),
        )
        self.policies[policy.policy_id] = policy
        return policy
    
    def get_policy(self, policy_id: str) -> Optional[DomainPolicy]:
        """Get a loaded policy."""
        return self.policies.get(policy_id)
    
    def apply_policy(self, policy: DomainPolicy) -> Dict[str, Plugin]:
        """
        Resolve and return all plugins for a policy.
        """
        return {
            "schema": self.registry.get_schema(policy.schema_plugin),
            "extractor": self.registry.get_extractor(policy.extractor_plugin),
            "budget": self.registry.get_budget(policy.budget_plugin),
            "conflict": self.registry.get_conflict(policy.conflict_plugin),
            "evaluation": self.registry.get_evaluation(policy.evaluation_plugin),
        }


# Global registry instance
_registry: Optional[PluginRegistry] = None

def get_registry() -> PluginRegistry:
    """Get or create the global plugin registry."""
    global _registry
    if _registry is None:
        _registry = PluginRegistry()
    return _registry
