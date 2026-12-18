# Universal MCP Assistant

MCP server for Alice AI's "Действуй!" mode and other MCP clients.

## Tools

### General
- `search_web`: internet search (DuckDuckGo).
- `fetch_webpage`: extracts text from public HTML/text pages; blocks local/private IP targets.
- `calculate`: restricted arithmetic evaluator.
- `get_current_datetime`: current UTC timestamp.
- `extract_key_points`: extracts text paragraphs; it is not AI summarization.

### Agent skills
- `find_skills`: searches the skills.sh directory for reusable agent skills and returns source links and install commands.
- `find_skills_guide`: returns the discovery, source-review and safety workflow.
- MCP-native adaptation of Vercel's public Find Skills workflow. It discovers and guides; it does not write into Alice's private runtime or install third-party code automatically.

### Research
- Multi-source scholarly search across OpenAlex, Crossref, Europe PMC and the web.
- Source reading and research workspace tools.
- PubMed/DOI identity checks, evidence audits and numeric-data audits.

### Healthcare Public Data (MCP-native)

Read-only connectors to official U.S. public healthcare APIs; this is not the original OpenAI Healthcare Public Data plugin.

- `healthcare_pubmed_search`: PubMed / NCBI E-utilities.
- `healthcare_trials_search`: ClinicalTrials.gov API v2.
- `healthcare_drug_lookup`: RxNorm and DailyMed.
- `healthcare_fda_search`: openFDA drug labels or adverse-event reports.
- `healthcare_cms_coverage_search`: CMS Medicare Coverage Database NCD report.
- `healthcare_cms_open_data_search`: CMS public data catalog.
- `healthcare_care_compare_search`: CMS Provider Data Catalog used for Medicare Care Compare.
- `healthcare_npi_lookup`: NPPES NPI Registry API 2.1.
- `healthcare_public_data_guide`: source directory and usage limitations.

All connectors call public APIs directly using the existing `requests` dependency; no new API keys or paid services are required. Results include source identifiers/URLs where available. CMS/NPI/Care Compare information describes the U.S. system and must not be presented as Russian regulation or clinical guidance. A registry record, safety report, trial registration or search hit is not proof of efficacy, causality, licensing or quality. Never submit patient names, dates of birth, record numbers or other identifiable patient information. This integration does not access EHRs or private patient records.

### Presentations
- `list_presentation_designs`: lists visual themes and slide compositions.
- `create_presentation`: creates editable 16:9 PowerPoint files with up to 60 content slides plus a cover.
- Supports native editable charts and tables, process diagrams, timelines, cards, comparison slides, speaker notes, source footnotes, and references slides.
- Uses `python-pptx`; no paid AI API is required for file generation. Public HTTPS image URLs are optional; vector shapes and native PowerPoint objects can be used without external images.
- Generated files are served from the running Render instance's temporary storage. Download the file promptly; links can expire after an instance restart.

### Design quality (Impeccable-inspired)
- `impeccable_design_system`: returns practical design-system rules for presentations, interfaces and documents.
- `impeccable_design_audit`: checks slide JSON structure, density, layout variety, notes and source metadata before generation.
- `impeccable_design_critique`: prioritizes design issues.
- `impeccable_design_polish`: returns targeted polish actions without silently rewriting content.
- This is an MCP-native adaptation of principles from the Apache-2.0 Impeccable project, not its complete upstream CLI/agent-skill installer. Automated checks are heuristic and do not verify factual or medical accuracy.

### Creative direction and motion (Taste + Animate-inspired)
- `taste_design_direction`: turns a brief into an art direction and coherent design-system rules; supports web, product, dashboard, presentations, documents, brand, images and medical visuals.
- `taste_design_critique`: critiques a written design brief/specification and prioritizes improvements; it does not claim to inspect screenshots or run a browser.
- `animate_motion_plan`: decides whether motion is justified, then proposes implementation principles and accessible CSS guidance with hover gating and reduced-motion handling.
- These are MCP-native adaptations inspired by the MIT-licensed public projects [Taste Skill](https://github.com/Leonxlnx/taste-skill) and [Emil Kowalski's skills](https://github.com/emilkowalski/skills). They do not install upstream CLIs, scripts, image libraries or browser checkers, and do not claim full feature parity.
- For medical visuals, anatomical accuracy and legibility take priority over decorative effects. PowerPoint slides are static; motion guidance applies to web/UI/video implementations unless an animation-capable output is separately requested.

### Zero-cost-first multi-model router
- `model_router_status`: shows configured providers without exposing keys.
- `list_free_ai_models`: fetches the live OpenRouter catalog and lists models with $0 input and output pricing.
- `ask_ai_model`: strict `auto` mode uses only OpenRouter's `openrouter/free` router. Groq/Gemini can be called only when explicitly selected; account billing settings and free quotas may vary.
- `compare_ai_models`: compares two or three provider APIs, or two/three explicitly named OpenRouter models after checking their current catalog price is $0.

OpenRouter's free router automatically selects a currently available free model and can select among different model families (for example DeepSeek, Qwen, Llama, Gemma or NVIDIA models when a free endpoint is listed). The catalog changes over time. A specific Claude or OpenAI/ChatGPT proprietary model is not guaranteed to have a free API endpoint; the router will not pretend that a similarly named open model is Claude or GPT. If a Claude/GPT-family free variant appears in the live catalog, it can be selected only after the $0 price check.

**Important:** this provides free/open models and provider free tiers, not free access to every proprietary model. Claude API and OpenAI API are normally billed separately from consumer subscriptions. Groq/Gemini quotas and terms depend on the account and may change. The OpenRouter free tier has request limits and models can become unavailable. No software can guarantee unlimited free inference.

## Configure provider keys on Render

Recommended minimum setup: add `OPENROUTER_API_KEY` as a secret environment variable in Render. This enables the live free-model catalog and the `openrouter/free` route. Automatic mode deliberately does not call Groq/Gemini, because their account-level billing configuration cannot be verified by this server.

Optional additional free-tier fallbacks:

| Variable | Provider | Optional model override |
| --- | --- | --- |
| `GROQ_API_KEY` | Groq free tier, subject to account limits | `GROQ_MODEL` |
| `GEMINI_API_KEY` | Google Gemini free tier, subject to account limits | `GEMINI_MODEL` |

Do not add paid provider keys or paid model IDs if the requirement is strictly zero spend. For OpenRouter, explicit model selection is rejected unless the live catalog confirms $0 prompt and completion pricing (or the ID is a `:free` variant). The automatic route uses `openrouter/free`.

Never put API keys in GitHub files, source code, chat messages, or screenshots. Add keys only as secret environment variables in Render. Do not send patient-identifiable, confidential, or otherwise sensitive medical information to third-party model APIs.

After deployment:
1. Call `model_router_status` to confirm which keys are detected.
2. Call `list_free_ai_models` to inspect currently free model IDs.
3. Call `ask_ai_model` with provider `auto` and a harmless test prompt.
4. To compare free models, pass 2–3 catalog model IDs to `compare_ai_models` using its `models` argument. Groq/Gemini are not part of strict zero-spend auto routing.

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

### Independent Public OSINT

- `osint_public_username_search`: searches public search-engine-indexed pages for usernames across selected platforms.
- `osint_public_email_search` and `osint_public_phone_search`: search exact public web mentions only.
- `osint_domain_recon`: passive DNS, RDAP, Certificate Transparency and public HTTP security headers.
- `osint_domain_public_artifacts`: certificate-derived hostnames and historical public URLs from Wayback CDX.
- `osint_domain_security_files`: reads public `security.txt` and `robots.txt`.
- `public_osint_guide`: sources, limits and safe-use guidance.

This is an independent passive public-source implementation, not a feature-equivalent Blackbird clone. It does not bundle third-party OSINT source code, access private accounts, bypass authentication, extract credentials, exploit vulnerabilities or scan ports. Results are leads, not identity verification. Domain checks reject local and non-public IP destinations.

## Installed agent skills for Alice

Project-level skills are bundled under `skills/` and exposed through MCP tools:
- `list_installed_agent_skills` — lists installed skills.
- `read_installed_agent_skill(skill_name, reference_path?)` — loads a skill or an approved reference file.
- `ui_ux_pro_max_search(query, domain?, stack?, max_results?)` — searches the local UI/UX Pro Max BM25 catalog.
- `ui_ux_pro_max_design_system(query, project_name?, variance?, motion?, density?)` — generates a non-persisted design-system recommendation.
- `ui_ux_pro_max_guide` — describes the local catalog.

Installed: Frontend Slides (MIT), UI/UX Pro Max (MIT), Impeccable (Apache-2.0), Humanizer (MIT), and an original project-authored PPTX workflow. Third-party skill documents are accompanied by their license files and source attribution. Shell scripts and external deployment actions are not executed by the MCP skill reader. PPTX authoring routes to the existing editable PowerPoint engine; Impeccable routes to the existing design-review MCP tools.
