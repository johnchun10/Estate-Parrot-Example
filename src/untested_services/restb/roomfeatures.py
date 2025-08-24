import os
from typing import List, Dict, Any, Optional
import requests
from dotenv import load_dotenv

load_dotenv()
_API_KEY = os.getenv("RESTB_API_KEY")
_API_ENDPOINT = "https://property.restb.ai/v1/multianalyze"

# Latest‑version map (omit roomtype_reso per your request)
_DEFAULT_SOL_VERSIONS: Dict[str, Optional[int]] = {
    "roomtype": 1,
    "features": 6,
    "features_reso": 3,
    "features_appraisal": 2,
    "features_upd": 1,
    "features_mismo": 1,
    "inspection_damage": 3,
    "compliance": 4,
    "style": 2,
    "caption": None,
    "r1r6": None,
    "c1c6": None,
    "q1q6": None,
    "floor_plan": 1,
    "image_quality": 1,
    "comparables_map": 1,
    "address_validation": 1,
    "appraisal_license": 1,
}

def analyze_room_features(
    image_urls: List[str],
    *,
    solutions: Optional[List[str]] = None,
    property: Optional[Dict[str, Any]] = None,
    location: Optional[Dict[str, Any]] = None,
    client_key: Optional[str] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    """
    Call Restb.ai multianalyze and return its JSON response.

    Parameters
    ----------
    image_urls : list[str]
        Order‑preserving list of publicly reachable image URLs.
    solutions : list[str] | None
        Case‑insensitive names of solutions to request.
        • If None ⇒ use every default in _DEFAULT_SOL_VERSIONS.
        • Names not recognised are ignored (no exception).
    property : dict | None
        Object matching the API’s *property* schema
        (e.g. {"property_type": "single_family", "bedroom_count": 3, ...}).
    location : dict | None
        Object matching the API’s *location* schema
        (e.g. {"street_address": "123 Main St", "city": "Springfield", ...}).
    client_key : str | None
        Overrides the RESTB_API_KEY env var for this call.
    timeout : int
        Requests timeout, seconds.

    Returns
    -------
    dict
        The JSON returned by Restb.ai.  If the HTTP request fails, a dict in
        the form {"error": True, "message": "..."} is returned instead.
    """
    if not image_urls:
        return {"error": True, "message": "image_urls cannot be empty"}

    key = client_key or _API_KEY
    if not key:
        return {"error": True, "message": "Missing Restb.ai API key"}

    # Build the solutions block ------------------------------------------------
    if solutions is None:
        sol_payload = _DEFAULT_SOL_VERSIONS.copy()
    else:
        sol_payload: Dict[str, Optional[int]] = {}
        for s in solutions:
            name = s.strip().lower()
            if name in _DEFAULT_SOL_VERSIONS:
                sol_payload[name] = _DEFAULT_SOL_VERSIONS[name]

    if not sol_payload:
        return {"error": True, "message": "No valid solutions specified"}

    # Assemble request payload -------------------------------------------------
    payload: Dict[str, Any] = {
        "image_urls": image_urls,
        "solutions": sol_payload,
    }
    if property:
        payload["property"] = property
    if location:
        payload["location"] = location

    params = {"client_key": key}

    try:
        resp = requests.post(
            _API_ENDPOINT, params=params, json=payload, timeout=timeout
        )
        # Always return whatever JSON the API gives us (good or bad)
        return resp.json()
    except Exception as exc:
        # Network / parsing / other runtime issues surface as error‑dict
        return {"error": True, "message": str(exc)}
