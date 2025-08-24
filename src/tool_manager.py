"""
Tool Management System with FastMCP

Dynamically discovers services from the services directory and provides
unified tool execution through FastMCP instances.
"""

import importlib
import logging
from pathlib import Path
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

class FastMCPToolManager:
    """Manages tools through FastMCP service instances"""
    
    def __init__(self, services_dir: Optional[str] = None):
        """
        Initialize tool manager
        
        Args:
            services_dir: Path to services directory (defaults to current file's parent + "services")
        """
        if services_dir is None:
            current_dir = Path(__file__).parent
            self.services_dir = current_dir / "services"
        else:
            self.services_dir = Path(services_dir)
        
        self.service_instances: Dict[str, Any] = {}
        self.tool_registry: Dict[str, str] = {}  # tool_name -> service_name mapping
        
        logger.info(f"FastMCP tool manager initialized for: {self.services_dir}")
    
    def discover_and_load_services(self) -> List[str]:
        """
        Discover and load all services in the services directory
        
        Returns:
            List of successfully loaded service names
        """
        loaded_services: List[str] = []
        
        if not self.services_dir.exists():
            logger.warning(f"Services directory does not exist: {self.services_dir}")
            return loaded_services
        
        for item in self.services_dir.iterdir():
            if item.is_dir() and not item.name.startswith('.') and item.name != '__pycache__':
                # Check if it has the required files
                init_file = item / "__init__.py"
                mcp_file = item / "mcp_interface.py"
                
                if init_file.exists() and mcp_file.exists():
                    service_name = item.name
                    if self._load_service(service_name):
                        loaded_services.append(service_name)
                else:
                    logger.warning(f"Skipping {item.name}: missing required files (__init__.py or mcp_interface.py)")
        
        logger.info(f"Loaded {len(loaded_services)} services: {loaded_services}")
        return loaded_services
    
    def _load_service(self, service_name: str) -> bool:
        """
        Load a specific service by name
        
        Args:
            service_name: Name of the service to load
            
        Returns:
            True if successfully loaded, False otherwise
        """
        try:
            # Import the service module
            module_path = f"services.{service_name}"
            service_module = importlib.import_module(module_path)
            
            # Get the MCP instance
            if hasattr(service_module, 'mcp'):
                mcp_instance = service_module.mcp
                self.service_instances[service_name] = mcp_instance
                
                # Register tools from this service
                self._register_service_tools(service_name, mcp_instance)
                
                logger.info(f"Successfully loaded service: {service_name}")
                return True
            else:
                logger.error(f"Service {service_name} does not expose 'mcp' attribute")
                return False
                
        except Exception as e:
            logger.error(f"Failed to load service {service_name}: {e}")
            return False
    
    def _register_service_tools(self, service_name: str, mcp_instance: Any) -> None:
        """
        Register tools from an MCP instance
        
        Args:
            service_name: Name of the service
            mcp_instance: The FastMCP instance
        """
        try:
            # Get tools from the MCP instance
            if hasattr(mcp_instance, '_tool_manager') and hasattr(mcp_instance._tool_manager, '_tools'):
                tools_dict = mcp_instance._tool_manager._tools
                
                for tool_name in tools_dict.keys():
                    self.tool_registry[tool_name] = service_name
                    logger.debug(f"Registered tool: {tool_name} from {service_name}")
                
                logger.info(f"Registered {len(tools_dict)} tools from {service_name}")
            else:
                logger.warning(f"Could not find tools in {service_name} MCP instance")
                
        except Exception as e:
            logger.error(f"Failed to register tools from {service_name}: {e}")
    
    def get_all_tools(self) -> List[Dict[str, Any]]:
        """
        Get all tools from all loaded services in OpenAI function format
        
        Returns:
            List of tool definitions
        """
        tools = []
        
        for service_name, mcp_instance in self.service_instances.items():
            try:
                if hasattr(mcp_instance, '_tool_manager') and hasattr(mcp_instance._tool_manager, '_tools'):
                    tools_dict = mcp_instance._tool_manager._tools
                    
                    for tool_name, tool_obj in tools_dict.items():
                        # Extract tool information for OpenAI format
                        description = self._extract_tool_description(tool_obj, tool_name, service_name)
                        
                        # Get parameter schema from the tool object
                        schema = self._extract_tool_schema(tool_obj)
                        
                        tools.append({
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "description": description,
                                "parameters": schema
                            }
                        })
            except Exception as e:
                logger.error(f"Error extracting tools from {service_name}: {e}")
        
        return tools
    
    def _extract_tool_description(self, tool_obj: Any, tool_name: str, service_name: str) -> str:
        """Extract description from tool object, checking both description attribute and function docstring"""
        # First try to get explicit description
        if hasattr(tool_obj, 'description') and tool_obj.description:
            return tool_obj.description
        
        # Then try to get docstring from the underlying function
        if hasattr(tool_obj, 'fn') and hasattr(tool_obj.fn, '__doc__') and tool_obj.fn.__doc__:
            return tool_obj.fn.__doc__.strip()
        
        # Fall back to generic description
        return f"Tool {tool_name} from {service_name}"
    
    def _extract_tool_schema(self, tool_obj: Any) -> Dict[str, Any]:
        """Extract parameter schema from a tool object"""
        try:
            # Try to get schema from tool object
            if hasattr(tool_obj, 'input_schema'):
                return tool_obj.input_schema
            elif hasattr(tool_obj, 'fn') and hasattr(tool_obj.fn, '__annotations__'):
                # Generate schema from function annotations
                return self._generate_schema_from_annotations(tool_obj.fn)
            else:
                # Default empty schema
                return {
                    "type": "object",
                    "properties": {},
                    "required": []
                }
        except Exception as e:
            logger.warning(f"Could not extract schema from tool: {e}")
            return {
                "type": "object",
                "properties": {},
                "required": []
            }
    
    def _generate_schema_from_annotations(self, func) -> Dict[str, Any]:
        """Generate JSON schema from function annotations"""
        import inspect
        
        properties = {}
        required = []
        
        try:
            signature = inspect.signature(func)
            for param_name, param in signature.parameters.items():
                if param_name == 'self':
                    continue
                
                param_schema = {"type": "string", "description": f"Parameter {param_name}"}
                
                # Determine type from annotation
                if param.annotation != inspect.Parameter.empty:
                    if param.annotation is str:
                        param_schema["type"] = "string"
                    elif param.annotation is int:
                        param_schema["type"] = "integer"
                    elif param.annotation is float:
                        param_schema["type"] = "number"
                    elif param.annotation is bool:
                        param_schema["type"] = "boolean"
                    elif str(param.annotation).startswith('Dict'):
                        param_schema["type"] = "object"
                    elif str(param.annotation).startswith('List'):
                        param_schema["type"] = "array"
                
                # Check if parameter is required
                if param.default == inspect.Parameter.empty:
                    required.append(param_name)
                
                properties[param_name] = param_schema
        except Exception as e:
            logger.warning(f"Error generating schema from annotations: {e}")
        
        return {
            "type": "object",
            "properties": properties,
            "required": required
        }
    
    def get_tools_summary(self) -> str:
        """
        Get a formatted summary of all available tools for use in system prompts
        
        Returns:
            Formatted string describing all tools
        """
        if not self.service_instances:
            return "No tools available"
        
        summary_lines = []
        
        for service_name, mcp_instance in self.service_instances.items():
            try:
                if hasattr(mcp_instance, '_tool_manager') and hasattr(mcp_instance._tool_manager, '_tools'):
                    tools_dict = mcp_instance._tool_manager._tools
                    
                    if tools_dict:
                        summary_lines.append(f"\n**{service_name.replace('_', ' ').title()} Service:**")
                        
                        for tool_name, tool_obj in tools_dict.items():
                            description = self._extract_tool_description(tool_obj, tool_name, service_name)
                            summary_lines.append(f"- **{tool_name}**: {description}")
            except Exception as e:
                logger.error(f"Error creating summary for {service_name}: {e}")

        
        return '\n'.join(summary_lines) if summary_lines else "No tools available"
    
    def execute_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """
        Execute a tool by calling the appropriate FastMCP service
        
        Args:
            tool_name: Name of the tool to execute
            arguments: Arguments to pass to the tool
            
        Returns:
            Tool execution result
        """
        if tool_name not in self.tool_registry:
            return {"error": f"Unknown tool: {tool_name}"}
        
        service_name = self.tool_registry[tool_name]
        mcp_instance = self.service_instances.get(service_name)
        
        if not mcp_instance:
            return {"error": f"Service {service_name} not available"}
        
        try:
            # Get the tool from the MCP instance
            if hasattr(mcp_instance, '_tool_manager') and hasattr(mcp_instance._tool_manager, '_tools'):
                tools_dict = mcp_instance._tool_manager._tools
                
                if tool_name in tools_dict:
                    tool_obj = tools_dict[tool_name]
                    
                    # Execute the tool function
                    if hasattr(tool_obj, 'fn'):
                        result = tool_obj.fn(**arguments)
                    elif hasattr(tool_obj, 'run'):
                        result = tool_obj.run(**arguments)
                    else:
                        return {"error": f"Tool {tool_name} has no executable function"}
                    
                    # Ensure result is in the expected format
                    if isinstance(result, dict):
                        return result
                    else:
                        return {"result": result}
                else:
                    return {"error": f"Tool {tool_name} not found in service {service_name}"}
            else:
                return {"error": f"Service {service_name} has no tools"}
                
        except Exception as e:
            logger.error(f"Tool execution failed for {tool_name}: {e}")
            return {"error": str(e)}


# Global tool manager instance
_tool_manager: Optional[FastMCPToolManager] = None

def get_tool_manager() -> FastMCPToolManager:
    """Get or create the global tool manager instance"""
    global _tool_manager
    if _tool_manager is None:
        _tool_manager = FastMCPToolManager()
        _tool_manager.discover_and_load_services()
    return _tool_manager

# Public API functions
def get_all_tools() -> List[Dict[str, Any]]:
    """Get all available tools from all services"""
    return get_tool_manager().get_all_tools()

def get_tools_summary() -> str:
    """Get a formatted summary of all available tools"""
    return get_tool_manager().get_tools_summary()

def execute_tool(tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Execute a tool by name with given arguments"""
    return get_tool_manager().execute_tool(tool_name, arguments) 
