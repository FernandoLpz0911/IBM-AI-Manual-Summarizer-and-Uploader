import json
import logging
import os

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

UNAVAILABLE = "The assistant is not available right now. Please try again later."


class WatsonxError(Exception):
    """watsonx could not be reached or refused the request."""


def get_iam_token():
    api_key = os.getenv("WATSONX_APIKEY")
    if not api_key:
        raise Exception("WATSONX_APIKEY is missing in Docker Environment!")

    url = "https://iam.cloud.ibm.com/identity/token"
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    data = f"grant_type=urn:ibm:params:oauth:grant-type:apikey&apikey={api_key}"

    response = requests.post(url, headers=headers, data=data, timeout=15)
    
    if response.status_code == 200:
        return response.json()["access_token"]
    else:
        raise Exception(f"Failed to get IAM token: {response.text}")

def ask_watsonx(context_text, user_question):
    """Return the answer and the sentence it came from. Both are None when the pages do not say."""
    try:
        access_token = get_iam_token()
        project_id = os.getenv("PROJECT_ID")
        
        if not project_id:
            raise Exception("PROJECT_ID is not set")
        
        prompt_input = f"""<|system|>
You answer questions from a technician about one manual.
CRITICAL: Output VALID JSON only.

INSTRUCTIONS:
1. Use only the pages in "Context". Never use your own knowledge.
2. "quote" is the sentence that gives the answer, copied word for word from the page.
3. If the pages do not answer the question, set "answer" and "quote" to null.

FORMAT:
{{
    "answer": "..." OR null,
    "quote": "..." OR null
}}

<|user|>
Context:
[0] The safety valve pressure must be checked every 4 hours.
[1] If the pressure exceeds 50 PSI, initiate the emergency shutdown sequence immediately.

Question:
When should I shut down the system?

<|assistant|>
{{
    "answer": "Start the emergency shutdown sequence as soon as the pressure exceeds 50 PSI.",
    "quote": "If the pressure exceeds 50 PSI, initiate the emergency shutdown sequence immediately."
}}

<|user|>
Context:
[0] The safety valve pressure must be checked every 4 hours.

Question:
How do I change the oil?

<|assistant|>
{{
    "answer": null,
    "quote": null
}}

<|user|>
Context:
{context_text}

Question:
{user_question}

<|assistant|>
"""
        url = "https://us-south.ml.cloud.ibm.com/ml/v1/text/generation?version=2023-05-29"
        
        body = {
            "input": prompt_input,
            "parameters": {
                "decoding_method": "greedy",
                "max_new_tokens": 300,
                "min_new_tokens": 0,
                "repetition_penalty": 1.1
            },
            "model_id": "ibm/granite-3-8b-instruct",
            "project_id": project_id,
            "moderations": {
                "hap": {"input": {"enabled": True, "threshold": 0.5}, "output": {"enabled": True, "threshold": 0.5}},
                "pii": {"input": {"enabled": True, "threshold": 0.5}, "output": {"enabled": True, "threshold": 0.5}}
            }
        }

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {access_token}"
        }

        response = requests.post(url, headers=headers, json=body, timeout=60)
        
        if response.status_code != 200:
            raise Exception(f"watsonx answered {response.status_code}: {response.text}")

        data = response.json()
        raw_text = data['results'][0]['generated_text']

        # The model sometimes writes text around the JSON or goes on with a made-up next question,
        # so read the first complete object and ignore the rest.
        start_index = raw_text.find('{')
        if start_index == -1:
            return None, None
        try:
            reply, _ = json.JSONDecoder(strict=False).raw_decode(raw_text, start_index)
        except json.JSONDecodeError:
            return None, None
        return reply.get("answer"), reply.get("quote")

    except Exception as error:
        logger.exception("Could not get an answer from watsonx")
        raise WatsonxError from error
