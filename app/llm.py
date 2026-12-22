from collections.abc import Iterator

from ollama import chat

MODEL = "qwen3.5:4b"
history: list[dict[str, str]] = [
    {"role": "system", "content": "Responde en español, de forma breve y natural."}
]


def ask(text: str) -> Iterator[str]:
    history.append({"role": "user", "content": text})
    reply = ""
    for chunk in chat(model=MODEL, messages=history, stream=True, think=False):
        piece = chunk.message.content or ""
        reply += piece
        yield piece
    history.append({"role": "assistant", "content": reply})


if __name__ == "__main__":
    while (text := input("\nTú: ")) != "salir":
        for piece in ask(text):
            print(piece, end="", flush=True)
        print()
