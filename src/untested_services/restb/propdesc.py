import requests
from enum import Enum
from typing import List, Dict, Any, Optional
from dotenv import load_dotenv
import os
import logging

# Load environment variables once when the module is imported
load_dotenv()

logger = logging.getLogger(__name__)

class PropertyType(Enum):
    APARTMENT = "apartment"
    CONDOMINIUM = "condominium"
    DUPLEX = "duplex"
    MANUFACTURED_HOME = "manufactured_home"
    MOBILE_HOME = "mobile_home"
    MULTI_FAMILY = "multi_family"
    QUADRUPLEX = "quadruplex"
    RANCH = "ranch"
    RESIDENTIAL = "residential"
    SINGLE_FAMILY_RESIDENCE = "single_family_residence"
    TOWNHOUSE = "townhouse"
    TRIPLEX = "triplex"

class SaleType(Enum):
    RESIDENTIAL = "residential"
    RESIDENTIAL_INCOME = "residential_income"
    RESIDENTIAL_LEASE = "residential_lease"

class Tone(Enum):
    STANDARD = "standard"
    PLAYFUL = "playful"
    PROFESSIONAL = "professional"

API_URL = 'https://description.restb.ai/v2/describe/listing'
RESTB_API_KEY = os.getenv("RESTB_API_KEY")

def generate_property_description(
    property_data: Dict[str, Any],
    location_data: Dict[str, Any],
    image_urls: Optional[List[str]] = None,
    tone: Optional[Tone] = None
) -> Dict[str, Any]:
    """
    Generates a property description using the Restb.ai API v2.
    The API key is automatically loaded from the RESTB_API_KEY environment variable.

    Args:
        property_data: A dictionary for the 'property' object. (Required)
                       Must contain 'property_type'.
                       Example other keys: "sale_type", "square_feet", "year_built", etc.
        location_data: A dictionary for the 'location' object. (Required)
                       Must contain "address", "city", "state", and "country".
        image_urls: A list of URLs for images of the property.
        tone: The optional tone of the description (e.g., Tone.PROFESSIONAL).

    Returns:
        A dictionary containing the API response.
        
    Raises:
        ValueError: If the RESTB_API_KEY is not set, or if required keys in the
                    input dictionaries are missing.
    """
    if not RESTB_API_KEY:
        raise ValueError("RESTB_API_KEY environment variable not set. Please set it in your .env file.")

    # --- Input Validation ---
    if "property_type" not in property_data:
        raise ValueError("'property_type' is a required key in the property_data dictionary.")
    
    required_location_keys = ["address", "city", "state", "country"]
    if not all(key in location_data for key in required_location_keys):
        raise ValueError(f"location_data must contain all required keys: {', '.join(required_location_keys)}")

    payload = {'client_key': RESTB_API_KEY}
    
    # --- Prepare Request Body ---
    # Work with a copy to avoid modifying the original input dict
    processed_property_data = property_data.copy()

    # Convert enum members to their string values for the JSON payload
    if isinstance(processed_property_data.get("property_type"), PropertyType):
        processed_property_data["property_type"] = processed_property_data["property_type"].value
        
    if isinstance(processed_property_data.get("sale_type"), SaleType):
        processed_property_data["sale_type"] = processed_property_data["sale_type"].value

    # Ensure square_meters is an integer if it exists
    if "square_meters" in processed_property_data and isinstance(processed_property_data["square_meters"], float):
        processed_property_data["square_meters"] = round(processed_property_data["square_meters"])

    processed_image_urls = image_urls if image_urls is not None else []
    
    request_body: Dict[str, Any] = {
        "property": processed_property_data,
        "location": location_data,
        "image": [{"url": img_url} for img_url in processed_image_urls]
    }
        
    if tone:
        request_body["tone"] = tone.value

    try:
        response = requests.post(API_URL, params=payload, json=request_body)
        response.raise_for_status()
        api_response = response.json()

        # Sanitize and format the description
        if 'response' in api_response and 'description_blocks' in api_response['response']:
            blocks = api_response['response'].get('description_blocks', [])
            if isinstance(blocks, list):
                descriptions = [
                    block.get('description', '') 
                    for block in blocks if isinstance(block, dict)
                ]
                # Join the descriptions into a single paragraph
                full_description = " ".join(filter(None, descriptions))
                
                # Replace 'description_blocks' with the formatted 'description'
                api_response['response']['description'] = full_description
                del api_response['response']['description_blocks']
        
        return api_response
        
    except requests.exceptions.HTTPError as http_err:
        # Log the detailed error from the API response before re-raising
        error_details = http_err.response.text
        logger.error(f"HTTP Error calling Restb.ai API: {http_err} - Response: {error_details}")
        raise

if __name__ == '__main__':
    if not RESTB_API_KEY:
        print("Please set the RESTB_API_KEY environment variable in your .env file to run the example.")
    else:
        try:
            import json
            
            example_images = [
                "https://drive.usercontent.google.com/download?id=10SMigKkdKa056BHmrS3JlPJtkBSPQq8Q"
            ]

            property_details = {
                "property_type": PropertyType.RESIDENTIAL,
            }
            location_details = {
                "address": "123 Example St",
                "city": "Exampleville",
                "state": "CA",
                "country": "USA"
            }
            
            print("--- Calling API with details and images ---")
            description_response_with_images = generate_property_description(
                property_data=property_details,
                location_data=location_details,
                image_urls=example_images,
                tone=Tone.PROFESSIONAL
            )
            print(json.dumps(description_response_with_images, indent=2))

        except ValueError as ve:
             print(f"Configuration or Input error: {ve}")
        except requests.exceptions.HTTPError as http_err:
            print(f"HTTP error occurred: {http_err}")
            if http_err.response:
                print(f"Response content: {http_err.response.text}")
        except requests.exceptions.RequestException as req_err:
            print(f"Request error occurred: {req_err}")
        except Exception as e:
            print(f"An unexpected error occurred: {e}") 
