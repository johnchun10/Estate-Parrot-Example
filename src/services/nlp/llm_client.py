"""
LLM Client for Email Automation System

Provides LLM interaction interfaces for the agent orchestrator.
Acts as a bridge between the agentic system and the underlying NLP services.
"""

import logging
import json
from dataclasses import dataclass
from typing import Dict, Any, List, Optional

# Proper imports without dynamic path manipulation
from .nlp_service import NlpService
from .gemini_api import GeminiAPI
import config

logger = logging.getLogger(__name__)

@dataclass
class LLMMessage:
    """Represents a message in the LLM conversation"""
    role: str  # "system", "user", "assistant", "tool"
    content: str
    tool_calls: Optional[List[Dict[str, Any]]] = None
    tool_call_id: Optional[str] = None

@dataclass
class LLMResponse:
    """Represents a response from the LLM"""
    content: Optional[str] = None
    tool_calls: Optional[List[Dict[str, Any]]] = None

class LLMClient:
    """
    LLM client that interfaces with NLP services for agentic workflows
    
    Provides tool calling capabilities and conversation management
    for the agent orchestrator.
    """
    
    def __init__(self):
        """Initialize the LLM client with NLP service"""
        try:
            gemini_api = GeminiAPI('gemini-2.5-flash-preview-05-20', config.GEMINI_API_KEY)
            self.nlp_service = NlpService(gemini_api)
            logger.info("LLM Client initialized with Gemini API")
        except Exception as e:
            logger.error(f"Failed to initialize LLM client: {e}")
            raise
    
    def chat_completion(
        self, 
        messages: List[LLMMessage], 
        tools: Optional[List[Dict[str, Any]]] = None,
        temperature: float = 0.7
    ) -> LLMResponse:
        """
        Generate a chat completion with optional tool calling
        
        Args:
            messages: List of conversation messages
            tools: Available tools for the LLM to call
            temperature: Sampling temperature
            
        Returns:
            LLMResponse with content and/or tool calls
        """
        try:
            # Convert messages to a conversation prompt
            conversation_text = self._messages_to_prompt(messages)
            
            # If tools are available, try structured tool selection
            if tools and self._should_call_tools(conversation_text, tools):
                return self._handle_intelligent_tool_calling(conversation_text, tools)
            else:
                # Generate regular text response
                response_text = self.nlp_service.gemini_api.send_prompt(conversation_text)
                return LLMResponse(content=response_text)
                
        except Exception as e:
            logger.error(f"Chat completion failed: {e}")
            return LLMResponse(content="I apologize, but I encountered an error processing your request. Please try again.")
    
    def _messages_to_prompt(self, messages: List[LLMMessage]) -> str:
        """Convert message list to a single prompt"""
        prompt_parts = []
        
        for message in messages:
            if message.role == "system":
                prompt_parts.append(f"SYSTEM: {message.content}")
            elif message.role == "user":
                prompt_parts.append(f"USER: {message.content}")
            elif message.role == "assistant":
                prompt_parts.append(f"ASSISTANT: {message.content}")
            elif message.role == "tool":
                prompt_parts.append(f"TOOL RESULT: {message.content}")
        
        return "\n\n".join(prompt_parts)
    
    def _should_call_tools(self, conversation_text: str, tools: List[Dict[str, Any]]) -> bool:
        """Determine if we should call tools based on the conversation"""
        # Enhanced heuristic - look for specific action keywords
        tool_keywords = [
            "pdf", "form", "fill", "w-4", "w4", "1099", "i-9", "i9",
            "property", "address", "real estate", "research",
            "sign", "signature", "docusign", "document", "contract",
            "analyze", "status", "check", "database", "store", "save",
            "scrape", "data", "information"
        ]
        text_lower = conversation_text.lower()
        
        # Count keyword matches
        keyword_matches = sum(1 for keyword in tool_keywords if keyword in text_lower)
        
        # Call tools if we have multiple keyword matches or specific high-value keywords
        high_value_keywords = ["pdf", "form", "property", "docusign", "signature"]
        has_high_value = any(keyword in text_lower for keyword in high_value_keywords)
        
        return keyword_matches >= 2 or has_high_value
    
    def _handle_intelligent_tool_calling(self, conversation_text: str, tools: List[Dict[str, Any]]) -> LLMResponse:
        """Handle intelligent tool calling with proper error handling"""
        try:
            # Create a clear, structured prompt for tool selection
            tool_info = []
            for tool in tools:
                # Fix: Use correct tool structure - tools are in OpenAI format
                tool_name = tool["function"]["name"]
                tool_desc = tool["function"].get("description", "No description")
                tool_info.append("- " + tool_name + ": " + tool_desc)
            
            tool_selection_prompt = f"""
You are an AI assistant helping with email automation. Based on this conversation:

{conversation_text}

Available tools:
{chr(10).join(tool_info)}

TASK: Determine which tool to use and what parameters to provide.

ANALYSIS RULES:
1. For PDF/form requests (W-4, 1099, I-9, etc.) → use "fill_pdf_form" or "process_pdf_workflow"
2. For property information/addresses → use "scrape_property_data"
3. For document signing requests → use "send_document_for_signature"
4. For database operations → use database tools (get_client_info, store_client_info, etc.)
5. For status/health checks → use available status tools
6. For general messages → use available analysis tools

Respond with valid JSON in this EXACT format:
{{
    "tool_name": "selected_tool_name",
    "parameters": {{"param1": "value1", "param2": "value2"}},
    "reasoning": "brief explanation of why this tool was selected"
}}

If no tool is appropriate, respond with:
{{
    "tool_name": null,
    "reasoning": "explanation of why no tool is needed"
}}

IMPORTANT: Ensure all parameter values are strings or simple types, not complex objects.
"""
            
            logger.debug("Sending tool selection prompt to LLM")
            response = self.nlp_service.gemini_api.send_json_prompt(tool_selection_prompt)
            
            if not response:
                logger.warning("No response from LLM for tool selection")
                return self._fallback_response(conversation_text)
            
            # Validate response structure
            tool_name = response.get("tool_name")
            if not tool_name:
                logger.info("LLM decided no tool is needed")
                return self._fallback_response(conversation_text)
            
            parameters = response.get("parameters", {})
            reasoning = response.get("reasoning", "No reasoning provided")
            
            logger.info(f"LLM selected tool: {tool_name} with reasoning: {reasoning}")
            
            # Find the matching tool - Fix: Use correct tool structure
            selected_tool = None
            for tool in tools:
                if tool["function"]["name"] == tool_name:
                    selected_tool = tool
                    break
            
            if not selected_tool:
                logger.error(f"Selected tool '{tool_name}' not found in available tools")
                return self._fallback_response(conversation_text)
            
            # Generate a proper tool call structure
            tool_call = {
                "id": f"call_{tool_name}_{abs(hash(str(parameters))) % 10000}",
                "type": "function",
                "function": {
                    "name": tool_name,
                    "arguments": json.dumps(parameters)
                }
            }
            
            # Generate appropriate assistant message
            assistant_content = f"I'll help you with that. Let me use the {tool_name} tool to {reasoning.lower()}."
            
            return LLMResponse(
                content=assistant_content,
                tool_calls=[tool_call]
            )
            
        except Exception as e:
            logger.error(f"Intelligent tool calling failed: {e}")
            return self._fallback_response(conversation_text)
    
    def _fallback_response(self, conversation_text: str) -> LLMResponse:
        """Generate a fallback response when tool calling fails"""
        try:
            response_text = self.nlp_service.gemini_api.send_prompt(
                f"{conversation_text}\n\nPlease provide a helpful response to this email."
            )
            return LLMResponse(content=response_text)
        except Exception as e:
            logger.error(f"Even fallback response failed: {e}")
            return LLMResponse(content="Thank you for your email. I'm currently experiencing technical difficulties but will respond as soon as possible.")

# Global client instance
_llm_client_instance: Optional[LLMClient] = None

def get_llm_client() -> LLMClient:
    """Get or create the global LLM client instance"""
    global _llm_client_instance
    if _llm_client_instance is None:
        _llm_client_instance = LLMClient()
    return _llm_client_instance 
