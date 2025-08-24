"""FastMCP server exposing all service tools."""

import sys
import asyncio
import logging
import importlib
from pathlib import Path
from typing import Dict, Any, List

from fastmcp import FastMCP, Client

# Set up logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


def discover_services(services_dir: Path) -> Dict[str, Any]:
    """
    Discover and load FastMCP services from the services directory.
    
    Args:
        services_dir: Path to the services directory
        
    Returns:
        Dictionary mapping service names to FastMCP instances
    """
    services = {}
    
    if not services_dir.exists():
        logger.warning(f"Services directory does not exist: {services_dir}")
        return services
    
    # Ensure services directory is in Python path
    if str(services_dir.parent) not in sys.path:
        sys.path.append(str(services_dir.parent))
    
    for item in services_dir.iterdir():
        if item.is_dir() and not item.name.startswith('.') and item.name != '__pycache__':
            # Check if it has the required files
            init_file = item / "__init__.py"
            mcp_file = item / "mcp_interface.py"
            
            if init_file.exists() and mcp_file.exists():
                service_name = item.name
                try:
                    # Import the service module
                    module_path = f"services.{service_name}"
                    service_module = importlib.import_module(module_path)
                    
                    # Get the MCP instance
                    if hasattr(service_module, 'mcp'):
                        mcp_instance = service_module.mcp
                        services[service_name] = mcp_instance
                        
                except Exception as e:
                    logger.warning(f"⚠️ Failed to load service {service_name}: {e}")
                    continue
    
    logger.info(f"📦 Discovered {len(services)} services: {list(services.keys())}")
    return services


async def log_service_tools(service_name: str, mcp_instance: FastMCP) -> List[str]:
    """
    Log the tools available in a service using FastMCP client.
    
    Args:
        service_name: Name of the service
        mcp_instance: FastMCP server instance
        
    Returns:
        List of tool names found in the service
    """
    try:
        # Create an in-memory client to inspect the service tools
        # Following the FastMCP documentation pattern for in-memory transport
        client = Client(mcp_instance)
        
        async with client:
            # List all tools in this service
            tools = await client.list_tools()
            tool_names = [tool.name for tool in tools]
            
            if tool_names:
                logger.info(f"🔧 Service '{service_name}' provides {len(tool_names)} tools: {tool_names}")
            else:
                logger.info(f"🔧 Service '{service_name}' provides no tools")
                
            return tool_names
            
    except Exception as e:
        logger.warning(f"⚠️ Could not enumerate tools for service '{service_name}': {e}")
        return []


async def create_server() -> FastMCP:
    """Create and return the FastMCP server with imported services."""
    try:
        # Create the main FastMCP server
        server = FastMCP(name="Estate Parrot Tools")
        
        # Discover services from the services directory
        current_dir = Path(__file__).parent
        services_dir = current_dir / "services"  # Fixed path - removed extra "src"
        services = discover_services(services_dir)
        
        # Import each discovered service with detailed tool logging
        imported_count = 0
        total_tools = 0
        all_tool_names = []
        
        for service_name, mcp_instance in services.items():
            try:
                # Log tools in this service before importing
                tool_names = await log_service_tools(service_name, mcp_instance)
                
                # Import the service into the main server
                await server.import_server(service_name, mcp_instance)
                imported_count += 1
                total_tools += len(tool_names)
                all_tool_names.extend([f"{service_name}_{tool}" for tool in tool_names])
                
                logger.info(f"✅ Successfully imported service '{service_name}' with {len(tool_names)} tools")
                
            except Exception as e:
                logger.error(f"❌ Failed to import service {service_name}: {e}")
                continue
        
        # Log final summary
        logger.info(f"🎉 FastMCP server ready! Imported {imported_count} services with {total_tools} total tools.")
        logger.info(f"🛠️ All available tools: {all_tool_names}")
        
        # Optionally, verify the final server has all expected tools
        try:
            final_client = Client(server)
            async with final_client:
                final_tools = await final_client.list_tools()
                final_tool_names = [tool.name for tool in final_tools]
                logger.info(f"🔍 Server verification: {len(final_tool_names)} tools accessible: {final_tool_names}")
        except Exception as e:
            logger.warning(f"⚠️ Could not verify final server tools: {e}")
        
        return server
        
    except Exception as e:
        logger.error(f"❌ Failed to create FastMCP server: {e}")
        raise


def main():
    """Main function to create and run the server."""
    try:
        # Create server with async setup
        server = asyncio.run(create_server())
        
        # Run the server (this will handle MCP protocol communication)
        server.run()
        
    except KeyboardInterrupt:
        logger.info("🛑 Server stopped by user")
    except Exception as e:
        logger.error(f"❌ Server error: {e}")
        raise


if __name__ == "__main__":
    main()

