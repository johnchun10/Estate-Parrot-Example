import logging
import json
import re

from google import genai
from google.genai import types

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Helper utilities
# ---------------------------------------------------------------------------

_BAD_ESCAPE_RE = re.compile(r"\\(?![\\/\"bfnrtu])")  # backslash not followed by a valid escape char

def _sanitize_json_string(raw: str) -> str:
    r"""Escape stray back-slashes so that ``json.loads`` doesn't choke.

    Gemini sometimes returns sequences like ``\m`` or ``\p`` inside the JSON
    it streams back.  The Python JSON decoder rejects those with
    *Invalid \escape*.  We defensively convert them to ``\\m`` so the payload
    remains readable while restoring valid JSON.
    """
    return _BAD_ESCAPE_RE.sub(r"\\\\", raw)

def _parse_json_response(raw: str):
    """Attempt to parse a JSON string, sanitising once if necessary.

    Returns the parsed object on success, or ``None`` on failure.
    """
    for attempt in range(2):  # max two attempts: raw then sanitised
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            if attempt == 0:
                raw = _sanitize_json_string(raw)
            else:
                logger.error("Failed to parse JSON response even after sanitisation")
                return None

class GeminiAPI:
    def __init__(self, model_name: str, api_key: str):
        self.model_name = model_name
        self.client = genai.Client(api_key=api_key)

    def send_structured_prompt(self, prompt: str, schema):
        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=schema
                )
            )
        except Exception as e:
            logger.error(f"Error with Gemini API: {e}")
            return None
        if not response.text:
            logger.error("No response text from Gemini API")
            return None
        return json.loads(response.text)

    def send_json_prompt(self, prompt: str):
        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=[prompt],
                config=types.GenerateContentConfig(
                    response_mime_type="application/json"
                )
            )
        except Exception as e:
            logger.error(f"Prompt: {prompt} model: {self.model_name}")
            logger.error(f"Error with Gemini API: {e}")
            return None
        if not response.text:
            logger.error("No response text from Gemini API")
            return None
        return json.loads(response.text)

    def send_prompt(self, prompt: str) -> str | None:
        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=[prompt]
            )
        except Exception as e:
            logger.error(f"Error with Gemini API: {e}")
            return None
        return response.text

    def send_with_files(self, prompt: str, files: list[bytes], file_types: list[str]) -> str | None:
        file_parts = [types.Part.from_bytes(data=file, mime_type=file_type) for file, file_type in zip(files, file_types)]
        contents = [prompt] + file_parts
        response = self.client.models.generate_content(
            model=self.model_name,
            contents=contents
        )
        return response.text
