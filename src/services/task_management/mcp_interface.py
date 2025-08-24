"""
MCP interface for Task Management service.
Provides deadline reminder and task management tools.
"""

from fastmcp import FastMCP
from .reminder_service import DeadlineEmailTool

# Create MCP instance for task management service  
mcp = FastMCP("Task Management Service")

@mcp.tool()
def send_deadline_reminders(sql_db, gmail_service, email_template_path: str) -> dict:
    """
    **SCHEDULED DAILY REMINDER TOOL - DO NOT USE DURING EMAIL PROCESSING**
    
    This tool sends daily deadline reminder emails to all clients with upcoming deadlines.
    
    **IMPORTANT**: This tool is ONLY for scheduled daily reminders (server startup or cron jobs).
    **DO NOT call this tool when processing individual emails or calendar events.**
    **For email-based calendar requests, use create_calendar_events_from_email instead.**
    
    This tool should only be called:
    - During server startup (for testing)
    - By scheduled cron jobs or Google Cloud Scheduler
    - Never during individual email processing workflows
    
    Args:
        sql_db: Database instance for client and deadline lookup
        gmail_service: Gmail service instance for sending emails
        email_template_path: Path to the HTML email template
        
    Returns:
        Dictionary with 'reminders_sent' (int) and 'status' (str) keys
    """
    try:
        deadline_tool = DeadlineEmailTool(sql_db, gmail_service, email_template_path)
        count = deadline_tool.run()
        return {
            "reminders_sent": count,
            "status": "success"
        }
    except Exception as e:
        return {
            "error": f"Failed to send deadline reminders: {str(e)}",
            "reminders_sent": 0,
            "status": "error"
        }

# Export the MCP instance
__all__ = ["mcp"] 