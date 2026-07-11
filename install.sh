#!/bin/bash
set -e

echo "=================================================="
echo "ERPNext AI Reporting System - Installation Script"
echo "=================================================="
echo ""

# Check if running from project directory
if [ ! -f "requirements.txt" ]; then
    echo "Error: Please run this script from the project root directory"
    exit 1
fi

# Check Python version
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
PYTHON_MAJOR=$(echo $PYTHON_VERSION | cut -d. -f1)
PYTHON_MINOR=$(echo $PYTHON_VERSION | cut -d. -f2)

if [ "$PYTHON_MAJOR" -lt 3 ] || ([ "$PYTHON_MAJOR" -eq 3 ] && [ "$PYTHON_MINOR" -lt 10 ]); then
    echo "Error: Python 3.10+ is required (found $PYTHON_VERSION)"
    exit 1
fi

echo "✓ Python $PYTHON_VERSION detected"
echo ""

# Create .env if it doesn't exist
if [ ! -f ".env" ]; then
    echo "Creating .env file from template..."
    cp .env.example .env
    echo "✓ .env file created"
    echo "⚠ Please edit .env file with your credentials before starting the services"
    echo ""
else
    echo "✓ .env file already exists"
    echo ""
fi

# Ask if user wants to create a virtual environment
read -p "Do you want to create a Python virtual environment? (y/n) " -n 1 -r
echo ""
if [[ $REPLY =~ ^[Yy]$ ]]; then
    if [ ! -d "venv" ]; then
        echo "Creating virtual environment..."
        python3 -m venv venv
        echo "✓ Virtual environment created"
        echo ""
    else
        echo "✓ Virtual environment already exists"
        echo ""
    fi

    echo "To activate the virtual environment, run:"
    echo "  source venv/bin/activate"
    echo ""

    read -p "Do you want to install dependencies now? (y/n) " -n 1 -r
    echo ""
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        echo "Installing dependencies..."
        source venv/bin/activate
        pip install --upgrade pip
        pip install -r requirements.txt
        echo "✓ Dependencies installed"
        echo ""
    fi
fi

# Check if Docker is installed
if command -v docker &> /dev/null; then
    echo "✓ Docker detected"
    if command -v docker-compose &> /dev/null; then
        echo "✓ Docker Compose detected"
        echo ""

        read -p "Do you want to start the services with Docker Compose? (y/n) " -n 1 -r
        echo ""
        if [[ $REPLY =~ ^[Yy]$ ]]; then
            # Check if .env has been configured
            if grep -q "sk-\.\.\." .env || grep -q "your-password" .env; then
                echo "⚠ Warning: .env file appears to have placeholder values"
                echo "Please configure your credentials before starting services"
                echo ""
                exit 1
            fi

            echo "Starting services with Docker Compose..."
            docker-compose -f docker/docker-compose.yml up -d
            echo ""
            echo "✓ Services started"
            echo ""
            echo "Waiting for services to be ready..."
            sleep 5
            echo ""

            # Check health
            if curl -f http://localhost:8000/health &> /dev/null; then
                echo "✓ Services are healthy and responding"
                echo ""
                echo "API is available at: http://localhost:8000"
                echo "API Documentation: http://localhost:8000/docs"
            else
                echo "⚠ Services started but health check failed"
                echo "Check logs with: docker-compose -f docker/docker-compose.yml logs"
            fi
        fi
    else
        echo "⚠ Docker Compose not found"
        echo "Install with: sudo apt-get install docker-compose"
    fi
else
    echo "⚠ Docker not found"
    echo "Docker is required for running the application"
    echo "Install from: https://docs.docker.com/get-docker/"
fi

echo ""
echo "=================================================="
echo "Installation Summary"
echo "=================================================="
echo ""
echo "Next steps:"
echo "1. Edit .env file with your credentials"
echo "2. Create read-only database user (see QUICKSTART.md)"
echo "3. Start services: docker-compose -f docker/docker-compose.yml up -d"
echo "4. Check health: curl http://localhost:8000/health"
echo "5. Test with a query (see QUICKSTART.md for examples)"
echo ""
echo "Documentation:"
echo "  - QUICKSTART.md - Quick start guide"
echo "  - README.md - Full documentation"
echo "  - DEPLOYMENT.md - Production deployment"
echo ""
echo "Run verification: python3 verify_setup.py"
echo ""
