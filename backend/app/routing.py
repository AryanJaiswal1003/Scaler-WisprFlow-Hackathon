"""Versioned civic routing with explicit source provenance."""
import hashlib
import json
import os
from pathlib import Path
from pydantic import BaseModel, ConfigDict, Field, model_validator

class Source(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    title: str
    publisher: str
    url: str
    accessed_on: str
    evidence: str

class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    key: str
    agency: str
    action: str
    reason: str
    categories: list[str] = Field(default_factory=list)
    source_ids: list[str] = Field(default_factory=list)
    official_channels: list[str] = Field(default_factory=list)
    uncertainty: str | None = None
    simulated: bool = False

class Dependency(BaseModel):
    task: str
    prerequisite: str
    reason: str

class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ruleset_id: str
    version: str
    source: str
    mode: str = "simulated"
    jurisdiction: str = "Unverified"
    jurisdiction_verified: bool = False
    sources: list[Source] = Field(default_factory=list)
    rules: list[Rule] = Field(min_length=1)
    dependencies: list[Dependency]
    fallback: Rule
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_graph(self):
        keys = [r.key for r in self.rules] + [self.fallback.key]
        if len(keys) != len(set(keys)): raise ValueError("Rule task keys must be unique")
        edges = {}
        for edge in self.dependencies:
            if edge.task not in keys or edge.prerequisite not in keys or edge.task in edges: raise ValueError("Invalid or multiple task dependencies")
            edges[edge.task] = edge.prerequisite
        for key in edges:
            seen = set()
            while key in edges:
                if key in seen: raise ValueError("Cyclic routing dependency")
                seen.add(key); key = edges[key]
        return self

SIMULATED_LIMITATIONS = [
    "No boundary, ownership or official responsibility has been verified.",
    "Suggestions are derived only from the explicit category and versioned synthetic rule file; an officer must review the suggested tasks.",
    "The dependency order is synthetic and does not establish that one civic condition caused another.",
]

def load_rules():
    default_path = Path(__file__).parent / "data" / "civic_knowledge_bengaluru.json"
    path = Path(os.getenv("CIVIC_KNOWLEDGE_PATH") or os.getenv("ROUTING_RULES_PATH", str(default_path)))
    rules = RuleSet.model_validate_json(path.read_text(encoding="utf-8"))
    canonical = json.dumps(rules.model_dump(), sort_keys=True, separators=(",", ":"))
    return rules, hashlib.sha256(canonical.encode()).hexdigest()

def published_rules() -> dict:
    ruleset, config_hash = load_rules()
    limitations = ruleset.limitations or SIMULATED_LIMITATIONS
    return {
        "mode": ruleset.mode,
        "ruleset_id": ruleset.ruleset_id,
        "rules_version": ruleset.version,
        "rules_hash": config_hash,
        "source": ruleset.source,
        "jurisdiction": ruleset.jurisdiction,
        "jurisdiction_verified": ruleset.jurisdiction_verified,
        "sources": [source.model_dump() for source in ruleset.sources],
        "rules": [rule.model_dump() for rule in ruleset.rules],
        "dependencies": [edge.model_dump() for edge in ruleset.dependencies],
        "fallback": ruleset.fallback.model_dump(),
        "limitations": limitations,
    }

def published_agencies() -> dict:
    ruleset, config_hash = load_rules()
    names = []
    for rule in [*ruleset.rules, ruleset.fallback]:
        if rule.agency not in names:
            names.append(rule.agency)
    return {
        "mode": ruleset.mode,
        "ruleset_id": ruleset.ruleset_id,
        "rules_hash": config_hash,
        "source": ruleset.source,
        "jurisdiction": ruleset.jurisdiction,
        "jurisdiction_verified": ruleset.jurisdiction_verified,
        "agencies": [{"name": name, "simulated": ruleset.mode == "simulated", "jurisdiction_verified": ruleset.jurisdiction_verified} for name in names],
    }

def order_by_dependencies(matches: list[Rule], dependencies: dict[str, Dependency]) -> list[Rule]:
    rules_by_key = {rule.key: rule for rule in matches}
    visited: set[str] = set()
    ordered: list[Rule] = []

    def visit(key: str):
        if key in visited:
            return
        edge = dependencies.get(key)
        if edge and edge.prerequisite in rules_by_key:
            visit(edge.prerequisite)
        visited.add(key)
        ordered.append(rules_by_key[key])

    for rule in matches:
        visit(rule.key)
    return ordered

def evaluate(category: str, description: str) -> dict:
    ruleset, config_hash = load_rules()
    matches = [rule for rule in ruleset.rules if category in rule.categories]
    if not matches: matches = [ruleset.fallback]
    selected = {rule.key for rule in matches}
    dependencies = {edge.task: edge for edge in ruleset.dependencies if edge.task in selected and edge.prerequisite in selected}
    matches = order_by_dependencies(matches, dependencies)
    tasks = [{"key": rule.key, "agency": rule.agency, "action": rule.action, "depends_on": dependencies[rule.key].prerequisite if rule.key in dependencies else None} for rule in matches]
    limitations = ruleset.limitations or SIMULATED_LIMITATIONS
    return {
        "mode": ruleset.mode,
        "ruleset_id": ruleset.ruleset_id,
        "rules_version": ruleset.version,
        "rules_hash": config_hash,
        "source": ruleset.source,
        "jurisdiction": ruleset.jurisdiction,
        "jurisdiction_verified": ruleset.jurisdiction_verified,
        "review_required": True,
        "sources": [source.model_dump() for source in ruleset.sources],
        "candidates": [
            {
                "rule_id": rule.id,
                "agency": rule.agency,
                "reason": rule.reason,
                "source_ids": rule.source_ids,
                "official_channels": rule.official_channels,
                "uncertainty": rule.uncertainty,
            }
            for rule in matches
        ],
        "dependencies": [edge.model_dump() for edge in dependencies.values()],
        "tasks": tasks,
        "limitations": limitations,
    }
