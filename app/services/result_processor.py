"""Result processing and formatting service."""
from typing import List, Dict, Any, Optional
import decimal
import structlog

logger = structlog.get_logger()

# Column names containing any of these (case-insensitive) are treated as
# monetary/amount/derived-comparison fields and rounded to 2 decimal places
# before being returned. This is a safety net alongside the ROUND(expr, 2)
# instruction in the SQL generator prompt — the LLM doesn't always apply it
# (e.g. a raw column selected without an explicit ROUND()), so this
# guarantees it regardless of what SQL was actually generated.
AMOUNT_COLUMN_KEYWORDS = [
    "amount", "total", "price", "cost", "value", "balance", "tax",
    "revenue", "paid", "due", "rate", "charge", "fee", "grand_total",
    "outstanding", "credit", "debit", "salary", "wage", "sum",
    "difference", "diff", "variance", "percent", "pct", "change", "ratio",
]


def _is_amount_column(column_name: str) -> bool:
    name = column_name.lower()
    return any(keyword in name for keyword in AMOUNT_COLUMN_KEYWORDS)


def round_amount_fields(results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Round numeric values in amount-like columns to 2 decimal places.
    Leaves non-numeric values (None, strings, bools) and non-amount columns
    untouched.

    MariaDB DECIMAL columns come back as Python `decimal.Decimal` via
    pymysql, not `float` — that type must be checked for explicitly, since
    `isinstance(value, float)` is False for a Decimal and silently skips it.
    """
    if not results:
        return results

    rounded_results = []
    for row in results:
        rounded_row = {}
        for column, value in row.items():
            is_numeric = isinstance(value, (int, float, decimal.Decimal)) and not isinstance(value, bool)
            if is_numeric and _is_amount_column(column):
                rounded_row[column] = round(float(value), 2)
            else:
                rounded_row[column] = value
        rounded_results.append(rounded_row)

    return rounded_results


class ProcessedResult:
    """Processed query result with metadata."""

    def __init__(
        self,
        results: List[Dict[str, Any]],
        total_rows: int,
        page: int = 1,
        page_size: int = 100
    ):
        self.results = results
        self.total_rows = total_rows
        self.page = page
        self.page_size = page_size
        self.numeric_columns = self._detect_numeric_columns()
        self.chart_suggestions = self._suggest_charts()

    def _detect_numeric_columns(self) -> List[str]:
        """Detect numeric columns for charting."""
        if not self.results:
            return []

        numeric_cols = []
        first_row = self.results[0]

        for key, value in first_row.items():
            if isinstance(value, (int, float)):
                numeric_cols.append(key)

        return numeric_cols

    def _suggest_charts(self) -> List[Dict[str, Any]]:
        """Suggest appropriate chart types based on data."""
        suggestions = []

        if not self.results or len(self.results) < 2:
            return suggestions

        # Check for time series data
        first_row = self.results[0]
        for key in first_row.keys():
            key_lower = key.lower()
            if any(term in key_lower for term in ['date', 'month', 'year', 'time']):
                if self.numeric_columns:
                    suggestions.append({
                        "type": "line",
                        "x_axis": key,
                        "y_axis": self.numeric_columns[0],
                        "title": f"{self.numeric_columns[0]} over {key}"
                    })
                break

        # Check for categorical data with counts
        if len(self.results) <= 20 and self.numeric_columns:
            # Assume first column is category, first numeric is value
            category_col = list(first_row.keys())[0]
            value_col = self.numeric_columns[0]

            suggestions.append({
                "type": "bar",
                "x_axis": category_col,
                "y_axis": value_col,
                "title": f"{value_col} by {category_col}"
            })

            if len(self.results) <= 10:
                suggestions.append({
                    "type": "pie",
                    "labels": category_col,
                    "values": value_col,
                    "title": f"Distribution of {value_col}"
                })

        return suggestions

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API response."""
        return {
            "results": self.results,
            "total_rows": self.total_rows,
            "page": self.page,
            "page_size": self.page_size,
            "numeric_columns": self.numeric_columns,
            "chart_suggestions": self.chart_suggestions
        }


async def process_results(
    raw_results: List[Dict[str, Any]],
    question: str,
    page: int = 1,
    page_size: int = 100
) -> ProcessedResult:
    """
    Process and format query results.

    Args:
        raw_results: Raw query results from database
        question: Original user question
        page: Page number (1-indexed)
        page_size: Number of rows per page

    Returns:
        ProcessedResult object
    """
    logger.info(
        "Processing query results",
        total_rows=len(raw_results),
        page=page,
        page_size=page_size
    )

    total_rows = len(raw_results)

    # Apply pagination
    start_idx = (page - 1) * page_size
    end_idx = start_idx + page_size
    paginated_results = raw_results[start_idx:end_idx]

    # Create processed result
    processed = ProcessedResult(
        results=paginated_results,
        total_rows=total_rows,
        page=page,
        page_size=page_size
    )

    logger.info(
        "Results processed",
        returned_rows=len(paginated_results),
        numeric_columns=len(processed.numeric_columns),
        chart_suggestions=len(processed.chart_suggestions)
    )

    return processed


def format_value(value: Any) -> str:
    """Format value for display."""
    if value is None:
        return "NULL"
    elif isinstance(value, float):
        return f"{value:.2f}"
    elif isinstance(value, bool):
        return "Yes" if value else "No"
    else:
        return str(value)


def format_results_as_table(results: List[Dict[str, Any]], max_rows: int = 20) -> str:
    """
    Format results as ASCII table.

    Args:
        results: Query results
        max_rows: Maximum rows to display

    Returns:
        Formatted table string
    """
    if not results:
        return "No results"

    # Get column names
    columns = list(results[0].keys())

    # Calculate column widths
    widths = {col: len(col) for col in columns}
    for row in results[:max_rows]:
        for col in columns:
            widths[col] = max(widths[col], len(format_value(row.get(col))))

    # Build table
    header = " | ".join(col.ljust(widths[col]) for col in columns)
    separator = "-+-".join("-" * widths[col] for col in columns)

    rows = []
    for row in results[:max_rows]:
        rows.append(" | ".join(
            format_value(row.get(col)).ljust(widths[col])
            for col in columns
        ))

    table = f"{header}\n{separator}\n" + "\n".join(rows)

    if len(results) > max_rows:
        table += f"\n\n... and {len(results) - max_rows} more rows"

    return table
