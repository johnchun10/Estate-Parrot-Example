"""
MCP interface for Stripe service.
Currently minimal to prevent loading warnings.
"""

from fastmcp import FastMCP

# Create MCP instance for stripe service
mcp = FastMCP("Stripe Service")

# Currently no tools exposed - this is just to prevent service loading warnings
# Tools can be added here when needed

# Export the MCP instance
__all__ = ["mcp"] 