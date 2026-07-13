"""Masks likely-sensitive values in DB rows before they're sent to the LLM.

Targeted PII redaction, not blanket anonymization: columns/values that look
like contact details, credentials, financial or government-ID data are
replaced with a placeholder tag. Everything else (names, statuses, dates,
counts, categorical values) passes through unchanged, since the LLM needs
those to generate accurate SQL and write a meaningful answer summary.

This is a best-effort heuristic, not a guarantee — it reduces what reaches
the LLM, it doesn't formally anonymize the data.
"""
from typing import Any, Dict, List, Optional
import re

# Column names containing any of these (case-insensitive) are always masked,
# regardless of what the value looks like.
SENSITIVE_COLUMN_KEYWORDS = [
    "email", "phone", "mobile", "fax", "contact_number",
    "password", "passwd", "pwd", "secret", "token", "api_key", "private_key",
    "salary", "wage", "compensation", "ctc",
    "bank_account", "account_no", "account_number", "iban", "swift", "routing_number",
    "card_number", "credit_card", "cvv", "pin",
    "ssn", "social_security", "national_id", "passport", "aadhar", "aadhaar",
    "pan_number", "tax_id", "gstin","_seen", "words"
    "address", "street", "dob", "date_of_birth", "birth_date", "usd","inr","amount","total",
]

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^\+?[0-9][0-9\-\s().]{6,14}[0-9]$")
CARD_PATTERN = re.compile(r"^\d{13,19}$")


def _is_sensitive_column(column_name: str) -> bool:
    name = column_name.lower()
    return any(keyword in name for keyword in SENSITIVE_COLUMN_KEYWORDS)


def _mask_by_value_shape(value: str) -> Optional[str]:
    if EMAIL_PATTERN.match(value):
        return "[EMAIL]"
    if CARD_PATTERN.match(value.replace(" ", "").replace("-", "")):
        return "[CARD_NUMBER]"
    if PHONE_PATTERN.match(value):
        return "[PHONE]"
    return None


def mask_value(column_name: str, value: Any) -> Any:
    """Mask a single value if its column name or shape looks sensitive."""
    if value is None:
        return value

    if _is_sensitive_column(column_name):
        return "[REDACTED]"

    str_value = str(value).strip()
    if not str_value:
        return value

    masked = _mask_by_value_shape(str_value)
    return masked if masked is not None else value


def mask_row(row: Dict[str, Any]) -> Dict[str, Any]:
    """Mask sensitive values in a single row, leaving other fields untouched."""
    return {col: mask_value(col, val) for col, val in row.items()}


def mask_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Mask sensitive values across a list of rows (e.g. sample or query results)."""
    return [mask_row(row) for row in rows]
