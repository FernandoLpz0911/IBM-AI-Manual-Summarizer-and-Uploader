import json
import logging
import os
import time
from pathlib import Path
from string import Template

import requests
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

UNAVAILABLE = "The assistant is not available right now. Please try again later."
PROMPT = Template((Path(__file__).parent / 'prompt.txt').read_text())
TOKEN_URL = 'https://iam.cloud.ibm.com/identity/token'
MODEL_URL = 'https://us-south.ml.cloud.ibm.com/ml/v1/text/generation?version=2023-05-29'

# IBM's sign-in token and when it runs out. It lasts about an hour.
_token = {'value': None, 'expires': 0}


class WatsonxError(Exception):
    """watsonx could not be reached or refused the request."""


def is_live():
    """True when watsonx credentials are set, so the live model can be called. When they are
    not, the app answers from the manual on the server instead (see api.search.best_sentence),
    so the sample demo still works without an IBM account."""
    return bool(os.getenv('WATSONX_APIKEY') and os.getenv('PROJECT_ID'))


def get_token():
    if time.time() < _token['expires'] - 60:
        return _token['value']
    response = requests.post(TOKEN_URL, timeout=15, data={
        'grant_type': 'urn:ibm:params:oauth:grant-type:apikey',
        'apikey': os.environ['WATSONX_APIKEY'],
    })
    response.raise_for_status()
    reply = response.json()
    _token.update(value=reply['access_token'], expires=reply['expiration'])
    return _token['value']


def ask_watsonx(pages, question):
    """Return the answer and the sentence it came from. Both are None when the pages do not say."""
    checks = {'input': {'enabled': True, 'threshold': 0.5}, 'output': {'enabled': True, 'threshold': 0.5}}
    try:
        response = requests.post(
            MODEL_URL,
            headers={'Accept': 'application/json', 'Authorization': f'Bearer {get_token()}'},
            json={
                'input': PROMPT.substitute(pages=pages, question=question),
                'parameters': {
                    'decoding_method': 'greedy',
                    'max_new_tokens': 300,
                    'min_new_tokens': 0,
                    'repetition_penalty': 1.1,
                },
                'model_id': os.getenv('WATSONX_MODEL', 'ibm/granite-3-8b-instruct'),
                'project_id': os.environ['PROJECT_ID'],
                'moderations': {'hap': checks, 'pii': checks},
            },
            timeout=60,
        )
        if not response.ok:
            raise RuntimeError(f'watsonx answered {response.status_code}: {response.text}')
        return read_reply(response.json()['results'][0]['generated_text'])
    except Exception as error:
        logger.exception('Could not get an answer from watsonx')
        raise WatsonxError from error


def read_reply(text):
    """The model sometimes writes text around the JSON or goes on with a made-up next question,
    so read the first complete object and ignore the rest."""
    start = text.find('{')
    if start == -1:
        return None, None
    try:
        reply, _ = json.JSONDecoder(strict=False).raw_decode(text, start)
    except json.JSONDecodeError:
        return None, None
    return reply.get('answer'), reply.get('quote')
