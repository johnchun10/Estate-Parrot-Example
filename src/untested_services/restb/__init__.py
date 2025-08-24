"""
Restb Service Package

Provides access to Restb.ai computer vision APIs for property image analysis,
including property description generation and room feature analysis.
"""
# Import the MCP instance
from .mcp_interface import mcp

__all__ = [
    "mcp"  # Add mcp instance to __all__
] 
