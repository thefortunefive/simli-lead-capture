"""
Simli Auto lead-capture backend example.

This script demonstrates how you can use Simli's Auto API to start a
conversation session, retrieve the transcript once the session is
complete, and then send that transcript to an Airtable base.  It is
intended as a starting point for integrating a Simli avatar on your
website while capturing lead information from the conversation.

Before running this script you must set the following environment
variables:

* ``SIMLI_API_KEY`` – your Simli API key from `app.simli.com`.
* ``SIMLI_AGENT_ID`` – the identifier of the avatar/agent you created in Simli.
* ``SIMLI_LLM_API_KEY`` – (optional) an OpenAI‑compatible API key if you
  want to provide your own language model.  Leave unset to use Simli's
  default.
* ``SIMLI_TTS_API_KEY`` – (optional) a text‑to‑speech provider API key.  If
  unset, Simli will use its built‑in voice (Cartesia) for the session.
* ``AIRTABLE_API_KEY`` – your Airtable personal access token.
* ``AIRTABLE_BASE_ID`` – the ID of the Airtable base you want to insert
  the transcript into.
* ``AIRTABLE_TABLE_NAME`` – the name of the table (within the base) where
  the transcript records should be stored.

The basic flow performed by this script is:

1. Request a session token from Simli.  We set ``createTranscript`` to
   ``True`` so that Simli will store a transcript for us to fetch later.
2. Start a new interactive session using that token.  The response
   includes a ``sessionId`` which uniquely identifies this conversation.
3. Wait for the user to finish the conversation (prompting you to press
   Enter).  In a production deployment you might replace this with
   event‑based logic.
4. Fetch the transcript for the completed session via the
   ``/auto/transcript/{session_id}`` endpoint.
5. Push the transcript into Airtable using the REST API.

Note: this script makes network requests to external APIs.  Ensure
network access is available and the environment variables are set
correctly.  For security reasons, never hard‑code credentials in your
source code.
"""

import json
import os
import time
from typing import Any, Dict, Optional, Tuple

import requests


def env_or_raise(name: str, optional: bool = False) -> Optional[str]:
    """Helper to fetch an environment variable or raise if not present."""
    value = os.getenv(name)
    if value:
        return value
    if optional:
        return None
    raise RuntimeError(f"Environment variable '{name}' must be set")


class SimliAutoClient:
    """Client for interacting with Simli's Auto API."""

    def __init__(self, api_key: str, llm_key: Optional[str] = None, tts_key: Optional[str] = None) -> None:
        self.api_key = api_key
        self.llm_key = llm_key
        self.tts_key = tts_key
        self.base_url = "https://api.simli.ai"

    def create_token(self, expiry_seconds: int = 3600, create_transcript: bool = True) -> str:
        """Create a session token used to authenticate subsequent session calls.

        Args:
            expiry_seconds: Number of seconds until the token expires.
            create_transcript: Whether to instruct Simli to record the session transcript.

        Returns:
            The session token as a string.
        """
        url = f"{self.base_url}/auto/token"
        expiry_stamp = int(time.time()) + expiry_seconds
        payload: Dict[str, Any] = {
            "expiryStamp": expiry_stamp,
            "simliAPIKey": self.api_key,
            "originAllowList": ["*"],
            "createTranscript": create_transcript,
        }
        # Only include optional keys if provided
        if self.llm_key:
            payload["llmAPIKey"] = self.llm_key
        if self.tts_key:
            payload["ttsAPIKey"] = self.tts_key
        response = requests.post(url, json=payload, headers={"Content-Type": "application/json"})
        response.raise_for_status()
        data = response.json()
        # The response returns the token directly as a string
        if isinstance(data, str):
            return data
        # In some cases the token may be returned under 'token'
        token = data.get("token")
        if not token:
            raise RuntimeError(f"Unexpected token response: {data}")
        return token

    def start_session(self, agent_id: str, token: str, language: str = "en", tts_provider: Optional[str] = None,
                      create_transcript: bool = True, **extra_fields: Any) -> str:
        """Start a new Simli Auto session.

        Args:
            agent_id: The Simli agent ID to use for the session.
            token: The previously generated session token.
            language: Spoken language code (e.g. "en").
            tts_provider: Name of the TTS provider (e.g. "Cartesia" or "ElevenLabs").  If None, Simli selects a default.
            create_transcript: Whether to record the transcript for this session.
            extra_fields: Additional optional configuration fields (e.g. systemPrompt, firstMessage).

        Returns:
            The newly created session ID.
        """
        url = f"{self.base_url}/auto/start/{agent_id}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "apiKey": self.api_key,
            "language": language,
            "createTranscript": create_transcript,
        }
        if tts_provider:
            payload["ttsProvider"] = tts_provider
        # Merge extra configuration fields if provided
        payload.update(extra_fields)
        response = requests.post(url, headers=headers, json=payload)
        response.raise_for_status()
        data = response.json()
        session_id = data.get("sessionId") or data.get("session_id")
        if not session_id:
            raise RuntimeError(f"Unexpected start session response: {data}")
        return session_id

    def get_transcript(self, session_id: str, token: str) -> Dict[str, Any]:
        """Retrieve the transcript of a finished session.

        Args:
            session_id: The identifier of the Simli session.
            token: The session token.

        Returns:
            A dictionary containing transcript information.
        """
        url = f"{self.base_url}/auto/transcript/{session_id}"
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        }
        response = requests.get(url, headers=headers)
        response.raise_for_status()
        return response.json()


def send_to_airtable(base_id: str, table_name: str, api_key: str, record_fields: Dict[str, Any]) -> Tuple[int, str]:
    """Send a record to an Airtable base/table via the REST API.

    Args:
        base_id: The ID of the Airtable base.
        table_name: The name of the table within the base.
        api_key: Airtable personal access token.
        record_fields: A dictionary of fields to insert for the new record.

    Returns:
        A tuple of (HTTP status code, response body text).
    """
    url = f"https://api.airtable.com/v0/{base_id}/{table_name}"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload = {"fields": record_fields}
    response = requests.post(url, headers=headers, json=payload)
    return response.status_code, response.text


def main() -> None:
    # Load environment variables and validate
    simli_api_key = env_or_raise("SIMLI_API_KEY")
    agent_id = env_or_raise("SIMLI_AGENT_ID")
    airtable_api_key = env_or_raise("AIRTABLE_API_KEY")
    airtable_base_id = env_or_raise("AIRTABLE_BASE_ID")
    airtable_table_name = env_or_raise("AIRTABLE_TABLE_NAME")
    # Optional environment variables
    llm_key = os.getenv("SIMLI_LLM_API_KEY")
    tts_key = os.getenv("SIMLI_TTS_API_KEY")

    client = SimliAutoClient(api_key=simli_api_key, llm_key=llm_key, tts_key=tts_key)
    print("Creating Simli session token…")
    token = client.create_token(create_transcript=True)
    print(f"Session token created.\nStarting session for agent {agent_id}…")
    # You can customise these prompts; for example, have the agent ask for contact details
    system_prompt = "You are a friendly lead capture assistant. Ask the visitor for their name, email address and a brief description of their needs. Be concise and polite."
    first_message = "Hello! I'm here to help. Could you please tell me your name and email?"
    session_id = client.start_session(
        agent_id=agent_id,
        token=token,
        language="en",
        # Use Simli's default voice if no TTS key is provided
        tts_provider="Cartesia" if not tts_key else None,
        systemPrompt=system_prompt,
        firstMessage=first_message,
    )
    print(f"Session started. Session ID: {session_id}")
    print("\nThe avatar is now active. Engage with it on your website to collect lead details.")
    input("\nWhen the conversation is complete, press Enter to retrieve the transcript and store it in Airtable…")
    print("Fetching transcript…")
    transcript = client.get_transcript(session_id=session_id, token=token)
    # Compose the Airtable record.  You can tailor the fields to your base schema.
    record_fields = {
        "SessionId": session_id,
        "Transcript": json.dumps(transcript),
    }
    status_code, response_text = send_to_airtable(
        base_id=airtable_base_id,
        table_name=airtable_table_name,
        api_key=airtable_api_key,
        record_fields=record_fields,
    )
    print(f"Airtable response status: {status_code}")
    print(response_text)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Error: {exc}")