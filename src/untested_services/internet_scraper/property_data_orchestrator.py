"""
Property Data Orchestrator - Coordinates Zillow and Perplexity scrapers
Responsibilities: Workflow coordination, missing field analysis, data merging, file operations
"""

import os
import json
import asyncio
import traceback
import sys
from typing import Dict, Any, Optional
from dotenv import load_dotenv
from datetime import datetime
from pathlib import Path

# Add the src directory to the path to import from root config
current_dir = Path(__file__).parent
src_dir = current_dir.parent.parent
sys.path.insert(0, str(src_dir))

from config import CACHE_CONFIG, FIELD_PROCESSING
from services.internet_scraper.zillow_scraper import scrape_address_data
from services.internet_scraper.property_data_scraper import create_scraper

load_dotenv()


class PropertyDataOrchestrator:
    """Property data orchestration with integrated field analysis, merging, and file operations"""
    
    def __init__(self, perplexity_api_key: str, serpapi_key: Optional[str] = None):
        if not perplexity_api_key:
            raise ValueError("Perplexity API key is required")
        
        self.perplexity_scraper = create_scraper(perplexity_api_key)
        self.serpapi_key = serpapi_key or os.getenv("SERPAPI_KEY")
        self.output_dir = CACHE_CONFIG["output_directory"]
        
        # Ensure output directory exists
        if not os.path.exists(self.output_dir):
            os.makedirs(self.output_dir)
    
    def scrape_property_complete(self, property_address: str) -> Dict[str, Any]:
        """Complete property scraping workflow with Zillow-priority merging"""
        if not property_address or not property_address.strip():
            return {"success": False, "data": None, "error": "Property address is required"}
        
        property_address = property_address.strip()
        
        try:
            print(f"🏠 Starting property data extraction for: {property_address}")
            print("=" * 60)
            
            # Step 1: Get Zillow data directly
            print("📊 Step 1/3: Extracting Zillow data...")
            zillow_data = None
            zillow_available = False
            
            if self.serpapi_key:
                try:
                    zillow_result = scrape_address_data(property_address, self.serpapi_key)
                    if zillow_result["success"]:
                        zillow_data = zillow_result["data"]
                        zillow_available = True
                        print(f"✅ Successfully extracted Zillow data with {len(self._flatten_dict(zillow_data))} total fields")
                    else:
                        print(f"❌ Zillow extraction failed: {zillow_result['error']}")
                except Exception as e:
                    print(f"❌ Zillow extraction error: {str(e)}")
            else:
                print("❌ No SERPAPI_KEY found - Zillow scraping disabled")
            
            # Step 2: Get Perplexity data directly
            print("🤖 Step 2/3: Extracting comprehensive Perplexity data...")
            perplexity_data = {}
            perplexity_available = False
            
            try:
                perplexity_result = self.perplexity_scraper.get_property_data(property_address)
                if perplexity_result["success"]:
                    # Extract the actual property data from nested response
                    perplexity_data = perplexity_result["data"].get("property_data", {})
                    perplexity_available = True
                    print(f"✅ Successfully extracted Perplexity data with {len(self._flatten_dict(perplexity_data))} total fields")
                else:
                    print(f"❌ Perplexity extraction failed: {perplexity_result['error']}")
            except Exception as e:
                print(f"❌ Perplexity extraction error: {str(e)}")
            
            # Step 3: Handle different scenarios and merge
            print("🔄 Step 3/3: Merging data with Zillow priority...")
            
            if not zillow_available and not perplexity_available:
                return {"success": False, "data": None, "error": "Both Zillow and Perplexity scrapers failed"}
            
            if not zillow_available:
                print("❌ No Zillow data found. Using Perplexity only...")
                final_data = perplexity_data
                source_method = "Perplexity-only fallback"
            elif not perplexity_available:
                print("❌ No Perplexity data found. Using Zillow only...")
                final_data = zillow_data
                source_method = "Zillow-only"
            else:
                # Both available - merge with Zillow priority
                final_data = self._merge_property_data_with_priority(zillow_data, perplexity_data)
                source_method = "Zillow-priority merged with Perplexity"
            
            print("✅ Complete property data extraction finished!")
            
            complete_data = {
                "property_address": property_address,
                "zillow_data": zillow_data,
                "perplexity_data": perplexity_data,
                "final_data": final_data,
                "source_analysis": {
                    "zillow_available": zillow_available,
                    "zillow_fields_extracted": len(self._flatten_dict(zillow_data)) if zillow_data else 0,
                    "perplexity_available": perplexity_available,
                    "perplexity_fields_extracted": len(self._flatten_dict(perplexity_data)) if perplexity_data else 0,
                    "final_fields_count": len(self._flatten_dict(final_data)),
                    "method": source_method
                }
            }
            
            return {"success": True, "data": complete_data, "error": None}
            
        except Exception as e:
            error_msg = f"Orchestration failed for {property_address}: {str(e)}\nTraceback: {traceback.format_exc()}"
            return {"success": False, "data": None, "error": error_msg}
    
    def _flatten_dict(self, d: Dict[str, Any], parent_key: str = '', sep: str = '.') -> Dict[str, Any]:
        """Flatten nested dictionary for analysis"""
        if not d or not isinstance(d, dict):
            return {}
        
        items = []
        for k, v in d.items():
            new_key = f"{parent_key}{sep}{k}" if parent_key else k
            if isinstance(v, dict):
                items.extend(self._flatten_dict(v, new_key, sep=sep).items())
            else:
                items.append((new_key, v))
        return dict(items)
    

    
    def _merge_property_data_with_priority(self, zillow_data: Dict[str, Any], perplexity_data: Dict[str, Any]) -> Dict[str, Any]:
        """Merge Zillow data with Perplexity data, with Zillow taking priority (not replaced by Perplexity)"""
        if not zillow_data and not perplexity_data:
            return {}
        
        # Work directly with flattened data since that's our final output
        flattened_zillow = self._flatten_dict(zillow_data) if zillow_data else {}
        flattened_perplexity = self._flatten_dict(perplexity_data) if perplexity_data else {}
        
        # Start with all Perplexity data as base
        merged_data = flattened_perplexity.copy()
        
        fields_from_zillow = 0
        fields_from_perplexity_only = 0
        
        # Zillow data overrides Perplexity data (Zillow priority)
        for field_path, zillow_value in flattened_zillow.items():
            if zillow_value is not None:
                merged_data[field_path] = zillow_value
                fields_from_zillow += 1
        
        # Count fields that only came from Perplexity
        for field_path, perplexity_value in flattened_perplexity.items():
            if field_path not in flattened_zillow and perplexity_value is not None:
                fields_from_perplexity_only += 1
        
        print(f"   ✅ Merged: {fields_from_zillow} fields from Zillow, {fields_from_perplexity_only} additional from Perplexity")
        
        # Filter out None values - only return fields with actual data
        return {key: value for key, value in merged_data.items() if value is not None}
    
    def save_complete_data(self, property_address: str, complete_data: Dict[str, Any]) -> Dict[str, Any]:
        """Save complete property data as flattened JSON"""
        if not complete_data:
            return {"success": False, "files_created": [], "error": "No data to save"}
        
        try:
            # Extract data and create filename
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            sanitized_address = self._sanitize_filename(property_address)
            flattened_filename = f"{self.output_dir}/orchestrated_flat_{sanitized_address}_{timestamp}.json"
            
            # Extract final data
            final_data = complete_data.get("final_data", {})
            
            # Create flattened output structure with only property data
            flattened_data = {
                "property_address": property_address,
                "generated_on": datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                "scraping_method": "Zillow-First Orchestrated Scraping"
            }
            
            # Add flattened property data
            if final_data:
                flattened_property_data = self._flatten_dict(final_data)
                flattened_data.update(flattened_property_data)
            
            # Note: Removed analysis.* and missing_fields.* metadata from final output
            
            # Write to file
            with open(flattened_filename, "w") as f:
                json.dump(flattened_data, f, indent=2)
            
            return {
                "success": True,
                "files_created": [flattened_filename],
                "error": None,
                "flattened_file": flattened_filename
            }
            
        except Exception as e:
            error_msg = f"Error saving complete data: {str(e)}\nTraceback: {traceback.format_exc()}"
            return {"success": False, "files_created": [], "error": error_msg}
    
    def _sanitize_filename(self, address: str) -> str:
        """Sanitize address for filename use"""
        if not address:
            return "unknown"
        sanitized = str(address)
        for char in FIELD_PROCESSING["invalid_filename_chars"]:
            sanitized = sanitized.replace(char, '')
        return sanitized.replace(' ', '_').replace(',', '').replace('.', '').lower()


def create_orchestrator(perplexity_api_key: Optional[str] = None, 
                       serpapi_key: Optional[str] = None) -> Optional[PropertyDataOrchestrator]:
    """Factory function to create property orchestrator"""
    if not perplexity_api_key:
        perplexity_api_key = os.getenv("PERPLEXITY_API_KEY")
    
    if not perplexity_api_key:
        return None
    
    try:
        return PropertyDataOrchestrator(perplexity_api_key, serpapi_key)
    except Exception:
        return None


async def main():
    """Main function to run the property data orchestrator"""
    orchestrator = create_orchestrator()
    if not orchestrator:
        print("❌ Failed to create orchestrator. Check PERPLEXITY_API_KEY in .env file")
        return
    
    if not orchestrator.serpapi_key:
        print("⚠️  SERPAPI_KEY not found in environment variables.")
        print("   Zillow scraping will be disabled. Using Perplexity only.")
    
    print("🏠 PROPERTY DATA ORCHESTRATOR")
    print("   Zillow-priority merging with comprehensive Perplexity data")
    print("=" * 60)
    
    while True:
        property_address = input("\nEnter a property address (or 'quit' to exit): ").strip()
        
        if property_address.lower() in ['quit', 'exit', 'q']:
            print("👋 Goodbye!")
            break
        
        if not property_address:
            print("❌ Please enter a valid property address.")
            continue
        
        # Get complete property data
        result = orchestrator.scrape_property_complete(property_address)
        
        if result["success"]:
            complete_data = result["data"]
            
            # Save results
            save_results = orchestrator.save_complete_data(property_address, complete_data)
            
            if save_results["success"]:
                print("\n🎉 SUCCESS! Complete property data extraction finished:")
                print(f"📋 Flattened file: {save_results.get('flattened_file', 'Not saved')}")
            else:
                print(f"❌ Error saving data: {save_results.get('error', 'Unknown error')}")
        else:
            print(f"❌ Error processing property: {result['error']}")
        
        # Ask if user wants to continue
        continue_search = input("\nWould you like to search for another property? (y/n): ").strip().lower()
        if continue_search not in ['y', 'yes']:
            print("👋 Goodbye!")
            break


if __name__ == "__main__":
    asyncio.run(main()) 