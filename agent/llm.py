"""Create the Groq chat model. Kept tiny so tests can swap in a fake LLM."""
from __future__ import annotations

import os

from core.config import GROQ_MODEL


class MissingAPIKeyError(RuntimeError):
    """Raised when GROQ_API_KEY is not set in the environment / .env file."""


def get_llm(temperature: float = 0.0):
    """Return a ChatGroq model. Raises MissingAPIKeyError (without ever printing a key)."""
    if not os.getenv("GROQ_API_KEY"):
        raise MissingAPIKeyError(
            "GROQ_API_KEY is not set. Create a .env file (copy .env.example) and add your Groq key."
        )
    from langchain_groq import ChatGroq  # imported here so tests never need it

    return ChatGroq(model=GROQ_MODEL, temperature=temperature)
