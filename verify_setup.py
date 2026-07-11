#!/usr/bin/env python3
"""
Setup verification script for ERPNext AI Reporting System.
Run this to verify that all components are properly configured.
"""
import sys
import os
from pathlib import Path


def check_file_exists(filepath: str, description: str) -> bool:
    """Check if a file exists."""
    if Path(filepath).exists():
        print(f"✅ {description}")
        return True
    else:
        print(f"❌ {description} - NOT FOUND")
        return False


def check_directory_exists(dirpath: str, description: str) -> bool:
    """Check if a directory exists."""
    if Path(dirpath).is_dir():
        print(f"✅ {description}")
        return True
    else:
        print(f"❌ {description} - NOT FOUND")
        return False


def check_python_version() -> bool:
    """Check Python version is 3.10+."""
    version = sys.version_info
    if version.major >= 3 and version.minor >= 10:
        print(f"✅ Python {version.major}.{version.minor}.{version.micro}")
        return True
    else:
        print(f"❌ Python {version.major}.{version.minor}.{version.micro} - NEED 3.10+")
        return False


def check_env_file() -> bool:
    """Check if .env file exists and has required variables."""
    if not Path(".env").exists():
        print("❌ .env file - NOT FOUND")
        print("   Run: cp .env.example .env")
        return False

    required_vars = [
        "MARIADB_HOST",
        "MARIADB_USER",
        "MARIADB_PASSWORD",
        "MARIADB_DATABASE",
        "OPENAI_API_KEY"
    ]

    with open(".env", "r") as f:
        content = f.read()

    missing = []
    for var in required_vars:
        if var not in content or f"{var}=" not in content:
            missing.append(var)

    if missing:
        print(f"❌ .env file - MISSING VARIABLES: {', '.join(missing)}")
        return False
    else:
        print("✅ .env file exists with required variables")
        return True


def check_imports() -> bool:
    """Check if key Python packages can be imported."""
    packages = {
        "fastapi": "FastAPI",
        "sqlalchemy": "SQLAlchemy",
        "redis": "Redis",
        "openai": "OpenAI",
        "langchain": "LangChain",
        "langgraph": "LangGraph",
        "pydantic": "Pydantic",
        "structlog": "Structlog"
    }

    all_ok = True
    for package, name in packages.items():
        try:
            __import__(package)
            print(f"✅ {name} package")
        except ImportError:
            print(f"❌ {name} package - NOT INSTALLED")
            all_ok = False

    return all_ok


def main():
    """Run all verification checks."""
    print("=" * 60)
    print("ERPNext AI Reporting System - Setup Verification")
    print("=" * 60)
    print()

    checks = []

    # Python version
    print("Checking Python version...")
    checks.append(check_python_version())
    print()

    # Project structure
    print("Checking project structure...")
    checks.append(check_directory_exists("app", "app/ directory"))
    checks.append(check_directory_exists("tests", "tests/ directory"))
    checks.append(check_directory_exists("docker", "docker/ directory"))
    checks.append(check_file_exists("requirements.txt", "requirements.txt"))
    checks.append(check_file_exists("README.md", "README.md"))
    checks.append(check_file_exists("QUICKSTART.md", "QUICKSTART.md"))
    print()

    # Core modules
    print("Checking core modules...")
    checks.append(check_file_exists("app/main.py", "app/main.py"))
    checks.append(check_file_exists("app/config.py", "app/config.py"))
    checks.append(check_file_exists("app/api/routes.py", "app/api/routes.py"))
    checks.append(check_file_exists("app/agent/graph.py", "app/agent/graph.py"))
    checks.append(check_file_exists("app/database/connection.py", "app/database/connection.py"))
    print()

    # Environment configuration
    print("Checking environment configuration...")
    checks.append(check_env_file())
    print()

    # Docker configuration
    print("Checking Docker configuration...")
    checks.append(check_file_exists("docker/Dockerfile", "Dockerfile"))
    checks.append(check_file_exists("docker/docker-compose.yml", "docker-compose.yml"))
    print()

    # Python packages (if running in venv)
    print("Checking Python packages...")
    checks.append(check_imports())
    print()

    # Summary
    print("=" * 60)
    total = len(checks)
    passed = sum(checks)
    failed = total - passed

    if failed == 0:
        print(f"✅ ALL CHECKS PASSED ({passed}/{total})")
        print()
        print("Next steps:")
        print("1. Configure .env file with your credentials")
        print("2. Start services: docker-compose -f docker/docker-compose.yml up -d")
        print("3. Check health: curl http://localhost:8000/health")
        print("4. Read QUICKSTART.md for detailed instructions")
        return 0
    else:
        print(f"❌ {failed} CHECK(S) FAILED ({passed}/{total} passed)")
        print()
        print("Please fix the issues above before proceeding.")
        if failed == 1 and not Path(".env").exists():
            print("Quick fix: cp .env.example .env")
        return 1


if __name__ == "__main__":
    sys.exit(main())
