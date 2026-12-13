# Universal MCP Assistant

Starter MCP server for Alice AI's "Действуй!" mode and other MCP clients.

## Tools
- `search_web`: internet search (DuckDuckGo).
- `fetch_webpage`: extracts text from public HTML/text pages; blocks local/private IP targets.
- `calculate`: restricted arithmetic evaluator.
- `get_current_datetime`: current UTC timestamp.
- `extract_key_points`: extracts the first text paragraphs; it is not AI summarization.

## Deploy on Render
1. Create a **New Web Service** and connect this repository.
2. Use the included `render.yaml` settings (Python, `pip install -r requirements.txt`, `python server.py`).
3. After successful deployment, check `https://YOUR-SERVICE.onrender.com/health`.
4. MCP endpoint: `https://YOUR-SERVICE.onrender.com/mcp`.
5. In Alice AI, add a plugin and select **Streamable HTTP** if the additional connection settings are shown.

## Limitations and safety
- This starter has no LLM API key and does not generate AI summaries.
- No access to local files, private accounts, or patient records.
- Do not send confidential patient information, credentials, or API keys.
- Render Free services can sleep when idle.
- Successful deployment does not by itself guarantee acceptance by Alice; the MCP endpoint must be tested in Alice's plugin form.
- Not a medical device or clinical decision-support system.
