"""
Zillow Scraper - Property data extraction from Zillow with comprehensive anti-bot measures
Based on Scrapfly guide: https://scrapfly.io/blog/how-to-scrape-zillow/#scraping-properties
Responsibilities: HTTP communication, HTML parsing, data extraction, URL search
"""

import json
import random
import traceback
import os
import time
from typing import List, Dict, Any, Optional
from parsel import Selector
from loguru import logger
from datetime import datetime
from serpapi import GoogleSearch
from dotenv import load_dotenv
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
# Config moved inline to avoid import issues

# Load environment variables (secrets only)
load_dotenv()

# Configure logger
logger.add("zillow_scraper.log", rotation="1 day")

# Simplified anti-bot configuration
ZILLOW_CONFIG = {
    "headers": {
        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,image/apng,*/*;q=0.8",
        "accept-language": "en-US,en;q=0.9",
        "accept-encoding": "gzip, deflate, br",
        "user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/96.0.4664.110 Safari/537.36",
    },
    "request_timeout": 30,
    "delay_range": [3, 8],  # Increased delays to be more human-like
    "max_retries": 5,  # More retries
    "retry_delay": [10, 20],  # Longer retry delays
    # Proxy configuration (add your proxy list here)
    "proxies": [
        # Example format - replace with your actual proxies:
        # {"http": "http://user:pass@proxy1:port", "https": "https://user:pass@proxy1:port"},
        # {"http": "http://user:pass@proxy2:port", "https": "https://user:pass@proxy2:port"},
    ],
    "use_proxy_rotation": True,
}

CACHE_CONFIG = {
    "enabled": True,
    "ttl": 3600,  # 1 hour
    "directory": "./cache"
}

SERPAPI_CONFIG = {
    "enabled": True,
    "engine": "google",
    "num_results": 5,
    "search_query_template": "{address} site:zillow.com",
    "search_results_limit": 5
}


class ZillowScraper:
    """Zillow scraper with comprehensive anti-bot protection based on Scrapfly recommendations"""
    
    def __init__(self):
        self.config = ZILLOW_CONFIG
        self._client = None
        self._setup_client()
    
    def _setup_client(self) -> bool:
        """Setup HTTP session with simplified headers and retry strategy"""
        try:
            # Use simplified headers from config
            headers = self.config["headers"].copy()
            
            self._client = requests.Session()
            self._client.headers.update(headers)
            
            # Set up retry strategy
            retry_strategy = Retry(
                total=self.config["max_retries"],
                backoff_factor=2,
                status_forcelist=[429, 500, 502, 503, 504],
            )
            adapter = HTTPAdapter(max_retries=retry_strategy)
            self._client.mount("http://", adapter)
            self._client.mount("https://", adapter)
            
            logger.info("HTTP session with simplified headers initialized")
            return True
            
        except Exception as e:
            logger.error(f"Failed to setup HTTP session: {str(e)}\nTraceback: {traceback.format_exc()}")
            return False
    
    def scrape_single_property(self, url: str) -> Dict[str, Any]:
        """Scrape single property URL with comprehensive anti-bot protection"""
        if not url:
            return {"success": False, "data": None, "error": "URL is required"}
        
        # Fetch with anti-bot measures
        http_result = self._get_page_with_protection(url)
        if not http_result["success"]:
            return {"success": False, "data": None, "error": f"Failed to fetch page: {http_result['error']}"}
        
        # Parse HTML for JSON data
        parse_result = self._extract_json_from_html(http_result["data"])
        if not parse_result["success"]:
            return {"success": False, "data": None, "error": f"Failed to parse HTML: {parse_result['error']}"}
        
        # Extract comprehensive property data
        property_data = self._extract_comprehensive_data(parse_result["data"])
        property_data['source_url'] = url
        
        logger.info(f"Successfully scraped property data from {url}")
        return {"success": True, "data": property_data, "error": None}
    
    async def scrape_properties(self, urls: List[str]) -> List[Dict[str, Any]]:
        """Scrape multiple properties with concurrent requests and anti-bot protection"""
        if not urls:
            return []
        
        results = []
        semaphore = asyncio.Semaphore(3)  # Limit concurrent requests to be respectful
        
        async def scrape_with_semaphore(url):
            async with semaphore:
                return await self.scrape_single_property(url)
        
        # Process requests with controlled concurrency
        tasks = [scrape_with_semaphore(url) for url in urls]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        
        # Filter out exceptions and return successful results
        successful_results = []
        for i, result in enumerate(results):
            if isinstance(result, Exception):
                logger.error(f"Exception scraping {urls[i]}: {result}")
            elif result.get("success"):
                successful_results.append(result["data"])
            else:
                logger.warning(f"Failed to scrape {urls[i]}: {result.get('error')}")
        
        return successful_results
    
    def _get_page_with_protection(self, url: str) -> Dict[str, Any]:
        """Fetch page with requests session and anti-bot measures"""
        if not self._client:
            return {"success": False, "data": None, "error": "HTTP session not initialized", "status_code": None}
        
        for attempt in range(self.config["max_retries"]):
            try:
                # Rotate proxy if enabled and available
                proxies = None
                if self.config.get("use_proxy_rotation") and self.config.get("proxies"):
                    proxies = random.choice(self.config["proxies"])
                    logger.info(f"Using proxy: {proxies['http'][:20]}...")
                
                # Anti-bot delay with jitter
                delay_min, delay_max = self.config["delay_range"]
                delay = random.uniform(delay_min, delay_max)
                logger.info(f"Attempt {attempt + 1}: Waiting {delay:.2f} seconds before request...")
                time.sleep(delay)
                
                logger.info(f"Fetching {url}")
                response = self._client.get(url, timeout=self.config["request_timeout"], proxies=proxies)
                
                if response.status_code == 200:
                    return {"success": True, "data": response.text, "error": None, "status_code": response.status_code}
                elif response.status_code == 429:  # Rate limited
                    retry_delay_min, retry_delay_max = self.config["retry_delay"]
                    retry_delay = random.uniform(retry_delay_min, retry_delay_max)
                    logger.warning(f"Rate limited (429), waiting {retry_delay:.2f} seconds before retry...")
                    time.sleep(retry_delay)
                    continue
                elif response.status_code in [403, 503]:  # Blocked or service unavailable
                    if attempt < self.config["max_retries"] - 1:
                        retry_delay_min, retry_delay_max = self.config["retry_delay"]
                        retry_delay = random.uniform(retry_delay_min, retry_delay_max)
                        logger.warning(f"Blocked/Unavailable ({response.status_code}), waiting {retry_delay:.2f} seconds before retry...")
                        time.sleep(retry_delay)
                        continue
                
                error_msg = f"HTTP {response.status_code} for {url}"
                logger.error(error_msg)
                return {"success": False, "data": None, "error": error_msg, "status_code": response.status_code}
                
            except httpx.TimeoutException:
                logger.warning(f"Timeout for {url}, attempt {attempt + 1}/{self.config['max_retries']}")
                if attempt < self.config["max_retries"] - 1:
                    continue
                return {"success": False, "data": None, "error": "Request timeout", "status_code": None}
            except Exception as e:
                logger.warning(f"Request error for {url}, attempt {attempt + 1}/{self.config['max_retries']}: {str(e)}")
                if attempt < self.config["max_retries"] - 1:
                    continue
                error_msg = f"Request failed for {url}: {str(e)}"
                logger.error(f"{error_msg}\nTraceback: {traceback.format_exc()}")
                return {"success": False, "data": None, "error": error_msg, "status_code": None}
        
        return {"success": False, "data": None, "error": "Max retries exceeded", "status_code": None}
    
    def _extract_json_from_html(self, html_content: str) -> Dict[str, Any]:
        """Extract property data from Zillow HTML"""
        if not html_content:
            return {"success": False, "data": None, "error": "No HTML content provided"}
        
        try:
            selector = Selector(html_content)
            
            # Try __NEXT_DATA__ script first
            next_data = selector.css("script#__NEXT_DATA__::text").get()
            if next_data:
                try:
                    data = json.loads(next_data)
                    cache_data = json.loads(data["props"]["pageProps"]["componentProps"]["gdpClientCache"])
                    property_data = cache_data[list(cache_data)[0]]['property']
                    logger.debug(f"Extracted property data with keys: {list(property_data.keys())}")
                    return {"success": True, "data": property_data, "error": None}
                except (json.JSONDecodeError, KeyError) as e:
                    logger.error(f"__NEXT_DATA__ parsing failed: {str(e)}")
            
            # Try Apollo cache as fallback
            apollo_data = selector.css("script#hdpApolloPreloadedData::text").get()
            if apollo_data:
                try:
                    data = json.loads(json.loads(apollo_data)["apiCache"])
                    property_data = next(v["property"] for k, v in data.items() if "ForSale" in k)
                    return {"success": True, "data": property_data, "error": None}
                except (json.JSONDecodeError, StopIteration) as e:
                    logger.error(f"Apollo cache parsing failed: {str(e)}")
            
            return {"success": False, "data": None, "error": "No property data found in HTML"}
            
        except Exception as e:
            error_msg = f"HTML parsing failed: {str(e)}"
            logger.error(f"{error_msg}\nTraceback: {traceback.format_exc()}")
            return {"success": False, "data": None, "error": error_msg}
    
    def _extract_comprehensive_data(self, raw_data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract all available property data from Zillow"""
        if not raw_data:
            return {}
        
        try:
            reso_facts = raw_data.get("resoFacts", {}) or {}
            
            # Process lot size
            lot_size = (raw_data.get("lotSize") or 
                       f"{raw_data.get('lotAreaValue', '')} {raw_data.get('lotAreaUnits', '')}".strip() or
                       reso_facts.get("lotSize"))
            
            # Process rooms
            rooms, detailed_rooms = [], []
            for room in reso_facts.get("rooms", []):
                if room and isinstance(room, dict) and room.get("roomType"):
                    rooms.append(room["roomType"])
                    detailed_rooms.append({
                        "room_type": room["roomType"],
                        "level": room.get("roomLevel"),
                        "features": room.get("roomFeatures", []),
                        "dimensions": room.get("roomDimensions"),
                        "area": room.get("roomArea"),
                        "description": room.get("roomDescription")
                    })
            
            # Process neighborhood and nearby locations
            neighborhood_region = raw_data.get("neighborhoodRegion", {})
            neighborhood = neighborhood_region.get("name") if neighborhood_region else None
            
            nearby_cities = [city.get("name") for city in raw_data.get("nearbyCities", []) 
                           if city and isinstance(city, dict) and city.get("name")]
            
            nearby_zipcodes = [zipcode.get("name") for zipcode in raw_data.get("nearbyZipcodes", []) 
                             if zipcode and isinstance(zipcode, dict) and zipcode.get("name")]
            
            # Process listing agent
            listing_agent = raw_data.get("listingAgent", {})
            
            # Process images
            image_urls = []
            responsive_photos = raw_data.get("responsivePhotos", [])
            if responsive_photos and isinstance(responsive_photos, list):
                for photo in responsive_photos:
                    if photo and isinstance(photo, dict):
                        # Primary: Use direct URL field
                        if "url" in photo and photo["url"]:
                            image_urls.append(photo["url"])
                        # Alternative: Check mixedSources for higher quality options
                        elif "mixedSources" in photo and photo["mixedSources"]:
                            mixed_sources = photo["mixedSources"]
                            # Prefer JPEG over WebP
                            if "jpeg" in mixed_sources and isinstance(mixed_sources["jpeg"], dict):
                                # Try to get the highest quality JPEG
                                jpeg_sources = mixed_sources["jpeg"]
                                for size in ["uncropped_scaled_within_1344_1008", "uncropped_scaled_within_1536_1152", 
                                           "uncropped_scaled_within_1280_960", "uncropped_scaled_within_960_720"]:
                                    if size in jpeg_sources and jpeg_sources[size]:
                                        image_urls.append(jpeg_sources[size])
                                        break
                                else:
                                    # If no specific sizes found, take any available JPEG URL
                                    for key, value in jpeg_sources.items():
                                        if value and isinstance(value, str):
                                            image_urls.append(value)
                                            break
                            # Fallback to WebP
                            elif "webp" in mixed_sources and isinstance(mixed_sources["webp"], dict):
                                webp_sources = mixed_sources["webp"]
                                for key, value in webp_sources.items():
                                    if value and isinstance(value, str):
                                        image_urls.append(value)
                                        break
            
            # Also check for originalPhotos as fallback
            if not image_urls:
                original_photos = raw_data.get("originalPhotos", [])
                if original_photos and isinstance(original_photos, list):
                    for photo in original_photos:
                        if photo and isinstance(photo, dict) and photo.get("url"):
                            image_urls.append(photo["url"])
            
            return {
                "basic_info": {
                    "address": raw_data.get("streetAddress"),
                    "city": raw_data.get("city"),
                    "state": raw_data.get("state"),
                    "zipcode": raw_data.get("zipcode"),
                    "property_type": raw_data.get("propertyTypeDimension"),
                    "price": raw_data.get("price"),
                    "bedrooms": raw_data.get("bedrooms"),
                    "bathrooms": raw_data.get("bathrooms"),
                    "year_built": raw_data.get("yearBuilt") or reso_facts.get("yearBuilt"),
                    "zpid": raw_data.get("zpid"),
                },
                "media": {
                    "photo_count": raw_data.get("photoCount", 0),
                    "image_urls": image_urls,
                    "has_images": len(image_urls) > 0
                },
                "features": {
                    "living_area": raw_data.get("livingArea"),
                    "lot_size": lot_size,
                    "stories": reso_facts.get("stories") or reso_facts.get("storiesTotal"),
                    "garage_spaces": reso_facts.get("garageParkingCapacity"),
                    "heating": self._safe_join(reso_facts.get("heating")),
                    "cooling": self._safe_join(reso_facts.get("cooling")),
                    "parking": self._safe_join(reso_facts.get("parkingFeatures")),
                    "parking_features": reso_facts.get("parkingFeatures", []),
                    "basement": reso_facts.get("basement"),
                    "appliances": reso_facts.get("appliances", []),
                    "interior_features": reso_facts.get("interiorFeatures", []),
                    "exterior_features": reso_facts.get("exteriorFeatures", []),
                    "flooring": reso_facts.get("flooring", []),
                    "fireplace": reso_facts.get("hasFireplace"),
                    "fireplace_features": reso_facts.get("fireplaceFeatures", []),
                    "fireplace_count": reso_facts.get("fireplaces"),
                    "rooms": rooms,
                    "detailed_rooms": detailed_rooms,
                    "laundry_features": reso_facts.get("laundryFeatures", []),
                    "window_features": reso_facts.get("windowFeatures", []),
                    "door_features": reso_facts.get("doorFeatures", []),
                    "security_features": reso_facts.get("securityFeatures", []),
                    "view": reso_facts.get("view", []),
                    "architectural_style": reso_facts.get("architecturalStyle"),
                    "construction_materials": reso_facts.get("constructionMaterials", []),
                    "roof_type": reso_facts.get("roofType"),
                    "foundation_details": reso_facts.get("foundationDetails", []),
                    "attic": reso_facts.get("attic"),
                    "lot_features": reso_facts.get("lotFeatures", []),
                    "structure_type": reso_facts.get("structureType"),
                    "levels": reso_facts.get("levels"),
                    "patio_porch_features": reso_facts.get("patioAndPorchFeatures", [])
                },
                "market_data": {
                    "zestimate": raw_data.get("zestimate"),
                    "price_history": raw_data.get("priceHistory", []),
                    "days_on_zillow": raw_data.get("daysOnZillow"),
                    "last_sold_date": raw_data.get("lastSoldDate"),
                    "last_sold_price": raw_data.get("lastSoldPrice"),
                },
                "location": {
                    "latitude": raw_data.get("latitude"),
                    "longitude": raw_data.get("longitude"),
                    "neighborhood": neighborhood,
                    "nearby_cities": nearby_cities,
                    "nearby_zipcodes": nearby_zipcodes,
                },
                "utilities_green": {
                    "utilities": reso_facts.get("utilities", []),
                    "water_source": reso_facts.get("waterSource", []),
                    "sewer": reso_facts.get("sewer", []),
                    "electric": reso_facts.get("electric"),
                    "gas": reso_facts.get("gas"),
                    "green_energy_efficient": reso_facts.get("greenEnergyEfficient"),
                    "green_energy_generation": reso_facts.get("greenEnergyGeneration"),
                    "green_indoor_air_quality": reso_facts.get("greenIndoorAirQuality"),
                    "green_sustainability": reso_facts.get("greenSustainability"),
                    "green_water_conservation": reso_facts.get("greenWaterConservation"),
                    "green_building_verification": reso_facts.get("greenBuildingVerificationType"),
                },
                "community_hoa": {
                    "has_association": reso_facts.get("hasAssociation"),
                    "association_fee": reso_facts.get("associationFee"),
                    "association_fee_total": reso_facts.get("hoaFeeTotal"),
                    "association_amenities": reso_facts.get("associationAmenities", []),
                    "association_name": reso_facts.get("associationName"),
                    "association_phone": reso_facts.get("associationPhone"),
                    "community_features": reso_facts.get("communityFeatures", []),
                    "is_senior_community": reso_facts.get("isSeniorCommunity"),
                    "units_in_community": reso_facts.get("numberOfUnitsInCommunity"),
                    "building_name": reso_facts.get("buildingName"),
                    "subdivision_name": reso_facts.get("subdivisionName"),
                },
                "additional_info": {
                    "hoa_fee": raw_data.get("hoaFee"),
                    "tax_assessed_value": raw_data.get("taxAssessedValue"),
                    "annual_tax_amount": raw_data.get("annualTaxAmount"),
                    "schools": raw_data.get("schools", []),
                    "listing_agent": {
                        "name": listing_agent.get("name") if listing_agent else None,
                        "phone": listing_agent.get("phone") if listing_agent else None,
                        "email": listing_agent.get("email") if listing_agent else None,
                        "brokerage": listing_agent.get("brokerage") if listing_agent else None,
                    },
                    "documents": raw_data.get("documents", []),
                }
            }
            
        except Exception as e:
            logger.error(f"Error extracting property data: {str(e)}\nTraceback: {traceback.format_exc()}")
            return self._get_minimal_data(raw_data)
    
    def _safe_join(self, data: Any, default: Any = None) -> Any:
        """Safely join list data"""
        if isinstance(data, list) and data:
            return ", ".join(str(item) for item in data if item)
        return data if data else default
    
    def _get_minimal_data(self, raw_data: Dict[str, Any]) -> Dict[str, Any]:
        """Return minimal data structure on extraction error"""
        return {
            "basic_info": {
                "address": raw_data.get("streetAddress", "Unknown"),
                "city": raw_data.get("city", "Unknown"),
                "state": raw_data.get("state", "Unknown"),
                "zipcode": raw_data.get("zipcode", "Unknown"),
                "property_type": raw_data.get("propertyTypeDimension"),
                "price": raw_data.get("price"),
                "bedrooms": raw_data.get("bedrooms"),
                "bathrooms": raw_data.get("bathrooms"),
                "year_built": raw_data.get("yearBuilt"),
                "zpid": raw_data.get("zpid"),
            },
            "media": {
                "photo_count": 0,
                "image_urls": [],
                "has_images": False
            },
            "features": {}, "market_data": {}, "location": {},
            "utilities_green": {}, "community_hoa": {}, "additional_info": {}
        }
    
    def close(self):
        """Close HTTP session"""
        if self._client:
            try:
                self._client.close()
            except Exception as e:
                logger.error(f"Error closing HTTP session: {str(e)}")


def find_zillow_url(address: str, api_key: str) -> Dict[str, Any]:
    """Find Zillow URL for property address using SerpAPI"""
    if not address or not address.strip():
        return {"success": False, "data": None, "error": "Address is required"}
    
    if not api_key:
        return {"success": False, "data": None, "error": "SerpAPI key is required"}
    
    try:
        search_query = SERPAPI_CONFIG["search_query_template"].format(address=address)
        
        # Use GoogleSearch API
        search = GoogleSearch({
            "api_key": api_key,
            "q": search_query,
            "engine": "google",
            "num": SERPAPI_CONFIG["search_results_limit"]
        })
        results = search.get_dict()
        
        if "organic_results" not in results or not results["organic_results"]:
            return {"success": False, "data": None, "error": f"No search results found for address: {address}"}
        
        first_result = results["organic_results"][0]
        if "link" not in first_result:
            return {"success": False, "data": None, "error": "No link found in search results"}
        
        url = first_result["link"]
        
        if "zillow.com" not in url:
            return {"success": False, "data": None, "error": f"Found URL is not from Zillow: {url}"}
        
        logger.info(f"Found Zillow URL for address {address}: {url}")
        return {"success": True, "data": url, "error": None}
        
    except Exception as e:
        error_msg = f"URL search failed for {address}: {str(e)}"
        logger.error(f"{error_msg}\nTraceback: {traceback.format_exc()}")
        return {"success": False, "data": None, "error": error_msg}


def save_properties_data(properties: List[Dict[str, Any]], urls: List[str]) -> Dict[str, Any]:
    """Save scraped properties to JSON file"""
    if not properties:
        return {"success": False, "filename": None, "error": "No properties to save"}
    
    try:
        output_dir = CACHE_CONFIG["output_directory"]
        if not os.path.exists(output_dir):
            os.makedirs(output_dir)
        
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        filename = f'{output_dir}/zillow_properties_{timestamp}.json'
        
        output = {
            'metadata': {
                'scraped_at': datetime.now().isoformat(),
                'num_properties': len(properties),
                'urls_scraped': urls
            },
            'properties': properties
        }
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        
        logger.info(f"Data saved to: {filename}")
        return {"success": True, "filename": filename, "error": None}
        
    except Exception as e:
        error_msg = f"Failed to save properties data: {str(e)}"
        logger.error(f"{error_msg}\nTraceback: {traceback.format_exc()}")
        return {"success": False, "filename": None, "error": error_msg}


def scrape_address_data(address: str, serpapi_key: Optional[str] = None) -> Dict[str, Any]:
    """Integration-friendly function to scrape property data for address"""
    # Get API key
    if not serpapi_key:
        serpapi_key = os.getenv("SERPAPI_KEY")
    
    if not serpapi_key:
        return {"success": False, "data": None, "error": "SERPAPI_KEY not provided and not found in environment variables", "url": None}
    
    # Find Zillow URL
    url_result = find_zillow_url(address, serpapi_key)
    
    if not url_result["success"]:
        return {"success": False, "data": None, "error": url_result["error"], "url": None}
    
    url = url_result["data"]
    logger.info(f"Found Zillow URL: {url}")
    
    # Scrape the property
    scraper = ZillowScraper()
    try:
        scrape_result = scraper.scrape_single_property(url)
        
        if not scrape_result["success"]:
            return {"success": False, "data": None, "error": scrape_result["error"], "url": url}
        
        logger.info(f"Successfully scraped property data for: {address}")
        return {"success": True, "data": scrape_result["data"], "error": None, "url": url}
        
    finally:
        scraper.close()

# Remove the run() function and if __name__ == "__main__" block
# These are standalone testing functions not needed for integration 
