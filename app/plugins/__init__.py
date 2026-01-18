# UMK Plugins Package
from .base import (
    Plugin, SchemaPlugin, ExtractorPlugin, BudgetPlugin,
    ConflictPlugin, EvaluationPlugin,
    PluginRegistry, PolicyManager, DomainPolicy,
    get_registry
)
from .coding_pack import register_coding_pack
from .novel_pack import register_novel_pack

__all__ = [
    "Plugin", "SchemaPlugin", "ExtractorPlugin", "BudgetPlugin",
    "ConflictPlugin", "EvaluationPlugin",
    "PluginRegistry", "PolicyManager", "DomainPolicy",
    "get_registry",
    "register_coding_pack", "register_novel_pack"
]

# Auto-register built-in packs
def init_plugins():
    """Initialize and register all built-in plugins."""
    register_coding_pack()
    register_novel_pack()
