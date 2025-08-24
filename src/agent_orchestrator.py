"""
Agent Orchestrator for Email Automation System

Coordinates between Gemini LLM and FastMCP tools to process emails
and generate appropriate responses with actions using the official FastMCP Gemini integration.

This replaces the previous conversation-based agentic loop with a single comprehensive
prompt to Gemini using FastMCP client integration for tool discovery and execution.
"""

import logging
import json
import os
import asyncio
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, asdict
from pathlib import Path

# FastMCP and Gemini imports following the official documentation pattern
from fastmcp import Client as FastMCPClient
from google import genai

logger = logging.getLogger(__name__)

@dataclass
class EmailSummary:
    """Represents a summary of an email in a thread"""
    is_you: bool
    subject: str
    body: str
    attachments: List[str]

@dataclass
class EmailInput:
    """Represents an incoming email to be processed"""
    subject: str
    body: str
    attachment_paths: List[str]

@dataclass
class EmailContext:
    """Complete context for email processing"""
    email: EmailInput
    thread_context: List[EmailSummary]
    client_email: str
    thread_id: str
    greeting: str
    signature: str

@dataclass
class EmailResponse:
    """Represents the generated email response"""
    analysis: str
    actions_taken: List[str]
    email_reply: str
    attachments: List[str]
    success: bool = True
    error_message: Optional[str] = None

class AgentOrchestrator:
    """
    Main orchestrator that uses official FastMCP Gemini integration to process emails
    and generate responses with automatic tool discovery and execution.
    """
    
    def __init__(self, server_script_path: Optional[str] = None):
        """
        Initialize the orchestrator with FastMCP client and Gemini client.
        
        Args:
            server_script_path: Path to the FastMCP server script. Defaults to our fastmcp_server.py
        """
        # Set default path to our FastMCP server
        if server_script_path is None:
            current_dir = Path(__file__).parent
            server_script_path = str(current_dir / "fastmcp_server.py")
        
        # Initialize FastMCP client following the official pattern
        # This will use Python Stdio transport as documented
        self.mcp_client = FastMCPClient(server_script_path)
        
        # Initialize Gemini client following the official pattern
        self.gemini_client = genai.Client()
        
        # Configure API key
        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY or GOOGLE_API_KEY environment variable is required")
        
        logger.info(f"Initialized AgentOrchestrator connecting to FastMCP server: {server_script_path}")

    def _create_comprehensive_prompt(self, email_context: EmailContext) -> str:
        """
        Create a comprehensive prompt optimized for FastMCP + Gemini integration.
        
        This prompt is designed to work with Gemini's tool calling capabilities
        and FastMCP's automatic tool discovery, following best practices from
        the FastMCP documentation.
        """
        
        # Serialize thread context for the prompt
        thread_info = json.dumps([asdict(es) for es in email_context.thread_context], indent=2)
        
        # Extract attachment information
        attachment_info = self._extract_attachment_info(email_context.email.attachment_paths)
        
        prompt = f"""You are an Elite Email Processing Agent with access to various tools for real estate agents. Your role is to analyze emails, gather necessary information using available tools, and generate professional responses.

## CURRENT EMAIL CONTEXT

**Client Email**: {email_context.client_email}
**Thread ID**: {email_context.thread_id}

**Incoming Email**:
- **Subject**: {email_context.email.subject}
- **Body**: {email_context.email.body}

**Attachments**: {attachment_info}

**Thread History**:
{thread_info}

**Email Greeting**: {email_context.greeting}
**Email Signature**: {email_context.signature}

## YOUR TASK

1. **ANALYZE** the email to understand what the sender needs
2. **USE AVAILABLE TOOLS** to gather any additional information required
3. **TAKE APPROPRIATE ACTIONS** using tools when necessary
4. **GENERATE A PROFESSIONAL RESPONSE** that addresses all aspects of the email

## TOOL USAGE GUIDELINES

- Use tools proactively when additional information is needed
- You can use multiple tools in succession to get the information you need. Think before using every tool if another tool might be required before or after.
- When data can be retrieved, use tools to get the information you need. NEVER MAKE ASSUMPTIONS.
- Here are some keywords to look out for in an email that highly indicate a tool should be used: [
            "pdf", "form", "fill", "w-4", "w4", "1099", "i-9", "i9",
            "property", "address", "real estate", "research",
            "sign", "signature", "docusign", "document", "contract",
            "analyze", "status", "check", "database", "store", "save",
            "scrape", "data", "information"
        ]

## RESPONSE FORMAT

ALWAYS provide your response as a JSON object with this exact structure:

```json
{{
  "analysis": str, a brief analysis of the email request and what was accomplished,
  "actions_taken": List[str], a list of tools you used (if any), including the tool name and any arguments you used, and the result of the action,
  "email_reply": str, a professional email response explaining what was done and any results, formatted as HTML. Use the provided greeting: '{email_context.greeting}' and signature: '{email_context.signature}',
  "attachments": List[str], a list of file paths to the attachments you used, if any
}}
```

## Essential Rules
1. **Tool Usage**: Use tools when you need to. If you cannot find the information you need, use tools. If a tool does not work like you think it should, explicitly say so.
2. **Professional Tone**: Maintain a helpful, professional, and empathetic tone in all responses
3. **Completeness**: Address all aspects of the email, don't leave questions unanswered
4. **Action Documentation**: Clearly document all actions taken in the actions_taken array
5. **Privacy Protection**: Never expose sensitive customer data inappropriately
6. **Error Handling**: If tools fail or information is unavailable, acknowledge this professionally
7. **Greeting & Signature**: Always use the provided greeting and signature in your email_reply
8. **Attachments (CRITICAL)**: Use real attachment file paths, not placeholders. Do not make up file paths or file names. If you cannot find the file, say so.

**NOW PROCESS THE EMAIL ABOVE**: Analyze the email context, use available tools as needed, and provide your response in the required JSON format. This task is vital to our customer success - give it your absolute best effort."""

        print(prompt)
        return prompt

    def _extract_attachment_info(self, attachments: List[str]) -> str:
        """Extract and format attachment information for the prompt"""
        if not attachments:
            return "No attachments"
        
        attachment_details = []
        for attachment_path in attachments:
            if os.path.exists(attachment_path):
                file_size = os.path.getsize(attachment_path)
                file_name = os.path.basename(attachment_path)
                # Use as_posix() to ensure consistent forward slashes across platforms
                clean_path = Path(attachment_path).as_posix()
                attachment_details.append(f"- {file_name} ({file_size} bytes) at \"{clean_path}\"")
            else:
                clean_path = Path(attachment_path).as_posix()
                attachment_details.append(f"- {clean_path} (file not found)")
        
        print(attachment_details)
        return "\n".join(attachment_details)
    
    async def process_email(self, email_context: EmailContext) -> EmailResponse:
        """
        Process an email using official FastMCP Gemini integration.
        
        Args:
            email_context: Complete email context including thread history
            
        Returns:
            EmailResponse with generated reply and actions taken
        """
        try:
            # Create comprehensive prompt optimized for FastMCP integration
            prompt = self._create_comprehensive_prompt(email_context)
            
            # Use the official FastMCP + Gemini integration pattern
            logger.info("Generating response with official FastMCP Gemini integration")
            
            # Follow the exact pattern from the FastMCP documentation
            async with self.mcp_client:
                # Ensure FastMCP client session is fully initialized by using a blocking operation
                # This provides the same synchronization effect as print(prompt) was accidentally providing
                await asyncio.sleep(5)
                
                response = await self.gemini_client.aio.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=prompt,
                    config=genai.types.GenerateContentConfig(
                        temperature=0.3,  # Lower temperature for more consistent responses
                        tools=[self.mcp_client.session],  # Official FastMCP integration pattern
                    ),
                )
            
            # Parse the response text
            response_data = self._parse_json_response(response.text)
            
            # Create EmailResponse object
            email_response = EmailResponse(
                analysis=response_data.get("analysis", "Email processed"),
                actions_taken=response_data.get("actions_taken", []),
                email_reply=response_data.get("email_reply", "Thank you for your email."),
                attachments=response_data.get("attachments", []),
                success=True,
                error_message=None
            )
            
            logger.info(f"Email processed successfully. Analysis: {email_response.analysis[:100]}...")
            return email_response
            
        except Exception as e:
            logger.error(f"Error processing email: {e}")
            # Return fallback response
            return EmailResponse(
                analysis=f"Error occurred during processing: {str(e)}",
                actions_taken=["error_fallback"],
                email_reply="Thank you for your email. We have received your message and will respond as soon as possible. If this is urgent, please contact our support team directly.",
                attachments=[],
                success=False,
                error_message=str(e)
            )

    def _parse_json_response(self, response_text: str) -> Dict[str, Any]:
        """
        Parse JSON response from the model, with fallback handling.
        
        Args:
            response_text: Raw response text from the model
            
        Returns:
            Parsed JSON data or fallback structure
        """
        try:
            # Try to parse as JSON directly
            return json.loads(response_text)
        except json.JSONDecodeError:
            try:
                # Try to extract JSON from markdown code blocks
                import re
                json_match = re.search(r'```json\s*(\{.*?\})\s*```', response_text, re.DOTALL)
                if json_match:
                    return json.loads(json_match.group(1))
                
                # Try to find JSON-like structure
                json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
                if json_match:
                    return json.loads(json_match.group(0))
                    
            except json.JSONDecodeError:
                pass
            
            # Fallback: create structured response from text
            logger.warning("Could not parse JSON response, creating fallback structure")
            return {
                "analysis": "Response generated but JSON parsing failed",
                "actions_taken": ["text_response_generated"],
                "email_reply": response_text,
                "attachments": []
            }

    async def close(self):
        """Clean up resources - not needed with async context manager pattern"""
        # With the async context manager pattern, cleanup is automatic
        logger.info("AgentOrchestrator cleanup complete")

# Example usage and testing
async def main():
    """Example usage of the AgentOrchestrator with FastMCP integration"""
    orchestrator = AgentOrchestrator()
    
    try:
        # Example email context
        email_context = EmailContext(
            email=EmailInput(
                subject="Question about order status",
                body="Hi, I placed an order last week (order #12345) and haven't received any updates. Can you please let me know the status?",
                attachment_paths=[]
            ),
            thread_context=[
                EmailSummary(
                    is_you=False,
                    subject="Order confirmation",
                    body="Thank you for your order #12345. We'll send updates soon.",
                    attachments=[]
                )
            ],
            client_email="customer@example.com",
            thread_id="thread_123",
            greeting="Hello Customer,",
            signature="Best regards,\nThe Estate Parrot Team"
        )
        
        # Process the email
        response = await orchestrator.process_email(email_context)
        
        print("Generated Response:")
        print(f"Analysis: {response.analysis}")
        print(f"Actions: {response.actions_taken}")
        print(f"Email Reply: {response.email_reply}")
        print(f"Success: {response.success}")
        
    finally:
        await orchestrator.close()

if __name__ == "__main__":
    asyncio.run(main())