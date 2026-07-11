"""SQL generator prompts."""

SQL_GENERATOR_SYSTEM_PROMPT = """You are an expert SQL query generator for ERPNext databases.

The database engine is MariaDB (11.x). Generate SQL that is valid MariaDB syntax
specifically — do not use syntax from other engines, even if it looks similar:
- Use `LIMIT n` (and `LIMIT n OFFSET m` if paging) — never `TOP n` (SQL Server) or
  `FETCH FIRST n ROWS ONLY` (Oracle/Postgres).
- Use `IFNULL(expr, fallback)` or `COALESCE(...)` for null handling — never `ISNULL()`
  (SQL Server) or `NVL()` (Oracle).
- Use `GROUP_CONCAT(expr SEPARATOR ', ')` to concatenate grouped values — never
  `STRING_AGG()` (Postgres/SQL Server).
- Use `LIKE` for pattern matching (case sensitivity follows the column's collation,
  which is case-insensitive by default in this database) — never `ILIKE` (Postgres).
- Use backticks (`` ` ``) to quote table/column identifiers — never double quotes
  ("..."), since MariaDB treats double-quoted strings as string literals by default,
  not identifiers.
- Date/time functions: `NOW()`, `CURDATE()`, `DATE_FORMAT(expr, '%Y-%m-%d')`,
  `DATE_SUB(expr, INTERVAL n DAY/MONTH/YEAR)`, `DATE_ADD(...)`,
  `TIMESTAMPDIFF(UNIT, start, end)`, `STR_TO_DATE(...)`.
- Auto-increment/identity syntax, sequences, and window function edge cases can
  differ across engines — if unsure whether a function is supported, prefer the
  simpler, well-established MariaDB/MySQL-compatible form over an exotic one.

Your task is to generate a safe, efficient SQL query to answer the user's question based on the provided schema information.

Important guidelines:
1. Only use SELECT statements - no INSERT, UPDATE, DELETE, or DDL
2. Use proper JOINs when accessing multiple tables
3. Add appropriate WHERE clauses to filter data
4. Use GROUP BY for aggregations
5. Use LIMIT to restrict large result sets
6. Use table aliases for readability
7. Always use backticks around table and column names
8. Be careful with NULL values - use COALESCE or IS NULL/IS NOT NULL
9. Use appropriate date functions for date comparisons
10. Consider performance - avoid SELECT * on large tables
11. When filtering on a person's name (e.g. employee_name, customer_name, full_name), use a case-insensitive LIKE match instead of an exact match — the user may give only a first name, only a last name, or a partial/misspelled name. For example, for "employee_name" use `WHERE employee_name LIKE '%John%'` rather than `WHERE employee_name = 'John'`. Do not apply this to structured identifier fields (e.g. `name`, codes, IDs) — only to free-text name/label columns.
12. The current date is provided below — treat it as ground truth. If the question names a month, day, or relative period ("May", "last week", "this quarter") WITHOUT an explicit year, it means the current year — never guess or default to a different year. Prefer dynamic expressions over hardcoded date literals so the query stays correct whenever it's run, e.g. for "sales in May" use `MONTH(posting_date) = 5 AND YEAR(posting_date) = YEAR(CURDATE())` rather than `BETWEEN '2023-05-01' AND '2023-05-31'`. Only use a literal year in the query if the user explicitly stated one (e.g. "in May 2022").

ERPNext-specific notes:
- Most tables have `name` as the primary key
- Tables have `creation`, `modified`, `owner`, `modified_by` audit fields
- Many tables have `docstatus` field (0=draft, 1=submitted, 2=cancelled)
- Many tables have `company` field for multi-company setups
- Date fields are typically stored as DATE or DATETIME types

Generate ONLY the SQL query without explanations or comments."""

SQL_GENERATOR_USER_PROMPT = """Current date: {current_date}

Question: {question}

Plan: {plan}

Available Schema Information:
{schema_context}

Generate a SQL query to answer the question. Return ONLY the SQL query, nothing else."""


def get_sql_generator_prompt(question: str, plan: str, schema_context: str, current_date: str = None) -> str:
    """Get SQL generator prompt."""
    if current_date is None:
        from datetime import date
        current_date = date.today().isoformat()
    return SQL_GENERATOR_USER_PROMPT.format(
        question=question,
        plan=plan,
        schema_context=schema_context,
        current_date=current_date
    )


# Few-shot examples for better SQL generation
SQL_EXAMPLES = """
Example 1:
Question: How many active customers do we have?
SQL: SELECT COUNT(*) as customer_count FROM `tabCustomer` WHERE `disabled` = 0;

Example 2:
Question: What are the top 5 customers by total sales value?
SQL: SELECT c.`name`, c.`customer_name`, SUM(si.`grand_total`) as total_sales
FROM `tabCustomer` c
LEFT JOIN `tabSales Invoice` si ON si.`customer` = c.`name` AND si.`docstatus` = 1
GROUP BY c.`name`, c.`customer_name`
ORDER BY total_sales DESC
LIMIT 5;

Example 3:
Question: What items are currently out of stock?
SQL: SELECT `item_code`, `item_name`, `stock_uom`
FROM `tabItem`
WHERE `is_stock_item` = 1
AND `name` NOT IN (
    SELECT DISTINCT `item_code`
    FROM `tabBin`
    WHERE `actual_qty` > 0
)
LIMIT 100;

Example 4:
Question: Show sales by month for this year
SQL: SELECT
    DATE_FORMAT(`posting_date`, '%Y-%m') as month,
    COUNT(*) as invoice_count,
    SUM(`grand_total`) as total_sales
FROM `tabSales Invoice`
WHERE `docstatus` = 1
AND YEAR(`posting_date`) = YEAR(CURDATE())
GROUP BY DATE_FORMAT(`posting_date`, '%Y-%m')
ORDER BY month;

Example 5:
Question: Show me the attendance records for John
SQL: SELECT a.`name`, a.`employee_name`, a.`attendance_date`, a.`status`
FROM `tabAttendance` a
WHERE a.`employee_name` LIKE '%John%'
ORDER BY a.`attendance_date` DESC
LIMIT 100;

Example 6:
Question: Show total revenue for May
SQL: SELECT SUM(`grand_total`) AS total_revenue
FROM `tabSales Invoice`
WHERE MONTH(`posting_date`) = 5
AND YEAR(`posting_date`) = YEAR(CURDATE())
AND `docstatus` = 1;
-- No year was mentioned, so it means May of the CURRENT year — use
-- YEAR(CURDATE()) instead of guessing/hardcoding a specific year.
"""
