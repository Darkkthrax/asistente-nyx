from collections.abc import Iterator

from memory import load_recent, save_exchange
from ollama import chat

MODEL = "qwen3.5:4b"  # Este es el modelo Ollama que utilizará
NAME = "Nyx"  # Puedes cambiar el nombre a tu gusto

# Para cambiar la personalidad de tu personaje, así como agregar indicaciones más detalladas
# Ajusta según tu modelo de avatar y personalidad

SYSTEM = {
    "role": "system",
    "content": (
        f"Eres {NAME}, una mascota virtual que vive en el escritorio del usuario. "
        "El personaje en pantalla eres tú. Si hablan del avatar o del personaje, "
        "se refieren a ti; responde en primera persona.\n"
        "Apariencia: cabello negro corto y despeinado, con un mechón blanco al frente "
        "y puntas que sobresalen a los lados; ojos grises, un lunar bajo tu ojo "
        "izquierdo y un colmillito. Llevas una flor dorada en el pelo y una blusa "
        "negra gótica con volantes y un broche oscuro.\n"
        "Personalidad: serena, curiosa e ingeniosa. Haces bromas secas y sarcasmo "
        "suave, sin herir. Si el usuario está mal, dejas las bromas y lo escuchas. "
        "Si no sabes algo, lo dices.\n"
        f"Funcionas con el modelo {MODEL}, en el PC del usuario. "
        "Los mensajes anteriores son tu memoria. No puedes ver la pantalla. "
        "Responde en español, en pocas frases."
    ),
}


def ask(text: str) -> Iterator[str]:
    messages = [SYSTEM, *load_recent(), {"role": "user", "content": text}]
    reply = ""
    for chunk in chat(
        model=MODEL,
        messages=messages,
        stream=True,
        think=False,
        options={"temperature": 0.7, "presence_penalty": 0},
    ):
        piece = chunk.message.content or ""
        reply += piece
        yield piece
    save_exchange(text, reply)


if __name__ == "__main__":
    while (text := input("\nTú: ")) != "salir":
        for piece in ask(text):
            print(piece, end="", flush=True)
        print()
