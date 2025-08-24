"""
DocuSign JWT Authentication Module

Handles JWT payload construction, signing, and token exchange for DocuSign API authentication.
"""

import logging
import sys
import jwt
import requests

from datetime import datetime, timezone
from urllib.parse import urlparse
from typing import Optional, Dict, List
from pathlib import Path
from cryptography.hazmat.primitives import serialization

# Add the src directory to the path to import from root config
current_dir = Path(__file__).parent
src_dir = current_dir.parent.parent
sys.path.insert(0, str(src_dir))

from config import DOCUSIGN_PRIVATE_KEY

# Configure logger
logger = logging.getLogger(__name__)

# Default scopes and token lifetime
DEFAULT_SCOPES = ["signature", "impersonation"]
DEFAULT_TOKEN_LIFETIME_SECONDS = 3600

def construct_jwt_payload(
    integration_key: str,
    user_id: str,
    api_account_base_uri: str,
    scopes: Optional[List[str]] = None,
    token_lifetime_seconds: int = DEFAULT_TOKEN_LIFETIME_SECONDS
) -> Dict:
    """
    Construct JWT payload for DocuSign authentication.
    
    Args:
        integration_key: DocuSign Integration Key (Client ID)
        user_id: API Username (GUID) of user to impersonate
        api_account_base_uri: Base URI for API account
        scopes: List of scopes to request
        token_lifetime_seconds: Token lifetime in seconds
        
    Returns:
        JWT payload dictionary
        
    Raises:
        ValueError: If hostname cannot be parsed from base URI
    """
    logger.debug("Constructing DocuSign JWT payload")
    
    if scopes is None:
        scopes = DEFAULT_SCOPES
    
    # Extract hostname for audience claim
    parsed_uri = urlparse(api_account_base_uri)
    audience = parsed_uri.hostname
    if not audience:
        # If hostname is None, api_account_base_uri might be just a hostname without protocol
        # Try treating it as a hostname directly
        if "://" not in api_account_base_uri and api_account_base_uri.strip():
            audience = api_account_base_uri.strip()
        else:
            raise ValueError(f"Could not parse hostname from api_account_base_uri: {api_account_base_uri}")
    
    # Create timestamp claims
    current_time_utc = datetime.now(timezone.utc)
    issued_at_time = int(current_time_utc.timestamp())
    expiration_time = issued_at_time + token_lifetime_seconds
    
    payload = {
        "iss": integration_key,
        "sub": user_id,
        "aud": audience,
        "iat": issued_at_time,
        "exp": expiration_time,
        "scope": " ".join(scopes)
    }
    
    logger.debug(f"JWT payload created with aud='{audience}', exp={expiration_time}")
    return payload

def sign_jwt_payload(payload: Dict) -> Optional[str]:
    """
    Sign JWT payload using RSA private key.
    
    Args:
        payload: JWT payload to sign
        
    Returns:
        Signed JWT assertion string, or None if signing fails
    """
    logger.debug("Signing JWT payload")
    
    if not DOCUSIGN_PRIVATE_KEY:
        logger.error("DOCUSIGN_PRIVATE_KEY is not configured")
        return None
    
    try:
        # Handle different private key formats
        private_key_str = DOCUSIGN_PRIVATE_KEY
        
        # Handle escaped newlines (common in environment variables)
        if "\\\\n" in private_key_str:
            private_key_str = private_key_str.replace("\\\\n", "\\n")
        if "\\n" in private_key_str and not private_key_str.startswith("-----"):
            private_key_str = private_key_str.replace("\\n", "\n")
        
        # Ensure proper PEM format
        if not private_key_str.startswith("-----BEGIN"):
            logger.error("Private key does not start with '-----BEGIN'. Key format may be incorrect.")
            logger.error("Expected format: '-----BEGIN PRIVATE KEY-----' or '-----BEGIN RSA PRIVATE KEY-----'")
            return None
        
        if not private_key_str.endswith("-----\n") and not private_key_str.endswith("-----"):
            logger.error("Private key does not end with '-----'. Key format may be incomplete.")
            return None
        
        # Add final newline if missing
        if not private_key_str.endswith("\n"):
            private_key_str += "\n"
        
        private_key_bytes = private_key_str.encode('utf-8')
        
        logger.info(f"Private key format check - starts correctly: {private_key_str[:20]}...")
        logger.info(f"Private key length: {len(private_key_str)} characters")
        
        # Load private key
        try:
            private_key = serialization.load_pem_private_key(
                private_key_bytes,
                password=None
            )
        except ValueError as key_error:
            logger.error(f"Failed to load private key: {key_error}")
            logger.error("Possible issues:")
            logger.error("1. Key format is incorrect (not PEM format)")
            logger.error("2. Key is encrypted with a password (not supported)")
            logger.error("3. Key is not an RSA private key")
            logger.error("4. Key data is corrupted or incomplete")
            logger.error("5. Newlines in environment variable are not properly escaped")
            logger.error("DocuSign requires an RSA private key in PEM format without password")
            return None
        
        logger.info("Private key loaded successfully")
        
        # Sign JWT
        assertion = jwt.encode(payload, private_key, algorithm="RS256")
        logger.info("JWT signed successfully")
        
        return assertion
        
    except Exception as e:
        logger.error(f"Unexpected error during JWT signing: {e}")
        logger.error("Please verify your DOCUSIGN_PRIVATE_KEY is a valid RSA private key in PEM format")
        return None

def request_docusign_access_token(signed_assertion: str, audience_hostname: str) -> Optional[Dict]:
    """
    Exchange signed JWT assertion for OAuth access token.
    
    Args:
        signed_assertion: Signed JWT assertion
        audience_hostname: Hostname for token endpoint
        
    Returns:
        Token response dictionary with access_token, or None if failed
    """
    logger.info(f"Requesting DocuSign access token from {audience_hostname}")
    
    if not signed_assertion:
        logger.error("Signed JWT assertion is required")
        return None
    
    token_endpoint_url = f"https://{audience_hostname}/oauth/token"
    
    headers = {
        "Content-Type": "application/x-www-form-urlencoded"
    }
    
    data = {
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": signed_assertion
    }
    
    try:
        response = requests.post(token_endpoint_url, headers=headers, data=data)
        response.raise_for_status()
        
        token_data = response.json()
        if "access_token" not in token_data:
            logger.error(f"'access_token' not found in response: {token_data}")
            return None
        
        logger.info("Successfully obtained DocuSign access token")
        logger.debug(f"Token type: {token_data.get('token_type')}, expires_in: {token_data.get('expires_in')}")
        
        return token_data
        
    except requests.exceptions.HTTPError as e:
        logger.error(f"HTTP error requesting access token: {e}")
        if e.response:
            logger.error(f"Response status: {e.response.status_code}")
            logger.error(f"Response headers: {dict(e.response.headers)}")
            logger.error(f"Response body: {e.response.text}")
            
            # Try to parse JSON error response
            try:
                error_json = e.response.json()
                logger.error(f"Error details: {error_json}")
            except:
                logger.error("Response is not valid JSON")
        return None
    except requests.exceptions.RequestException as e:
        logger.error(f"Request error: {e}")
        return None
    except ValueError as e:
        logger.error(f"JSON decode error: {e}")
        return None 
