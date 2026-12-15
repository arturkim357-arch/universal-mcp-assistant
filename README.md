# Universal MCP Assistant

MCP server for Alice AI's "Действуй!" mode and other MCP clients.

## Tools

### General
- `search_web`: internet search (DuckDuckGo).
- `fetch_webpage`: extracts text from public HTML/text pages; blocks local/private IP targets.
- `calculate`: restricted arithmetic evaluator.
- `get_current_datetime`: current UTC timestamp.
- `extract_key_points`: extracts text paragraphs; it is not AI summarization.

### Research
- Multi-source scholarly search across OpenAlex, Crossref, Europe PMC and the web.
- Source reading and research workspace tools.
- PubMed/DOI identity checks, evidence audits and numeric-data audits.

### Free-tier model router
- `model_router_status`: shows configured providers and model IDs without exposing keys.
- `ask_ai_model`: sends a prompt to one provider or automatically tries configured providers.
- `compare_ai_models`: compares two or three provider responses (uses each provider's quota).

Supported providers:
- OpenRouter: OpenAI-compatible endpoint; default model `openrouter/free`.
- Groq: OpenAI-compatible endpoint; default model `openai/gpt-oss-120b`.
- Gemini API: native Gemini endpoint; default model `gemini-3.5-flash-lite`.

Free availability and model IDs can change. A configured API key does not guarantee a free quota or access to the default model. Check each provider's own console and terms before use. Do not send patient-identifiable, confidential, or otherwise sensitive information to third-party model APIs.

## Configure provider keys on Render

In the Render service's **Environment** settings, add one or more API keys:

| Variable | Provider | Optional model override |
| --- | --- | --- |
| `OPENROUTER_API_KEY` | OpenRouter | `OPENROUTER_MODEL` |
| `GROQ_API_KEY` | Groq | `GROQ_MODEL` |
| `GEMINI_API_KEY` | Google Gemini API | `GEMINI_MODEL` |

Never put API keys in GitHub files, source code, chat messages, or screenshots. Add the key as a secret environment variable in Render. For the zero-cost starting setup, configure only one provider first; you can add the others later.

After deployment:
1. Call `model_router_status` to confirm that the key is detected (the key itself is never returned).
2. Call `ask_ai_model` with provider `auto` and a harmless test prompt.
3. If the provider rejects the default model, set its model override to an ID currently available in that provider's free tier.

## Deploy on Render

1. Connect this repository to a Render Web Service.
2. Use `render.yaml` (Python, `pip install -r requirements.txt`, `python server.py`).
3. Check `https://YOUR-SERVICE.onrender.com/health`.
4. MCP endpoint: `https://YOUR-SERVICE.onrender.com/mcp`.
5. In Alice AI, add the plugin using the transport supported by the current Alice integration.

## Limitations and safety

- The model router is a connector to external model APIs; it does not replace Alice's underlying model.
- Free API plans have rate limits, may change, and do not provide an uptime guarantee.
- This server does not have access to local files, private accounts, or patient records.
- Do not send confidential patient information, credentials, or API keys.
- Render Free services can sleep when idle.
- Successful deployment does not by itself guarantee acceptance by Alice; test the MCP endpoint in Alice's plugin form.
- Not a medical device or clinical decision-support system.
