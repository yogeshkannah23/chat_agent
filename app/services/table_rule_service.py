"""Admin-authored per-table rules, sent to the planner so it applies them
when deciding filters/joins for a table (e.g. "always filter by
docstatus = 1", "exclude cancelled records").

Unlike table descriptions, rules are never embedded/searched — they're just
looked up by table name for whichever tables the planner is already working
with, so this is a thin wrapper around the SQLite repo with no Qdrant
involvement.
"""
from typing import List, Dict, Any, Optional

from app.repositories import table_rule_repo


def set_rules(table_name: str, rules: str, updated_by: Optional[str]) -> Dict[str, Any]:
    """Record a new version of a table's rules."""
    return table_rule_repo.upsert_rules(table_name, rules, updated_by)


def get_rules_map(table_names: List[str]) -> Dict[str, str]:
    """Get the current rules text for a specific set of tables (e.g. the
    tables the planner is working with this turn) — skips tables with none."""
    all_current = {r["table_name"]: r["rules"] for r in table_rule_repo.list_current_rules()}
    return {t: all_current[t] for t in table_names if t in all_current}


def get_history(table_name: str) -> List[Dict[str, Any]]:
    return table_rule_repo.get_history(table_name)
