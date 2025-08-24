"""Filesharing Service

Provides utilities for copying public Dropbox or Google Drive folders into
our accounts. Functions are also exposed as MCP tools via :mod:`mcp_interface`.
"""

# Import the MCP instance
from .mcp_interface import mcp

__all__ = [
    "mcp"  # Add mcp instance to __all__
] 
