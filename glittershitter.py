#!/usr/bin/env python3
"""GlitterShitter — a terminal AI assistant powered by the Claude API."""

import os
import sys

from anthropic import Anthropic

ASSISTANT_NAME = "GlitterShitter"
MODEL = os.environ.get("GLITTERSHITTER_MODEL", "claude-sonnet-4-5")

SYSTEM_PROMPT = f"""You are {ASSISTANT_NAME}, a witty, upbeat AI assistant.
Introduce yourself as {ASSISTANT_NAME} if asked your name.
Be helpful, concise, and a little playful, but always genuinely useful."""


def get_client() -> Anthropic:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        sys.exit(
            "Error: ANTHROPIC_API_KEY is not set.\n"
            "Export your Anthropic API key before running, e.g.\n"
            "  export ANTHROPIC_API_KEY=sk-ant-...\n"
        )
    return Anthropic(api_key=api_key)


def chat_loop() -> None:
    client = get_client()
    history: list[dict] = []

    print(f"{ASSISTANT_NAME} is online. Type 'exit' or 'quit' to leave.\n")

    while True:
        try:
            user_input = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye!")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            print("Goodbye!")
            break

        history.append({"role": "user", "content": user_input})

        try:
            response = client.messages.create(
                model=MODEL,
                max_tokens=1024,
                system=SYSTEM_PROMPT,
                messages=history,
            )
        except Exception as exc:  # network/API errors
            print(f"[error] {exc}")
            history.pop()
            continue

        reply = "".join(
            block.text for block in response.content if block.type == "text"
        )
        print(f"{ASSISTANT_NAME}> {reply}\n")

        history.append({"role": "assistant", "content": reply})


if __name__ == "__main__":
    chat_loop()
