from collections.abc import Iterator

from memory import load_recent, save_exchange
from ollama import chat

MODEL = "qwen3.5:4b"
SYSTEM = {"role": "system", "content": "Responde en español, de forma breve y natural."}


def ask(text: str) -> Iterator[str]:
    messages = [SYSTEM, *load_recent(), {"role": "user", "content": text}]
    reply = ""
    for chunk in chat(model=MODEL, messages=messages, stream=True, think=False):
        piece = chunk.message.content or ""
        reply += piece
        yield piece
    save_exchange(text, reply)


if __name__ == "__main__":
    while (text := input("\nTú: ")) != "salir":
        for piece in ask(text):
            print(piece, end="", flush=True)
        print()
