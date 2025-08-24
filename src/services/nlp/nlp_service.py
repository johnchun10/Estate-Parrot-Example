import logging

import concurrent.futures


from .prompts import BODY_START, BODY_END, BODY_PROMPTS, PROMPTS, START_PROMPT_BODY, END_PROMPT_BODY
from .gemini_api import GeminiAPI

logger = logging.getLogger(__name__)

class NlpService:
    def __init__(self, gemini_api: GeminiAPI):
        self.gemini_api = gemini_api
        pass

    def extract_all(self, body: str):
        prompts = BODY_PROMPTS
        outputs = {}
        
        def process_prompt(prompt):
            prompt_name = prompt["name"]
            prompt_text = prompt.get("prompt")
            prompt_schema = prompt.get("schema")
            prompt_json = prompt.get("json")
            full_prompt = prompt_text + BODY_START + body + BODY_END
            if prompt_schema is not None:
                output = self.gemini_api.send_structured_prompt(full_prompt, prompt_schema)
            elif prompt_json:
                output = self.gemini_api.send_json_prompt(full_prompt)
            else:
                output = self.gemini_api.send_prompt(full_prompt)
            return prompt_name, output
        
        # Execute all prompts asynchronously
        with concurrent.futures.ThreadPoolExecutor() as executor:
            # Start all tasks
            future_to_prompt = {
                executor.submit(process_prompt, prompt): prompt 
                for prompt in prompts
            }
            
            # Wait for each task to complete
            for future in concurrent.futures.as_completed(future_to_prompt):
                try:
                    prompt_name, output = future.result()
                    outputs[prompt_name] = output
                    logger.info(f"Prompt {prompt_name} output: {output}")
                except Exception as exc:
                    prompt = future_to_prompt[future]
                    logger.error(f'Prompt {prompt["name"]} generated an exception: {exc}')
        
        return outputs

    def summarize_pdfs(self, files: list[bytes]) -> list[str] | None:
        file_type = 'application/pdf'
        prompt = 'Summarize this document briefly.'
        def send_prompt(file):
            return self.gemini_api.send_with_files(prompt, [file], [file_type])

        with concurrent.futures.ThreadPoolExecutor() as executor:
            future_to_index = {
                executor.submit(send_prompt, file): i
                for i, file in enumerate(files)
            }

            responses = [""] * len(files)
            for future in concurrent.futures.as_completed(future_to_index):
                try:
                    i = future_to_index[future]
                    response = future.result()
                    if response is None:
                        logger.error(f"File {i} summarized to None")
                        return None
                    responses[i] = response
                except Exception as exc:
                    logger.error(f"File {i} summarized an exception: {exc}")
            return responses

    def send_prompt(self, prompt_name: str, body: str):
        prompt_text = PROMPTS[prompt_name]['prompt']
        schema = PROMPTS[prompt_name].get('schema')
        prompt_json = PROMPTS[prompt_name].get('json') or False
        full_prompt = prompt_text + START_PROMPT_BODY + body + END_PROMPT_BODY
        if schema is not None:
            output = self.gemini_api.send_structured_prompt(full_prompt, schema) or None
        elif prompt_json:
            output = self.gemini_api.send_json_prompt(full_prompt) or None
        else:
            output = self.gemini_api.send_prompt(full_prompt) or None
        return output
