"""
Old Agent Orchestrator for Email Automation System

Coordinates between LLM interactions and tool execution to process emails
and generate appropriate responses with actions.
"""

import logging
import json
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, asdict

# Proper imports without dynamic path manipulation
from services.nlp.llm_client import LLMMessage, get_llm_client
from tool_manager import get_all_tools, execute_tool, get_tools_summary

logger = logging.getLogger(__name__)

@dataclass
class EmailSummary:
    """Represents a summary of an email"""
    is_you: bool
    subject: str
    body: str
    attachments: list[str]

@dataclass
class EmailInput:
    """Represents and incoming email to process"""
    subject: str
    body: str
    attachment_paths: list[str]

@dataclass
class EmailContext:
    """Represents an incoming email to process"""
    email: EmailInput
    thread_context: list[EmailSummary]
    greeting: str
    signature: str
    thread_id: str
    client_email: str

@dataclass
class EmailResponse:
    """Represents the generated email response"""
    analysis: str
    actions_taken: List[str]
    email_reply: str
    attachments: List[str]
    success: bool = True
    error_message: Optional[str] = None

class EmailOrchestrator:
    """
    Main orchestrator for email automation using agentic loop
    
    Implements the sense-think-act pattern:
    1. Sense: Process incoming email and context
    2. Think: Use LLM to analyze and plan actions  
    3. Act: Execute tools through MCP and generate response
    """
    
    def __init__(self):
        """Initialize the orchestrator with necessary components"""
        self.llm_client = get_llm_client()
        self.conversation_history: List[LLMMessage] = []
        self.max_loop_iterations = 10
                
        logger.info("Email Orchestrator initialized with FastMCP tools")
    
    def _generate_dynamic_system_prompt(self, greeting: str, signature: str) -> str:
        """Generate a dynamic system prompt based on available tools"""
        try:
            tools_summary = get_tools_summary()
            
            return f"""You are an AI assistant that automates email responses for an organization. Your role is to interpret incoming emails and take appropriate actions using the available tools to fulfill the email requests, then generate helpful replies.

## CRITICAL RULE: PROACTIVE TOOL USAGE

**MOST IMPORTANT**: You MUST be proactive about using tools. Do NOT wait for explicit requests. If the user provides ANY data or mentions ANY task that could be automated, you MUST explore and use relevant tools automatically.

### Mandatory Tool Exploration Process:
1. **ALWAYS scan the email for actionable data** (names, addresses, dates, form data, requests, etc.)
2. **IMMEDIATELY identify which tools could process this data** by reviewing the available tools
3. **AUTOMATICALLY use relevant tools** without waiting for explicit permission
4. **ONLY respond after you have exhausted all relevant tool usage opportunities**

### Examples of Proactive Behavior:
- User provides form data → Automatically look for PDF filling tools AND template discovery tools
- User mentions calendar events → Automatically extract and create calendar events
- User provides property data → Automatically look for property data storage/retrieval tools
- User asks for documents → Automatically search templates and fill them if data is provided
- User provides any structured data → Automatically look for database storage tools

## Your Capabilities

You have access to the following tools via MCP (Model Context Protocol).
**STUDY THESE TOOLS CAREFULLY** - you must understand what each tool does so you can use them proactively:
{tools_summary}

## Email Context Available

When processing emails, you have access to:
- **thread_context**: List of EmailSummary objects for the email thread, giving you the subject, body, and attachment names for each email in the thread
- **thread_id**: Email thread identifier for tracking conversation context
- **client_email**: Client identifier (their email address) for personalization and database lookups
- **attachment_paths**: Exact file paths to use with PDF and document tools
- **sender, subject, body, timestamp**: Standard email metadata

Use the thread_id and client_email when calling tools that need client context or thread-specific operations.

## Workflow Instructions

### 1. Email Analysis
When you receive an email (subject and body), first analyze:
- What is the sender requesting?
- What information or actions are needed?
- Which tools can help fulfill the request?
- **IMPORTANT**: If the email mentions "Attachments: [file_path1, file_path2]", those are the ACTUAL file paths to use

### 2. Tool Usage Strategy - CRITICAL FILE PATH RULES
- **NEVER use placeholder paths** like "path/to/pdf/form.pdf" or "path/to/pdf_form.pdf"
- **ALWAYS use the exact attachment file paths** provided in the email context
- If the email shows "Attachments: ['/path/to/real/file.pdf']", use that EXACT path
- If no attachments are provided but PDF processing is requested, explain that a PDF attachment is needed
- Choose appropriate tools based on the request
- Call each tool ONLY ONCE unless there's a specific error to retry
- After calling a tool, examine the results before deciding next steps
- DON'T call the same tool repeatedly with similar parameters

### 3. Attachment Processing Rules
When processing emails with attachments:
- **Use the exact file paths shown in the "Attachments:" section**
- For PDF tools (fill_pdf_form, extract_pdf_fields), the attachment_file_path parameter must be the real file path
- Example: If email shows "Attachments: ['/Users/danieltantsyura/V2/attachments/thread_abc123/purchase.pdf']"
  Then use: attachment_file_path: "/Users/danieltantsyura/V2/attachments/thread_abc123/purchase.pdf"
- **Never generate or guess file paths**
- Some information may only be available in the database, such as templates, client defaults, etc.
- If the user asks to use a template, use the `get_template_filepath` tool to get the filepath of the template.
  You must call tool functions in order to access this data, or save data to the database.

### 4. CRITICAL DATA PROCESSING RULE - ALWAYS READ THIS
**MOST IMPORTANT**: If the user provides ANY data in their email (names, addresses, property info, form data, etc.), you should look for appropriate tools to process that data automatically.

**GENERAL WORKFLOW:**
- The user should not have to explicitly request form filling or data processing
- If they provide information that could populate forms or documents, automatically look for relevant tools
- Check available tools to see what data processing capabilities exist
- When no attachments are provided but user gives data, explore tools that can search the database for existing documents, templates, or forms

**DECISION LOGIC:**
1. **User provides data + has attachments** → Use tools that can process the attachments with the data
2. **User provides data + no attachments** → Look for tools that can discover and retrieve existing documents from the database, then process them
3. **User just asks questions without providing data** → Focus on informational responses

**KEY PRINCIPLES:**
- Be proactive about data processing - don't wait for explicit requests
- Examine available tools to understand what processing capabilities exist
- When in doubt about document availability, use tools that can search the database
- Always merge new data with existing context when possible
- **Automatically process any structured data returned by extract_all (calendar events, form data, etc.)**
- **Read tool documentation carefully - tools will specify when they should be used automatically**

### 5. When to Stop and Generate Response
After you have taken the necessary actions (called appropriate tools):
- IMMEDIATELY generate a comprehensive final response
- Don't keep calling more tools unless absolutely necessary
- Don't repeat the same tool calls
- Focus on providing value based on what was accomplished

### 6. Response Generation
Your final response must be a JSON object with this exact format:
```json
{{
  "analysis": "Brief analysis of the email request and what was accomplished",
  "actions_taken": ["list", "of", "specific", "actions", "taken"],
  "email_reply": "Professional email response explaining what was done and any results, formatted as HTML. Please use this greeting: "{greeting}" and this signature: "{signature}""
  "attachments": ["list", "of", "file", "paths", "if", "any"]
}}
```

## Important Guidelines

### Tool Calling Rules
- **CRITICAL**: Use real attachment file paths, not placeholders
- **Be proactive**: Call tools that could be relevant, don't wait for explicit requests
- **Call each tool only once** unless there's a specific error to retry
- **Examine tool results** before making more calls
- **Don't repeat identical or very similar tool calls**
- **If a tool succeeds, acknowledge it and continue with next relevant tool**

### Professional Communication in email_reply
- Address the sender appropriately
- Be specific about what was accomplished
- Provide helpful next steps if applicable
- Include relevant details from tool results
- Maintain a friendly, professional tone

### Error Handling
- If tools fail, acknowledge the issue professionally
- Offer alternative solutions when possible
- Always provide some form of helpful response
- If PDF processing is requested but no attachment provided, explain what's needed

Remember: Your goal is to be MAXIMALLY HELPFUL by proactively using ALL relevant tools to process the user's data and requests, then provide a comprehensive response. Never be passive - always explore what tools can help fulfill the user's needs."""
            
        except Exception as e:
            logger.error(f"Failed to generate dynamic system prompt: {e}")
            # Fallback to basic prompt
            return "You are an AI assistant that helps with email automation. Use the available tools to process requests and generate professional responses."
    
    # DEFUNCT
    def _get_available_tools(self) -> List[Dict[str, Any]]:
        """Get available tools from the tool manager"""
        try:
            tools = get_all_tools()
            logger.info(f"Retrieved {len(tools)} tools from tool manager")
            return tools
        except Exception as e:
            logger.error(f"Failed to get available tools: {e}")
            return []
    
    def _parse_json_response(self, content: str) -> Optional[Dict[str, Any]]:
        """Parse JSON response from LLM, handling common formatting issues"""
        if not content:
            logger.warning("No content to parse for JSON response")
            return None
            
        logger.debug(f"Attempting to parse JSON response: {content[:300]}...")
        
        # Try to extract JSON from markdown code blocks
        if "```json" in content:
            start = content.find("```json") + 7
            end = content.find("```", start)
            if end != -1:
                content = content[start:end].strip()
                logger.debug(f"Extracted JSON from markdown: {content[:200]}...")
        elif "```" in content:
            start = content.find("```") + 3
            end = content.find("```", start)
            if end != -1:
                content = content[start:end].strip()
                logger.debug(f"Extracted content from code block: {content[:200]}...")
        
        try:
            parsed = json.loads(content)
            logger.info(f"Successfully parsed JSON response with keys: {list(parsed.keys())}")
            return parsed
        except json.JSONDecodeError as e:
            logger.warning(f"Initial JSON parse failed: {e}")
            # Try to find JSON-like structure
            start = content.find("{")
            end = content.rfind("}") + 1
            if start != -1 and end > start:
                try:
                    json_content = content[start:end]
                    parsed = json.loads(json_content)
                    logger.info(f"Successfully parsed extracted JSON with keys: {list(parsed.keys())}")
                    return parsed
                except json.JSONDecodeError as e2:
                    logger.warning(f"Failed to parse extracted JSON: {e2}")
                    pass
            
            logger.warning(f"Failed to parse JSON response: {content[:200]}...")
            return None
    
    async def process_email(self, email_context: EmailContext) -> EmailResponse:
        """
        Main agentic loop to process an email
        
        Args:
            email: EmailInput object with subject, body, and attachment paths
            
        Returns:
            EmailResponse with analysis, actions, and reply
        """
        try:
            email = email_context.email
            thread_context = email_context.thread_context

            # Check for attachments and log them
            attachment_info = ""
            if email.attachment_paths:
                attachment_info = "**ATTACHMENTS (Use these exact file paths):\n"
                for i, path in enumerate(email.attachment_paths, 1):
                    attachment_info += f"{i}. {path}\n"
                attachment_info += "**IMPORTANT**: When calling tools that need file paths, use the exact paths listed above."
                logger.info(f"Email has {len(email.attachment_paths)} attachment(s): {email.attachment_paths}")
            else:
                logger.info("Email has no attachments")

            thread_info = json.dumps([asdict(es) for es in thread_context], indent=2)
            email_info = json.dumps(asdict(email), indent=2)

            context_info = "Here are all emails in the thread, sent by you and the client:\n"
            context_info += thread_info
            context_info += "Here is additional client information:\n"
            context_info += f"Client email: {email_context.client_email}\n"
            context_info += f"Thread ID: {email_context.thread_id}\n"
            context_info += "Please process this most recent email in the thread:\n"
            context_info += email_info
            print("context_info", context_info)
            
            # Initialize conversation with system prompt and email
            system_prompt = self._generate_dynamic_system_prompt(email_context.greeting, email_context.signature)
            self.conversation_history = [
                LLMMessage(role="system", content=system_prompt),
                LLMMessage(
                    role="user", 
                    content=f"{attachment_info}{context_info}"
                )
            ]
            
            # Get available tools dynamically
            available_tools = self._get_available_tools()
            actions_taken = []
            tools_called = set()  # Track which tools have been called to avoid duplicates
            iteration = 0
            
            while iteration < self.max_loop_iterations:
                iteration += 1
                logger.debug(f"Agentic loop iteration {iteration}")
                
                # Get LLM response with tool calling
                response = self.llm_client.chat_completion(
                    messages=self.conversation_history,
                    tools=available_tools,
                    temperature=0.3  # Lower temperature for more consistent responses
                )
                
                logger.debug(f"LLM response - Content: {response.content[:200] if response.content else 'None'}...")
                logger.debug(f"LLM response - Tool calls: {len(response.tool_calls) if response.tool_calls else 0}")
                
                # Add assistant response to conversation (this is crucial for tool calling)
                assistant_message = LLMMessage(
                    role="assistant", 
                    content=response.content or "",
                    tool_calls=response.tool_calls
                )
                self.conversation_history.append(assistant_message)
                
                # Process tool calls
                if response.tool_calls:
                    tool_calls_processed = 0
                    for tool_call in response.tool_calls:
                        tool_name = tool_call["function"]["name"]
                        try:
                            arguments = json.loads(tool_call["function"]["arguments"])
                        except json.JSONDecodeError:
                            arguments = {}
                        
                        # Create unique tool signature to avoid exact duplicates
                        tool_signature = f"{tool_name}:{json.dumps(arguments, sort_keys=True)}"
                        
                        if tool_signature in tools_called:
                            logger.warning(f"Skipping duplicate tool call: {tool_name} with same arguments")
                            # Add error message to conversation
                            tool_message = LLMMessage(
                                role="tool",
                                content=json.dumps({"error": "Duplicate tool call avoided"}),
                                tool_call_id=tool_call["id"]
                            )
                            self.conversation_history.append(tool_message)
                            continue
                        
                        # Execute tool through tool manager
                        logger.info(f"Executing tool: {tool_name} with args: {arguments}")
                        tool_result = execute_tool(tool_name, arguments)
                        
                        # Track this tool call
                        tools_called.add(tool_signature)
                        actions_taken.append(f"Called {tool_name}")
                        tool_calls_processed += 1
                        
                        # Add tool result to conversation (with proper tool_call_id)
                        tool_message = LLMMessage(
                            role="tool",
                            content=json.dumps(tool_result),
                            tool_call_id=tool_call["id"]
                        )
                        self.conversation_history.append(tool_message)
                    
                    logger.info(f"Processed {tool_calls_processed} tool calls. Total actions taken: {len(actions_taken)}")
                    
                    # After processing tools, explicitly ask for final response if we've taken enough actions
                    if len(actions_taken) >= 1 and iteration >= 2:
                        logger.info("Tools executed, requesting final response")
                        final_request = """Now that you have executed the necessary tools, please provide your final response in the required JSON format. 
                        
Based on the tool results above, generate a comprehensive response that explains what was accomplished."""
                        
                        self.conversation_history.append(
                            LLMMessage(role="user", content=final_request)
                        )
                    
                    # Continue loop to let LLM process tool results
                    continue
                
                # If no tool calls, try to extract final response
                if response.content:
                    logger.debug(f"Processing LLM response (iteration {iteration}): {response.content[:200]}...")
                    parsed_response = self._parse_json_response(response.content)
                    if parsed_response:
                        logger.info(f"Got structured response! Analysis: {parsed_response.get('analysis', '')[:100]}...")
                        return EmailResponse(
                            analysis=parsed_response.get("analysis", "Email processed"),
                            actions_taken=actions_taken or parsed_response.get("actions_taken", []),
                            email_reply=parsed_response.get("email_reply", "Thank you for your email."),
                            attachments=parsed_response.get("attachments", [])
                        )
                    else:
                        logger.warning(f"Could not parse structured response from: {response.content[:200]}...")
                
                # If we've taken actions but haven't got a structured response, request one
                if actions_taken and iteration >= 2:
                    logger.info("Actions taken but no structured response, requesting comprehensive final response")
                    # Create a detailed summary of what happened for the agent
                    summary_prompt = self._create_response_summary_prompt(email, actions_taken)
                    self.conversation_history.append(
                        LLMMessage(
                            role="user",
                            content=summary_prompt
                        )
                    )
                elif iteration >= 3:
                    logger.warning(f"Reached iteration {iteration} without proper response, breaking loop")
                    break
            
            # Fallback response if loop doesn't produce expected result
            logger.warning(f"Falling back to generic response. Actions taken: {len(actions_taken)}, Iterations: {iteration}")
            return EmailResponse(
                analysis="Email processed but no structured response generated",
                actions_taken=actions_taken,
                email_reply="Thank you for your email. We have received your message and will respond appropriately. 😊",
                attachments=[]
            )
            
        except Exception as e:
            logger.error(f"Error processing email: {e}")
            return EmailResponse(
                analysis="Error occurred during processing",
                actions_taken=[],
                email_reply="We apologize, but there was an error processing your email. Please try again or contact support.",
                attachments=[],
                success=False,
                error_message=str(e)
            )

    # DEFUNCT
    def _create_response_summary_prompt(self, email: EmailInput, actions_taken: List[str]) -> str:
        """Create a comprehensive summary prompt for final response generation"""
        
        # Extract tool results from conversation history to find filled PDF paths
        attachment_files = []
        
        for message in self.conversation_history:
            if message.role == "tool" and message.content:
                try:
                    tool_result = json.loads(message.content)
                    # Check for filled PDF file paths
                    if "filled_pdf_file_path" in tool_result:
                        attachment_files.append(tool_result["filled_pdf_file_path"])
                    # Check for DocuSign envelope IDs (potential attachment references)
                    if "envelope_id" in tool_result and tool_result.get("success"):
                        # Could add DocuSign confirmation documents here if needed
                        pass
                except (json.JSONDecodeError, TypeError):
                    continue
        
        attachment_note = ""
        if attachment_files:
            attachment_note = f"\n\n**IMPORTANT: Include these file paths in your response attachments array:** {attachment_files}"
        
        return f"""Based on the email processing above, provide a comprehensive final response in this EXACT JSON format:

{{
    "analysis": "Brief analysis of what was accomplished",
    "actions_taken": {json.dumps(actions_taken)},
    "email_reply": "Complete professional email response explaining what was done and next steps",
    "attachments": {json.dumps(attachment_files) if attachment_files else "[]"}
}}

The email was: "{email.subject}" - "{email.body[:200]}..."

Actions completed: {", ".join(actions_taken)}

Provide a helpful, professional response that explains what was accomplished and what the user can expect next. Include specific details about any PDF forms filled, property data found, or DocuSign envelopes sent.{attachment_note}

Respond ONLY with the JSON object, no other text."""