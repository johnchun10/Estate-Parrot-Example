#!/usr/bin/env python3
"""
DocuSign Service Package

Provides DocuSign electronic signature integration for the email automation system.

Avoid importing heavy sub-modules (and their dependencies) at package import time
to prevent circular-import issues.  Access ``services.docusign.mcp`` lazily when
first requested.
"""

# Public attribute that this package exposes on demand
__all__ = ["mcp"]

def __getattr__(name):
    """Dynamically import sub-components on first access.

    This prevents a circular-import chain:
    pdf_processor → services.docusign (this package) → mcp_interface →
    pdf_docusign_pipeline → pdf_processor.
    """
    if name == "mcp":
        from .mcp_interface import mcp as _mcp
        return _mcp
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
