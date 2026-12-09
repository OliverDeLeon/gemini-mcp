# gemini-mcp

Servidor MCP mínimo que expone Gemini como herramienta para Claude (app de escritorio o Claude Code).

## Herramientas

| Herramienta | Para qué |
|---|---|
| `ask_gemini` | Segunda opinión, revisión de código, contrastar razonamientos |
| `search_with_google` | Respuestas con Búsqueda de Google y fuentes |
| `analyze_youtube` | Resumir o preguntar sobre un vídeo de YouTube |
| `analyze_file` | Analizar PDFs largos, vídeos, audios o imágenes locales |
| `generate_image` | Generar imágenes (se guardan en `~/gemini-output`) |
| `list_models` | Ver qué modelos tiene disponibles tu API key |

## 1. Requisitos

- Python 3.10 o superior
- Una API key gratuita de [Google AI Studio](https://aistudio.google.com/apikey)

```bash
pip install "mcp<2" google-genai
```

(O usa `uv` y sáltate este paso; mira la configuración de abajo.)

## 2. Conectarlo a Claude Desktop

Edita `claude_desktop_config.json`:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`

```json
{
  "mcpServers": {
    "gemini": {
      "command": "python",
      "args": ["/RUTA/ABSOLUTA/gemini-mcp/server.py"],
      "env": {
        "GEMINI_API_KEY": "TU_API_KEY",
        "GEMINI_ALLOWED_DIR": "/RUTA/A/TU/CARPETA/DE/TRABAJO"
      }
    }
  }
}
```

Con `uv` (instala las dependencias por su cuenta):

```json
"command": "uv",
"args": ["run", "--with", "mcp<2", "--with", "google-genai", "/RUTA/ABSOLUTA/gemini-mcp/server.py"]
```

Reinicia Claude Desktop. Las herramientas de Gemini deberían aparecer en el menú de herramientas.

## 3. Conectarlo a Claude Code

```bash
claude mcp add gemini -e GEMINI_API_KEY=TU_API_KEY -- python /RUTA/ABSOLUTA/gemini-mcp/server.py
```

## Configuración opcional

| Variable | Por defecto | Notas |
|---|---|---|
| `GEMINI_MODEL` | `gemini-4-hydrogen` | Modelo general por defecto de Google (dic. 2026). Si te da error de cuota, prueba `gemini-3.5-flash-lite` (más barato) o `gemini-4-neon` (más potente) |
| `GEMINI_IMAGE_MODEL` | `gemini-nano-banana-2.1` | Para 4K y maquetación: `gemini-3-pro-image`. El nivel gratuito de la API no permite generar imágenes: hace falta activar la facturación |
| `GEMINI_FALLBACK_MODELS` | `gemini-4-neon,gemini-3.8-flash` | Modelos de reserva si el principal está saturado (503) o sin cuota (429). Si fallan todos, devuelve el error en vez de usar un modelo peor |
| `GEMINI_ALLOWED_DIR` | tu home | Única carpeta que `analyze_file` puede leer |
| `GEMINI_OUTPUT_DIR` | `~/gemini-output` | |
| `MCP_TRANSPORT` | `stdio` | `streamable-http` para desplegarlo en remoto |

Si salen modelos nuevos, pídele a Claude que use la herramienta `list_models` para ver cuáles tiene disponibles tu API key.

## Seguridad

- **La API key** solo vive en la config local. No la subas a GitHub: añade la config a `.gitignore`.
- **`analyze_file`** resuelve rutas y symlinks y rechaza cualquier cosa fuera de `GEMINI_ALLOWED_DIR` (contra path traversal). Limítalo a una carpeta de trabajo, no a todo el home.
- **Los archivos subidos** a Gemini se borran de los servidores de Google justo después de analizarlos.
- **Nivel gratuito:** Google puede usar los datos enviados para mejorar sus productos. No mandes nada confidencial sin activar la facturación.
- **Modo remoto (`streamable-http`):** el servidor **no tiene autenticación**. Cualquiera que tenga la URL podría gastar tu cuota. Ponlo detrás de un proxy con autenticación (por ejemplo OAuth o Cloudflare Access) antes de exponerlo.
- **Prompt injection:** el contenido que devuelve Gemini (webs, vídeos, documentos) puede traer instrucciones maliciosas. Claude lo trata como datos, no como órdenes.
