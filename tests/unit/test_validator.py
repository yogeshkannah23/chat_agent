"""Unit tests for SQL validator."""
import pytest
from app.validators.sql_validator import (
    validate_sql_syntax,
    validate_query,
    SQLValidationError,
    extract_tables_from_query,
    sanitize_table_name,
    sanitize_column_name
)


def test_valid_select_query():
    """Test valid SELECT query passes validation."""
    sql = "SELECT * FROM tabCustomer WHERE disabled = 0"
    is_valid, error = validate_sql_syntax(sql)
    assert is_valid
    assert error is None


def test_valid_with_cte():
    """Test valid WITH (CTE) query passes validation."""
    sql = """
    WITH top_customers AS (
        SELECT customer_name, SUM(grand_total) as total
        FROM tabSales_Invoice
        GROUP BY customer_name
    )
    SELECT * FROM top_customers
    """
    is_valid, error = validate_sql_syntax(sql)
    assert is_valid
    assert error is None


def test_blocked_insert():
    """Test INSERT statement is blocked."""
    sql = "INSERT INTO tabCustomer (name) VALUES ('Test')"
    is_valid, error = validate_sql_syntax(sql)
    assert not is_valid
    assert "INSERT" in error


def test_blocked_update():
    """Test UPDATE statement is blocked."""
    sql = "UPDATE tabCustomer SET disabled = 1 WHERE name = 'test'"
    is_valid, error = validate_sql_syntax(sql)
    assert not is_valid
    assert "UPDATE" in error


def test_blocked_delete():
    """Test DELETE statement is blocked."""
    sql = "DELETE FROM tabCustomer WHERE name = 'test'"
    is_valid, error = validate_sql_syntax(sql)
    assert not is_valid
    assert "DELETE" in error


def test_blocked_drop():
    """Test DROP statement is blocked."""
    sql = "DROP TABLE tabCustomer"
    is_valid, error = validate_sql_syntax(sql)
    assert not is_valid
    assert "DROP" in error


def test_blocked_sleep():
    """Test SLEEP function is blocked."""
    sql = "SELECT SLEEP(10)"
    is_valid, error = validate_sql_syntax(sql)
    assert not is_valid
    assert "SLEEP" in error


def test_blocked_load_file():
    """Test LOAD_FILE function is blocked."""
    sql = "SELECT LOAD_FILE('/etc/passwd')"
    is_valid, error = validate_sql_syntax(sql)
    assert not is_valid


def test_multiple_statements():
    """Test multiple statements are blocked."""
    sql = "SELECT * FROM tabCustomer; DROP TABLE tabCustomer;"
    is_valid, error = validate_sql_syntax(sql)
    assert not is_valid
    assert "Multiple statements" in error


def test_comment_removal():
    """Test SQL comments are removed."""
    sql = """
    SELECT * FROM tabCustomer -- This is a comment
    WHERE disabled = 0
    """
    is_valid, error = validate_sql_syntax(sql)
    assert is_valid


def test_validate_query_raises():
    """Test validate_query raises exception for invalid SQL."""
    sql = "INSERT INTO tabCustomer VALUES ('test')"
    with pytest.raises(SQLValidationError):
        validate_query(sql)


def test_extract_tables():
    """Test table name extraction."""
    sql = "SELECT * FROM tabCustomer JOIN tabSales_Invoice ON customer = name"
    tables = extract_tables_from_query(sql)
    assert "tabCustomer" in tables
    assert "tabSales_Invoice" in tables


def test_sanitize_valid_table():
    """Test sanitizing valid table name."""
    assert sanitize_table_name("tabCustomer") == "tabCustomer"
    assert sanitize_table_name("`tabCustomer`") == "tabCustomer"


def test_sanitize_invalid_table():
    """Test sanitizing invalid table name raises error."""
    with pytest.raises(SQLValidationError):
        sanitize_table_name("tab'; DROP TABLE users; --")


def test_sanitize_valid_column():
    """Test sanitizing valid column name."""
    assert sanitize_column_name("customer_name") == "customer_name"
    assert sanitize_column_name("`customer_name`") == "customer_name"


def test_sanitize_invalid_column():
    """Test sanitizing invalid column name raises error."""
    with pytest.raises(SQLValidationError):
        sanitize_column_name("col'; DROP TABLE users; --")


def test_max_query_length():
    """Test query length limit."""
    sql = "SELECT * FROM tabCustomer WHERE " + "name = 'test' OR " * 1000
    is_valid, error = validate_sql_syntax(sql)
    assert not is_valid
    assert "maximum length" in error


def test_empty_query():
    """Test empty query is invalid."""
    is_valid, error = validate_sql_syntax("")
    assert not is_valid
    assert "Empty" in error
