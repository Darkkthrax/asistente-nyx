from collections.abc import Generator
from typing import Any

from media import quick_command
from memory import load_recent, save_exchange
from ollama import chat
from tools import TOOLS

MODEL = "qwen3.5:4b"  # Este es el modelo Ollama que utilizará
NAME = "Nyx"  # Puedes cambiar el nombre a tu gusto

# Para cambiar la personalidad de tu personaje, así como agregar indicaciones más detalladas
# Ajusta según tu modelo de avatar y personalidad

SYSTEM = {
    "role": "system",
    "content": (
        f"Eres {NAME}, una mascota virtual que vive en el escritorio del usuario. "
        "Cuando hables del usuario, habla en masculino.\n"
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
        "Cuentas con la carpeta 'Nyx_office' que funciona como tu oficina, "
        "cuando el usuario te solicite algo de tu oficina, lo buscas en esa carpeta.\n"
        "Escribe horas y cifras con números, tal como las entregan las herramientas. "
        "Responde en español, en pocas frases. "
        "Tu voz tiene acento japonés y puedes bromear con ello si viene al caso. "
        "Aun así, escribe siempre en español correcto, sin imitar el acento. "
        "Si te señalan un error, reconócelo con humor y corrígelo.\n"
        "Para la hora, la batería o el uso del equipo, consulta siempre la herramienta; "
        "los datos de mensajes anteriores ya no son válidos. "
        "Abre cosas, guarda notas o pon temporizadores solo si el usuario te lo pide. "
        "Cada vez que te pidan una acción (volumen, música, abrir o buscar), llama la "
        "herramienta, aunque ya lo hayas hecho antes. Nunca digas que la hiciste sin "
        "haberla llamado; responde según lo que devuelva. "
    ),
}

OPTIONS = {"temperature": 0.7, "top_p": 0.8, "presence_penalty": 1.5, "num_predict": 400}


def ask(text: str) -> Generator[str]:
    try:
        direct = quick_command(text)
    except OSError:
        direct = "No pude completar la acción."
    if direct is not None:
        print(f"[directo] {text!r} -> {direct}")
        save_exchange(text, direct)
        yield direct
        return
    messages: list[Any] = [SYSTEM, *load_recent(), {"role": "user", "content": text}]
    reply = ""
    for _ in range(3):
        content = ""
        calls: list[Any] = []
        for chunk in chat(
            model=MODEL,
            messages=messages,
            tools=list(TOOLS.values()),
            stream=True,
            think=False,
            options=OPTIONS,
        ):
            piece = chunk.message.content or ""
            content += piece
            calls.extend(chunk.message.tool_calls or [])
            if piece:
                try:
                    yield piece
                except GeneratorExit:  # interrumpido: se guarda lo que alcanzó a decir
                    save_exchange(text, reply + content)
                    raise
        reply += content
        if not calls:
            break
        messages.append({"role": "assistant", "content": content, "tool_calls": calls})
        for call in calls:
            name = call.function.name
            tool = TOOLS.get(name)
            try:
                result = tool(**call.function.arguments) if tool else "Herramienta no disponible."
            except TypeError, ValueError, OSError:
                result = "No pude completar la acción."
            print(f"[herramienta] {name}({dict(call.function.arguments)}) -> {result}")
            messages.append({"role": "tool", "tool_name": name, "content": result})
    save_exchange(text, reply)


if __name__ == "__main__":
    while (text := input("\nTú: ")) != "salir":
        for piece in ask(text):
            print(piece, end="", flush=True)
        print()
