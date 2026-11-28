
# ai/client.py

from google import genai
from google.genai import types

from config import get_settings
from ai.prompts import MEDICAL_SYSTEM_PROMPT

settings = get_settings()

client = genai.Client(
    api_key=settings.gemini_api_key
)


async def ask_gemini_async(
    prompt: str,
    system: str = None,  # type: ignore
    max_tokens: int = 1000
) -> str:

    system_prompt = system or MEDICAL_SYSTEM_PROMPT

    config = types.GenerateContentConfig(
        max_output_tokens=max_tokens,
        system_instruction=system_prompt
    )

    response = await client.aio.models.generate_content(
        model="gemini-3.1-flash-lite",
        contents=prompt,
        config=config
    )

    return response.text  # type: ignore


# Quick test
if __name__ == "__main__":

    result = ask_gemini_async(
        "I am feeling pain. Can you help me understand what might be happening?"
    )

    print(result)
