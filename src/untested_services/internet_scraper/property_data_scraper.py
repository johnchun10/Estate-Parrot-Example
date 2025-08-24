"""
Property Data Scraper - Perplexity API integration for property data extraction
Responsibilities: API communication, response merging, file operations
"""

import os
import requests
import json
import re
from typing import Dict, Any, Optional, List
from dotenv import load_dotenv
from datetime import datetime
from pathlib import Path

# Add the src directory to the path to import from root config
current_dir = Path(__file__).parent
src_dir = current_dir.parent.parent
import sys
sys.path.insert(0, str(src_dir))

from config import PERPLEXITY_API_CONFIG, CACHE_CONFIG, FIELD_PROCESSING

load_dotenv()


class PerplexityPropertyScraper:
    """Property scraper with integrated API communication and file operations"""
    
    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("API key is required")
        
        self.api_key = api_key
        self.config = PERPLEXITY_API_CONFIG
        self.output_dir = CACHE_CONFIG["output_directory"]
        self.headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        
        # Ensure output directory exists
        os.makedirs(str(self.output_dir), exist_ok=True)
        
        print("🔧 Perplexity Scraper initialized")
        print(f"   API Key: {api_key[:8]}...{api_key[-4:] if len(api_key) > 12 else 'short'}")
        print(f"   Base URL: {self.config['base_url']}")
        print(f"   Model: {self.config['model']}")

    def get_property_data(self, property_address: str) -> Dict[str, Any]:
        """Get comprehensive property data with multiple targeted API calls for maximum coverage"""
        print(f"🏠 Starting comprehensive property data extraction for: {property_address}")
        
        all_responses = []
        search_descriptions = [
            "Zillow property listing with ALL details, photos, features, and market data",
            "Property description, interior features, room details, appliances, and finishes", 
            "Tax records, ownership, legal details, permits, and neighborhood information",
            "Comparable sales, market trends, school data, and environmental information",
            "Utilities, HOA details, community features, and transportation access"
        ]
        
        # Make 5 targeted searches for maximum data coverage
        for search_num in range(1, 6):
            print(f"   🔍 Search {search_num}/5: {search_descriptions[search_num-1]}")
            
            prompt = self._create_search_prompt(property_address, search_num)
            response = self._make_api_request(prompt, search_num)
            
            if response["success"] and response["data"]:
                all_responses.append(response["data"])
                print(f"      ✅ Search {search_num} completed successfully")
            else:
                print(f"      ❌ Search {search_num} failed: {response.get('error', 'Unknown error')}")
        
        if not all_responses:
            return {"success": False, "data": None, "error": "All searches failed"}
        
        # Merge all responses into comprehensive property data
        merged_data = self._merge_responses(all_responses)
        
        print(f"✅ Comprehensive extraction completed with {len(all_responses)} successful searches")
        return {"success": True, "data": {"property_data": merged_data}, "error": None}

    def _merge_responses(self, responses: List[Dict[str, Any]]) -> Dict[str, Any]:
        """Merge multiple API responses into comprehensive property data"""
        merged = {}
        
        for response in responses:
            if isinstance(response, dict):
                self._deep_merge(merged, response)
        
        return merged

    def _deep_merge(self, base_dict: Dict[str, Any], update_dict: Dict[str, Any]) -> None:
        """Deep merge update_dict into base_dict, preferring non-null values"""
        for key, value in update_dict.items():
            if key in base_dict:
                if isinstance(base_dict[key], dict) and isinstance(value, dict):
                    self._deep_merge(base_dict[key], value)
                elif base_dict[key] is None and value is not None:
                    base_dict[key] = value
            else:
                base_dict[key] = value
   
    def _create_search_prompt(self, property_address: str, search_num: int) -> str:
        """Create a detailed search prompt for property data"""
        focus_areas = {
            1: "ZILLOW DEEP DIVE: Extract EVERY detail from Zillow listing including Zestimate ranges, price history, photos count, virtual tours, agent details, listing status, days on market, property description, and all visible features.",
            2: "INTERIOR & FEATURES: Find detailed room descriptions, kitchen details (cabinets, countertops, appliances), bathroom features, flooring types, interior finishes, window types, door styles, recent renovations, and move-in condition.",
            3: "OWNERSHIP & LEGAL: Search tax assessor records for owner details, deed information, legal description, parcel data, zoning, permits, liens, and official property records.",
            4: "MARKET & COMPARABLES: Find recent sales nearby, similar properties for sale, neighborhood median prices, market trends, appreciation rates, rental estimates, and investment metrics.",
            5: "COMMUNITY & INFRASTRUCTURE: Research utilities (specific providers), internet/cable options, HOA details, school ratings, transportation scores, environmental risks, and neighborhood amenities."
        }
        
        specific_focus = focus_areas.get(search_num, focus_areas[1])
        
        return f"""Find MAXIMUM comprehensive property information for {property_address}. {specific_focus}

🎯 AGGRESSIVE DATA EXTRACTION STRATEGY:
NEVER RETURN NULL - If primary source lacks data, check secondary sources immediately!

PRIMARY SOURCES (use ALL simultaneously):
1. ZILLOW.COM - Search: "{property_address} site:zillow.com" 
   - Get COMPLETE listing with ALL details, photos, features, history
   - Extract property description word-for-word
   - Get exact room counts, appliance lists, renovation details
   - Extract ALL price history, market data, agent contact info
   - Get neighborhood scores, school ratings, comparable sales

2. REDFIN.COM - Search: "{property_address} site:redfin.com"
   - Get detailed property features, room descriptions
   - Extract listing photos, virtual tour links
   - Get market insights, price estimates, comparable sales

3. REALTOR.COM - Search: "{property_address} site:realtor.com"
   - Get MLS details, property features, room descriptions
   - Extract detailed listing information, photos

4. COUNTY/TAX RECORDS - Search: "{property_address} property tax assessor records"
   - Get owner information, deed details, tax amounts
   - Extract legal descriptions, zoning, permits

BACKUP SOURCES (if primary sources incomplete):
- Apartments.com, Rent.com - For rental estimates
- GreatSchools.org - For detailed school information  
- FloodMap.org - For flood zone details
- Utility company websites - For service providers
- City/county websites - For permits, zoning details

🚨 CRITICAL EXTRACTION RULES:
1. NEVER leave fields null if ANY source has data
2. Extract EXACT text from property descriptions
3. Get SPECIFIC details: "granite countertops" not just "updated kitchen"
4. Find ACTUAL numbers: "$2,450/month taxes" not "high taxes"
5. Get REAL names: "John Smith" not "property owner"
6. Extract PRECISE dates: "2023-03-15" not "recently"
7. Find SPECIFIC features: "stainless steel appliances, hardwood floors" not "nice features"

SEARCH MULTIPLE VARIATIONS:
- "{property_address}"
- "{property_address} for sale"
- "{property_address} sold"
- "{property_address} property details"
- "{property_address} MLS"

IMPORTANT: Return ONLY a valid JSON object with the following comprehensive structure. Do not include any explanatory text before or after the JSON:

{self._get_json_structure(property_address)}"""

    def _get_json_structure(self, property_address: str) -> str:
        """Get the JSON structure template for the prompt"""
        return f"""{{
  "basic_info": {{
    "property_address": "STANDARDIZED_ADDRESS_IN_USPS_FORMAT",
    "parcel_id": "actual_value_if_found_or_null",
    "zpid": "actual_value_if_found_or_null",
    "property_type": "actual_value_if_found_or_null",
    "bedrooms": "actual_value_if_found_or_null",
    "bathrooms": "actual_value_if_found_or_null",
    "full_bathrooms": "actual_value_if_found_or_null",
    "half_bathrooms": "actual_value_if_found_or_null",
    "square_footage": "actual_value_if_found_or_null",
    "living_area": "actual_value_if_found_or_null",
    "total_interior_livable_area": "actual_value_if_found_or_null",
    "lot_size": "actual_value_if_found_or_null",
    "lot_size_acres": "actual_value_if_found_or_null",
    "lot_dimensions": "actual_value_if_found_or_null",
    "year_built": "actual_value_if_found_or_null",
    "stories": "actual_value_if_found_or_null",
    "property_status": "actual_value_if_found_or_null",
    "listing_status": "actual_value_if_found_or_null",
    "occupancy_status": "actual_value_if_found_or_null"
  }},
  "ownership_legal": {{
    "owner_name": "actual_value_if_found_or_null",
    "owner_address": "actual_value_if_found_or_null",
    "deed_date": "actual_value_if_found_or_null",
    "zoning": "actual_value_if_found_or_null",
    "legal_description": "actual_value_if_found_or_null"
  }},
  "market_financial": {{
    "current_price": "actual_value_if_found_or_null",
    "list_price": "actual_value_if_found_or_null",
    "original_list_price": "actual_value_if_found_or_null",
    "assessed_value": "actual_value_if_found_or_null",
    "zestimate": "actual_value_if_found_or_null",
    "zestimate_low": "actual_value_if_found_or_null",
    "zestimate_high": "actual_value_if_found_or_null",
    "rent_zestimate": "actual_value_if_found_or_null",
    "price_change": "actual_value_if_found_or_null",
    "price_change_amount": "actual_value_if_found_or_null",
    "price_change_date": "actual_value_if_found_or_null",
    "annual_tax_amount": "actual_value_if_found_or_null",
    "monthly_tax_amount": "actual_value_if_found_or_null",
    "tax_assessment_year": "actual_value_if_found_or_null",
    "last_sale_date": "actual_value_if_found_or_null",
    "last_sale_price": "actual_value_if_found_or_null",
    "previous_sale_date": "actual_value_if_found_or_null",
    "previous_sale_price": "actual_value_if_found_or_null",
    "days_on_market": "actual_value_if_found_or_null",
    "days_on_zillow": "actual_value_if_found_or_null",
    "price_per_sqft": "actual_value_if_found_or_null",
    "list_price_per_sqft": "actual_value_if_found_or_null",
    "sold_price_per_sqft": "actual_value_if_found_or_null",
    "market_value": "actual_value_if_found_or_null",
    "home_value_index": "actual_value_if_found_or_null",
    "appreciation_rate": "actual_value_if_found_or_null",
    "price_history": "actual_value_if_found_or_null"
  }},
  "structural_features": {{
    "construction_materials": "actual_value_if_found_or_null",
    "architectural_style": "actual_value_if_found_or_null",
    "roof_type": "actual_value_if_found_or_null",
    "foundation_details": "actual_value_if_found_or_null",
    "garage_spaces": "actual_value_if_found_or_null",
    "parking_features": "actual_value_if_found_or_null",
    "basement": "actual_value_if_found_or_null",
    "attic": "actual_value_if_found_or_null",
    "fireplace": "actual_value_if_found_or_null",
    "fireplace_count": "actual_value_if_found_or_null",
    "pool": "actual_value_if_found_or_null",
    "lot_features": "actual_value_if_found_or_null"
  }},
  "interior_features": {{
    "flooring": "actual_value_if_found_or_null",
    "appliances": "actual_value_if_found_or_null",
    "laundry_features": "actual_value_if_found_or_null",
    "window_features": "actual_value_if_found_or_null",
    "door_features": "actual_value_if_found_or_null",
    "kitchen_features": "actual_value_if_found_or_null",
    "bathroom_features": "actual_value_if_found_or_null",
    "rooms_breakdown": "actual_value_if_found_or_null"
  }},
  "exterior_features": {{
    "exterior_features": "actual_value_if_found_or_null",
    "patio_porch_features": "actual_value_if_found_or_null",
    "fence": "actual_value_if_found_or_null",
    "deck": "actual_value_if_found_or_null",
    "landscaping": "actual_value_if_found_or_null",
    "view": "actual_value_if_found_or_null",
    "exterior_construction": "actual_value_if_found_or_null"
  }},
  "utilities_systems": {{
    "utilities": "actual_value_if_found_or_null",
    "heating": "actual_value_if_found_or_null",
    "cooling": "actual_value_if_found_or_null",
    "water_source": "actual_value_if_found_or_null",
    "sewer": "actual_value_if_found_or_null",
    "electric": "actual_value_if_found_or_null",
    "gas": "actual_value_if_found_or_null",
    "security_features": "actual_value_if_found_or_null",
    "internet_cable": "actual_value_if_found_or_null"
  }},
  "green_energy": {{
    "green_energy_efficient": "actual_value_if_found_or_null",
    "green_energy_generation": "actual_value_if_found_or_null",
    "solar_panels": "actual_value_if_found_or_null",
    "green_building_verification": "actual_value_if_found_or_null",
    "energy_efficiency_rating": "actual_value_if_found_or_null"
  }},
  "community_hoa": {{
    "hoa_fee": "actual_value_if_found_or_null",
    "hoa_name": "actual_value_if_found_or_null",
    "hoa_amenities": "actual_value_if_found_or_null",
    "community_features": "actual_value_if_found_or_null",
    "is_senior_community": "actual_value_if_found_or_null",
    "subdivision_name": "actual_value_if_found_or_null",
    "building_name": "actual_value_if_found_or_null"
  }},
  "location_neighborhood": {{
    "latitude": "actual_value_if_found_or_null",
    "longitude": "actual_value_if_found_or_null",
    "neighborhood": "actual_value_if_found_or_null",
    "school_district": "actual_value_if_found_or_null",
    "elementary_school": "actual_value_if_found_or_null",
    "middle_school": "actual_value_if_found_or_null",
    "high_school": "actual_value_if_found_or_null",
    "nearby_amenities": "actual_value_if_found_or_null",
    "walkability_score": "actual_value_if_found_or_null",
    "crime_rating": "actual_value_if_found_or_null"
  }},
  "additional_info": {{
    "listing_agent_name": "actual_value_if_found_or_null",
    "listing_agent_phone": "actual_value_if_found_or_null",
    "listing_brokerage": "actual_value_if_found_or_null",
    "mls_number": "actual_value_if_found_or_null",
    "permit_info": "actual_value_if_found_or_null",
    "insurance_info": "actual_value_if_found_or_null",
    "flood_zone": "actual_value_if_found_or_null",
    "special_assessments": "actual_value_if_found_or_null"
  }},
  "environmental_safety": {{
    "natural_disaster_risks": "actual_value_if_found_or_null",
    "earthquake_zone": "actual_value_if_found_or_null",
    "flood_risk": "actual_value_if_found_or_null",
    "fire_risk": "actual_value_if_found_or_null",
    "environmental_hazards": "actual_value_if_found_or_null",
    "soil_conditions": "actual_value_if_found_or_null",
    "radon_levels": "actual_value_if_found_or_null",
    "lead_paint": "actual_value_if_found_or_null",
    "asbestos": "actual_value_if_found_or_null"
  }},
  "investment_metrics": {{
    "estimated_rental_income": "actual_value_if_found_or_null",
    "cap_rate": "actual_value_if_found_or_null",
    "property_appreciation_rate": "actual_value_if_found_or_null",
    "comparable_sales": "actual_value_if_found_or_null",
    "rental_restrictions": "actual_value_if_found_or_null",
    "cash_flow_potential": "actual_value_if_found_or_null",
    "property_tax_breakdown": "actual_value_if_found_or_null"
  }},
  "transportation_access": {{
    "public_transportation": "actual_value_if_found_or_null",
    "nearest_metro_station": "actual_value_if_found_or_null",
    "commute_to_downtown": "actual_value_if_found_or_null",
    "bike_score": "actual_value_if_found_or_null",
    "transit_score": "actual_value_if_found_or_null",
    "major_highways_access": "actual_value_if_found_or_null",
    "airport_distance": "actual_value_if_found_or_null"
  }},
  "technology_features": {{
    "smart_home_features": "actual_value_if_found_or_null",
    "home_automation": "actual_value_if_found_or_null",
    "high_speed_internet": "actual_value_if_found_or_null",
    "cable_providers": "actual_value_if_found_or_null",
    "cell_coverage": "actual_value_if_found_or_null",
    "security_system": "actual_value_if_found_or_null"
  }},
  "property_condition": {{
    "overall_condition": "actual_value_if_found_or_null",
    "recent_renovations": "actual_value_if_found_or_null",
    "renovation_year": "actual_value_if_found_or_null",
    "inspection_issues": "actual_value_if_found_or_null",
    "maintenance_needed": "actual_value_if_found_or_null",
    "roof_condition": "actual_value_if_found_or_null",
    "hvac_age": "actual_value_if_found_or_null",
    "plumbing_age": "actual_value_if_found_or_null",
    "electrical_age": "actual_value_if_found_or_null"
  }},
  "accessibility_features": {{
    "ada_compliant": "actual_value_if_found_or_null",
    "wheelchair_accessible": "actual_value_if_found_or_null",
    "accessibility_features": "actual_value_if_found_or_null",
    "ramps": "actual_value_if_found_or_null",
    "wide_doorways": "actual_value_if_found_or_null"
  }},
  "zillow_specific": {{
    "zillow_url": "actual_value_if_found_or_null",
    "zpid": "actual_value_if_found_or_null",
    "property_description": "actual_value_if_found_or_null",
    "listing_remarks": "actual_value_if_found_or_null",
    "photos_count": "actual_value_if_found_or_null",
    "virtual_tour_available": "actual_value_if_found_or_null",
    "street_view_available": "actual_value_if_found_or_null",
    "zillow_views": "actual_value_if_found_or_null",
    "zillow_saves": "actual_value_if_found_or_null",
    "listing_provider": "actual_value_if_found_or_null",
    "listing_office": "actual_value_if_found_or_null",
    "showing_contact_info": "actual_value_if_found_or_null",
    "next_open_house": "actual_value_if_found_or_null",
    "tour_availability": "actual_value_if_found_or_null"
  }},
  "comparable_properties": {{
    "recently_sold_nearby": "actual_value_if_found_or_null",
    "similar_homes_for_sale": "actual_value_if_found_or_null",
    "neighborhood_median_price": "actual_value_if_found_or_null",
    "price_per_sqft_comparison": "actual_value_if_found_or_null",
    "market_appreciation": "actual_value_if_found_or_null",
    "time_on_market_comparison": "actual_value_if_found_or_null"
  }},
  "detailed_features": {{
    "kitchen_description": "actual_value_if_found_or_null",
    "bathroom_description": "actual_value_if_found_or_null",
    "master_bedroom_features": "actual_value_if_found_or_null",
    "basement_description": "actual_value_if_found_or_null",
    "attic_description": "actual_value_if_found_or_null",
    "garage_description": "actual_value_if_found_or_null",
    "outdoor_space_description": "actual_value_if_found_or_null",
    "special_features": "actual_value_if_found_or_null",
    "recent_updates": "actual_value_if_found_or_null",
    "move_in_ready": "actual_value_if_found_or_null"
  }}
}}

CRITICAL: For the "property_address" field, standardize the address "{property_address}" to proper USPS format with these requirements:
- Street number and street name in UPPERCASE
- Street type abbreviated (ST, AVE, BLVD, etc.) in UPPERCASE  
- City name in UPPERCASE on a separate line
- State as 2-letter abbreviation in UPPERCASE
- Include ZIP+4 code if available (format: 12345-6789)
- Format example: "1207 E 53RD ST\\nCHICAGO IL 60615-4507"

If the address is not specific enough to standardize completely, use null instead. If you can find missing components (city, state, ZIP) using the given information, include them in the standardized format.

Return ONLY the JSON object, no other text. If specific data cannot be found, use null as the value but still include the field."""
    
    def _make_api_request(self, prompt: str, search_num: int) -> Dict[str, Any]:
        """Make API request to Perplexity with streamlined error handling"""
        payload = {
            "model": self.config["model"],
            "messages": [
                {"role": "system", "content": "You are a property research assistant. Search for comprehensive property information and return structured JSON data."},
                {"role": "user", "content": prompt}
            ],
            "max_tokens": self.config["max_tokens"],
            "temperature": self.config["temperature"],
            "return_citations": True
        }
        
        print(f"      📡 Making API request (Search {search_num})...")
        
        try:
            response = requests.post(
                self.config["base_url"], 
                headers=self.headers, 
                json=payload, 
                timeout=self.config["timeout"]
            )
            response.raise_for_status()
            
            api_response = response.json()
            content = api_response["choices"][0]["message"]["content"]
            
            # Try JSON parsing with fallback
            parsed_data = self._parse_response_content(content)
            return {"success": True, "data": parsed_data, "error": None}
                
        except Exception as e:
            error_msg = f"Request failed: {str(e)}"
            print(f"      ❌ {error_msg}")
            return {"success": False, "data": None, "error": error_msg}

    def _parse_response_content(self, content: str) -> Dict[str, Any]:
        """Parse API response content with JSON extraction fallback"""
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            # Try to extract JSON from mixed content
            extracted_json = self._extract_json_from_text(content)
            return extracted_json if extracted_json else {"raw_text": content}
        
    def save_output_files(self, property_address: str, data: Dict[str, Any]) -> Dict[str, Any]:
        """Save property data to output files"""
        if not data:
            return {"success": False, "files_created": [], "error": "No data to save"}
        
        try:
            timestamp = datetime.now()
            sanitized_address = self._sanitize_filename(property_address)
            json_filename = f"{self.output_dir}/perplexity_{sanitized_address}_{timestamp.strftime('%Y%m%d_%H%M%S')}.json"
            
            output_data = {
                "property_address": property_address,
                "generated_on": timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                "data": data
            }
            
            with open(json_filename, "w") as f:
                json.dump(output_data, f, indent=2)
            
            print(f"💾 ✅ Data saved to: {json_filename}")
            return {"success": True, "files_created": [json_filename], "error": None}
            
        except Exception as e:
            error_msg = f"Save failed: {str(e)}"
            print(f"💾 ❌ {error_msg}")
            return {"success": False, "files_created": [], "error": error_msg}
    
    def _sanitize_filename(self, address: str) -> str:
        """Sanitize address for filename use"""
        if not address:
            return "unknown"
        sanitized = str(address)
        for char in FIELD_PROCESSING["invalid_filename_chars"]:
            sanitized = sanitized.replace(char, '')
        return sanitized.replace(' ', '_').replace(',', '').replace('.', '').lower()
    
    def _extract_json_from_text(self, text: str) -> Optional[Dict[str, Any]]:
        """Extract JSON from mixed content text"""
        # Try markdown code blocks first
        json_block_pattern = r'```(?:json)?\s*(\{.*?\})\s*```'
        match = re.search(json_block_pattern, text, re.DOTALL)
        if match: 
            try:
                return json.loads(match.group(1).strip())
            except json.JSONDecodeError:
                pass
        
        # Fallback: look for standalone JSON objects
        json_pattern = r'\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}'
        matches = re.findall(json_pattern, text, re.DOTALL)
        
        for match_text in matches:
            try:
                return json.loads(match_text)
            except json.JSONDecodeError:
                continue
        
        return None


def create_scraper(api_key: Optional[str] = None) -> Optional[PerplexityPropertyScraper]:
    """Factory function to create property scraper"""
    api_key = api_key or os.getenv("PERPLEXITY_API_KEY")
    
    if not api_key:
        print("❌ No Perplexity API key found. Check PERPLEXITY_API_KEY in .env file")
        return None
    
    try:
        return PerplexityPropertyScraper(api_key)
    except Exception as e:
        print(f"❌ Failed to create scraper: {str(e)}")
        return None