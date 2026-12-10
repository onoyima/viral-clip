#!/bin/bash
# Installation script for Viral Clip Generator

set -e

echo "====================================="
echo "Viral Clip Generator - Installer"
echo "====================================="
echo ""

# Check Python version
PYTHON_VERSION=$(python3 --version 2>&1 | awk '{print $2}')
echo "Python version: $PYTHON_VERSION"

# Check if Python 3.8+
REQUIRED_VERSION="3.8"
if ! python3 -c "import sys; exit(0 if sys.version_info >= (3, 8) else 1)" 2>/dev/null; then
    echo "Error: Python 3.8 or higher is required"
    exit 1
fi

# Install system dependencies
echo ""
echo "Installing system dependencies..."
if command -v apt-get &> /dev/null; then
    # Debian/Ubuntu
    sudo apt-get update
    sudo apt-get install -y ffmpeg python3-pip python3-venv
elif command -v brew &> /dev/null; then
    # macOS
    brew install ffmpeg
elif command -v dnf &> /dev/null; then
    # Fedora
    sudo dnf install -y ffmpeg python3-pip
elif command -v pacman &> /dev/null; then
    # Arch Linux
    sudo pacman -S ffmpeg python-pip
else
    echo "Warning: Could not install ffmpeg automatically. Please install it manually."
fi

# Install yt-dlp
echo ""
echo "Installing yt-dlp..."
pip3 install -U yt-dlp

# Create virtual environment
echo ""
echo "Creating virtual environment..."
python3 -m venv venv
source venv/bin/activate

# Install Python dependencies
echo ""
echo "Installing Python dependencies..."
pip install --upgrade pip
pip install -r requirements.txt

# Download Whisper model (optional, will download on first use)
echo ""
echo "Whisper models will be downloaded automatically on first use."
echo "Available models: tiny, base, small, medium, large"
echo "Recommended: base (good balance of speed and accuracy)"

# Create directories
echo ""
echo "Creating directories..."
mkdir -p temp output cookies logs

# Copy environment file
echo ""
if [ ! -f .env ]; then
    cp .env.example .env
    echo "Created .env file. Edit it to add your social media credentials."
fi

echo ""
echo "====================================="
echo "Installation complete!"
echo "====================================="
echo ""
echo "To activate the environment:"
echo "  source venv/bin/activate"
echo ""
echo "To run:"
echo "  python main.py "https://youtube.com/watch?v=...""
echo ""
echo "For help:"
echo "  python main.py --help"
echo ""
