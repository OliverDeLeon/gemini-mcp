"""
Servidor MCP mínimo para que Claude pueda usar Gemini como herramienta.

Herramientas:
  - ask_gemini        Pregunta de texto libre (segunda opinión, revisión, etc.)
  - search_with_google Respuesta apoyada en Búsqueda de Google, con fuentes
  - analyze_youtube   Analiza un vídeo de YouTube por URL
  - analyze_file      Sube un archivo local (PDF, vídeo, audio, imagen...) y lo analiza
  - generate_image    Genera una imagen y la guarda en disco

Variables de entorno:
  GEMINI_API_KEY      (obligatoria) clave de Google AI Studio
  GEMINI_MODEL        modelo de texto por defecto (por defecto: gemini-4-hydrogen)
  GEMINI_IMAGE_MODEL  modelo de imagen (por defecto: gemini-nano-banana-2.1)
  GEMINI_ALLOWED_DIR  única carpeta de la que analyze_file puede leer (por defecto: tu home)
  GEMINI_OUTPUT_DIR   dónde se guardan las imágenes (por defecto: ~/gemini-output)
  MCP_TRANSPORT       "stdio" (local, por defecto) o "streamable-http" (remoto)
"""

import os
import time
from datetime import datetime
from pathlib import Path

from google import genai
from google.genai import errors, types
from mcp.server.fastmcp import FastMCP, Image

# --- Configuración -----------------------------------------------------------

API_KEY = os.environ.get("GEMINI_API_KEY")
if not API_KEY:
    raise SystemExit("Falta la variable de entorno GEMINI_API_KEY")

TEXT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen")
IMAGE_MODEL = os.environ.get("GEMINI_IMAGE_MODEL", "gemini-nano-banana-2.1")
# Modelos de reserva si el principal está saturado (503) o sin cuota (429)
FALLBACK_MODELS = [m.strip() for m in os.environ.get(
    "GEMINI_FALLBACK_MODELS", "gemini-4-neon,gemini-3.8-flash").split(",") if m.strip()]
ALLOWED_DIR = Path(os.environ.get("GEMINI_ALLOWED_DIR", Path.home())).expanduser().resolve()
OUTPUT_DIR = Path(os.environ.get("GEMINI_OUTPUT_DIR", Path.home() / "gemini-output")).expanduser()
MAX_FILE_MB = 200

client = genai.Client(api_key=API_KEY)
mcp = FastMCP("gemini")


# --- Utilidades --------------------------------------------------------------

def _safe_path(path: str) -> Path:
    """Evita que se lean archivos fuera de ALLOWED_DIR (path traversal, symlinks)."""
    p = Path(path).expanduser().resolve()
    if not p.is_relative_to(ALLOWED_DIR):
        raise ValueError(f"Acceso denegado: {p} está fuera de {ALLOWED_DIR}")
    if not p.is_file():
        raise ValueError(f"No existe el archivo: {p}")
    if p.stat().st_size > MAX_FILE_MB * 1024 * 1024:
        raise ValueError(f"Archivo demasiado grande (> {MAX_FILE_MB} MB)")
    return p


def _generate(contents, config=None, model: str | None = None):
    """Llama a Gemini y, si el modelo está saturado o sin cuota, prueba los de reserva.
    Si fallan todos, devuelve error en vez de usar un modelo peor."""
    candidates = [model or TEXT_MODEL] + [m for m in FALLBACK_MODELS if m != (model or TEXT_MODEL)]
    last_error = None
    for m in candidates:
        try:
            resp = client.models.generate_content(model=m, contents=contents, config=config)
            return resp, m
        except errors.APIError as e:
            if e.code in (429, 500, 503, 504):
                last_error = e
                continue
            raise
    raise RuntimeError(f"Todos los modelos fallaron. Último error: {last_error}")


def _text(resp) -> str:
    return resp.text or "(Gemini no devolvió texto)"


# --- Herramientas ------------------------------------------------------------

@mcp.tool()
def ask_gemini(prompt: str, model: str | None = None) -> str:
    """Envía una pregunta o tarea a Gemini y devuelve su respuesta en texto.
    Útil para segundas opiniones, revisiones de código o contrastar un razonamiento."""
    resp, used = _generate(prompt, model=model)
    return f"[{used}]\n{_text(resp)}"


@mcp.tool()
def list_models() -> str:
    """Lista los modelos de Gemini disponibles para tu API key (útil cuando salen modelos nuevos)."""
    names = [m.name.removeprefix("models/") for m in client.models.list()]
    return "\n".join(sorted(names)) or "No se encontraron modelos."


@mcp.tool()
def search_with_google(query: str) -> str:
    """Responde a una pregunta usando la Búsqueda de Google de Gemini e incluye las fuentes."""
    resp, _ = _generate(
        query,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())]
        ),
    )
    out = _text(resp)
    try:
        chunks = resp.candidates[0].grounding_metadata.grounding_chunks or []
        sources = [f"- {c.web.title}: {c.web.uri}" for c in chunks if c.web]
        if sources:
            out += "\n\nFuentes:\n" + "\n".join(sources)
    except (AttributeError, IndexError, TypeError):
        pass
    return out


@mcp.tool()
def analyze_youtube(url: str, question: str = "Resume el vídeo con los puntos clave y marcas de tiempo.") -> str:
    """Analiza un vídeo público de YouTube a partir de su URL."""
    resp, used = _generate(
        types.Content(parts=[
            types.Part(file_data=types.FileData(file_uri=url)),
            types.Part(text=question),
        ]),
    )
    return f"[{used}]\n{_text(resp)}"


@mcp.tool()
def analyze_file(path: str, question: str) -> str:
    """Sube un archivo local (PDF, vídeo, audio, imagen, texto) a Gemini y responde a una pregunta sobre él.
    Ideal para documentos muy largos o vídeos."""
    p = _safe_path(path)
    uploaded = client.files.upload(file=str(p))

    # Los vídeos y audios tardan en procesarse
    while uploaded.state and uploaded.state.name == "PROCESSING":
        time.sleep(3)
        uploaded = client.files.get(name=uploaded.name)
    if uploaded.state and uploaded.state.name == "FAILED":
        return "Gemini no pudo procesar el archivo."

    try:
        resp, used = _generate([uploaded, question])
        return f"[{used}]\n{_text(resp)}"
    finally:
        # No dejar archivos tuyos en los servidores de Google más tiempo del necesario
        try:
            client.files.delete(name=uploaded.name)
        except Exception:
            pass


@mcp.tool()
def generate_image(prompt: str) -> list:
    """Genera una imagen con Gemini a partir de una descripción, la guarda en disco y la devuelve."""
    resp = client.models.generate_content(
        model=IMAGE_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(response_modalities=["TEXT", "IMAGE"]),
    )
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    results: list = []
    for i, part in enumerate(resp.candidates[0].content.parts):
        if part.inline_data and part.inline_data.data:
            ext = (part.inline_data.mime_type or "image/png").split("/")[-1]
            file = OUTPUT_DIR / f"gemini_{datetime.now():%Y%m%d_%H%M%S}_{i}.{ext}"
            file.write_bytes(part.inline_data.data)
            results.append(f"Imagen guardada en: {file}")
            results.append(Image(data=part.inline_data.data, format=ext))
        elif part.text:
            results.append(part.text)
    return results or ["Gemini no devolvió ninguna imagen."]


if __name__ == "__main__":
    mcp.run(transport=os.environ.get("MCP_TRANSPORT", "stdio"))
