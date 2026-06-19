#!/bin/bash
# OCR MCP Server launcher (Linux / macOS)
# 用法: ./start_mcp.sh           # stdio 模式（默认）
#       ./start_mcp.sh --http    # HTTP 模式（监听 127.0.0.1:8001）

set -e
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR/backend"

echo "========================================"
echo "  OCR MCP Server"
echo "========================================"
echo

# Activate conda env if available
if command -v conda &> /dev/null; then
    # shellcheck disable=SC1091
    source "$(conda info --base)/etc/profile.d/conda.sh"
    if conda env list | grep -q "PaddleOCR-Server"; then
        conda activate PaddleOCR-Server
    else
        conda activate base
    fi
fi

# Verify fastmcp
if ! python -c "import fastmcp" 2>/dev/null; then
    echo "[WARN] fastmcp not installed. Installing..."
    pip install "fastmcp>=2.0" "mcp>=1.0"
fi

echo "[OK] Working dir: $(pwd)"
echo "[OK] Python: $(python --version)"
echo
echo "========================================"
echo "  MCP Server Starting"
echo "========================================
echo "  Configure your MCP client to use:
echo "    python -m mcp_server
echo "  Press Ctrl+C to stop
echo "========================================
echo

python -m mcp_server "$@"
