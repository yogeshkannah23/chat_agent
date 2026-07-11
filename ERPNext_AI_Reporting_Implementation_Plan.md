# ERPNext AI Reporting System - Implementation Plan

## Objective

Implement a production-ready AI reporting server for ERPNext using
FastAPI, LangGraph (ReAct), and a read-only MariaDB connection.

------------------------------------------------------------------------

# Phase 1 - Project Setup

## Structure

``` text
app/
 ├── api/
 ├── agent/
 ├── tools/
 ├── auth/
 ├── permissions/
 ├── database/
 ├── validators/
 ├── services/
 ├── cache/
 ├── prompts/
 ├── models/
 └── main.py
```

### Tasks

-   Create FastAPI project
-   Configure environment variables
-   Configure logging
-   Configure Docker
-   Add Redis
-   Configure SQLAlchemy/PyMySQL
-   Health endpoint

Deliverable: - FastAPI server running.

------------------------------------------------------------------------

# Phase 2 - Database Layer

Tasks

-   Create read-only MariaDB connection
-   Connection pool
-   Retry logic
-   Query timeout
-   Query execution service

Deliverable

-   execute_query(sql)

------------------------------------------------------------------------

# Phase 3 - ERP Authentication

Tasks

-   Authenticate ERPNext user
-   Get roles
-   Get user permissions
-   Session validation

Deliverable

-   get_current_user()

------------------------------------------------------------------------

# Phase 4 - Schema Explorer Tools

Implement tools:

-   list_tables()
-   describe_table(table)
-   search_columns(keyword)
-   get_relationships(table)
-   sample_rows(table)
-   get_indexes(table)

Cache metadata in Redis.

Deliverable

-   Fully working schema exploration.

------------------------------------------------------------------------

# Phase 5 - ReAct Agent

Nodes

1.  Planner
2.  Tool Executor
3.  SQL Generator
4.  SQL Validator
5.  SQL Executor
6.  Result Interpreter

Loop until enough schema is collected.

Deliverable

-   Agent capable of answering simple reporting questions.

------------------------------------------------------------------------

# Phase 6 - SQL Validator

Validation Rules

Allowed

-   SELECT
-   WITH
-   EXPLAIN

Blocked

-   INSERT
-   UPDATE
-   DELETE
-   DROP
-   ALTER
-   CREATE
-   TRUNCATE

Also reject

-   Multiple statements
-   INTO OUTFILE
-   LOAD_FILE
-   SLEEP()
-   BENCHMARK()

Deliverable

-   Safe SQL execution.

------------------------------------------------------------------------

# Phase 7 - Result Processing

Tasks

-   Convert SQL rows to JSON
-   Generate AI summary
-   Build chart-ready data
-   Pagination

Deliverable

-   Structured response.

------------------------------------------------------------------------

# Phase 8 - REST APIs

POST /chat

POST /query

GET /history

GET /health

------------------------------------------------------------------------

# Phase 9 - Logging

Store

-   User
-   Prompt
-   SQL
-   Execution time
-   Row count
-   Errors

------------------------------------------------------------------------

# Phase 10 - Testing

Unit Tests

-   Schema tools
-   Validator
-   Executor

Integration Tests

-   Authentication
-   SQL generation
-   Permissions

Performance Tests

-   Large tables
-   Concurrent users

------------------------------------------------------------------------

# Milestones

## Milestone 1

✔ FastAPI running

## Milestone 2

✔ Read-only database connectivity

## Milestone 3

✔ ERPNext authentication

## Milestone 4

✔ Schema exploration tools

## Milestone 5

✔ ReAct agent

## Milestone 6

✔ SQL validator

## Milestone 7

✔ Query execution

## Milestone 8

✔ AI summaries

## Milestone 9

✔ Production deployment

------------------------------------------------------------------------

# Definition of Done

The system should:

-   Authenticate ERPNext users.
-   Enforce ERPNext permissions.
-   Dynamically explore schema.
-   Generate accurate SQL.
-   Execute only validated read-only SQL.
-   Return summaries and tabular results.
-   Be modular, testable, and production-ready.
