# Professional presentation engine

## Purpose

The MCP server exposes a PowerPoint generator for Alice AI and other MCP clients. The generator creates editable .pptx files using python-pptx; it does not call a paid model API. Alice is responsible for researching the topic, planning the narrative, writing slide content, and passing the structured slide data to the tool.

## MCP tools

- list_presentation_designs — lists available visual themes and slide layouts.
- create_presentation — builds a PowerPoint file and returns a download URL.

The renderer creates a designed cover slide automatically, then adds up to 60 content slides. The default canvas is widescreen 16:9.

## Visual themes

- clinical — light medical palette, teal accents.
- medical_dark — dark clinical palette.
- academic — scholarly and research-oriented.
- tech — programming, software, data and engineering.
- editorial — magazine-like art direction.
- swiss — disciplined minimalist grid.
- midnight, minimal, vibrant, dark, neon, luxury, blueprint, pastel, organic, sunset, brutalist.
- auto selects a theme from the title.

Aliases: medical/healthcare → clinical; research/scientific → academic; programming/coding/software → tech; corporate → swiss; modern → midnight.

## Layout types

section, statement, bullets, cards, grid, split, comparison, process, timeline, roadmap, diagram, agenda, quote, stats, big_number, hero, image_text, callout, chart, table, matrix, references, closing.

Choose the layout based on the content rather than repeating the same layout. Use one main idea per slide and alternate between visual and textual compositions.

## JSON schema and examples

The slides_json argument is a JSON array. Each object represents one content slide. Example:

~~~json
[
  {
    "type": "section",
    "heading": "Clinical context",
    "kicker": "01 / BACKGROUND",
    "subtitle": "Why this question matters"
  },
  {
    "type": "cards",
    "heading": "Three principles",
    "columns": [
      {"title": "Assess", "text": "Define the clinical question."},
      {"title": "Verify", "text": "Check current guidance and evidence."},
      {"title": "Explain", "text": "Translate evidence into a clear decision."}
    ],
    "notes": "Speaker notes for the presenter.",
    "sources": ["Guideline title, year", "DOI or official URL"]
  },
  {
    "type": "chart",
    "heading": "Illustrative trend",
    "chart": {
      "chart_type": "line",
      "categories": ["2024", "2025", "2026"],
      "series": [{"name": "Measure", "values": [12, 16, 19]}],
      "show_values": true,
      "caption": "Use only verified numeric data."
    },
    "source": "Dataset name, year"
  },
  {
    "type": "table",
    "heading": "Comparison",
    "headers": ["Approach", "Strength", "Limitation"],
    "rows": [
      ["A", "Strength A", "Limitation A"],
      ["B", "Strength B", "Limitation B"]
    ]
  },
  {
    "type": "references",
    "heading": "Selected references",
    "references": [
      "Guideline or paper 1. DOI: ...",
      "Guideline or paper 2. Official URL: ..."
    ]
  },
  {
    "type": "closing",
    "heading": "Key conclusion",
    "subtitle": "One memorable final message"
  }
]
~~~

### Charts

A chart object supports:

- chart_type: column, bar, line, area, pie, or doughnut.
- categories: 1–24 labels.
- series: 1–5 objects with name and values; each values array must match the categories length.
- Optional show_values and caption.

Charts are native PowerPoint objects and remain editable.

### Tables

Use headers (1–7 values) and rows (1–10 rows). Each row must have exactly the same number of cells as headers. Tables remain editable.

### Speaker notes and sources

- Put presenter narration in notes or speaker_notes. It will be written into the PowerPoint Notes pane.
- Put slide-level citations in source or sources. A short source line is displayed at the bottom of the slide.
- Use a separate references slide for complete citations. The generator lays out up to six full references per page in a two-column grid; additional sources create additional bibliography slides.
- For medical content, add claim_evidence to every substantive slide. Each item must include claim, source (DOI/PMID/official URL), location (page, table, figure, guideline section), supporting_passage (a concise paraphrase of the relevant full-text passage), source_access (full_text or guideline_full_text), and status (supports or partially_supports). Partially supported statements also require qualification. Abstract-only or metadata-only evidence does not pass this gate. This ledger creates traceability; it does not prove that the paraphrase is correct.

### Images

image_url must be a publicly reachable HTTPS URL to an image. Local/private IP destinations and URLs containing credentials are rejected. When the existing generate_image tool is available and configured, Alice may create a small number of original visual assets for section and hero slides, then pass the returned URLs as image_url. Do not generate decorative images for every slide; keep data charts, tables and diagrams native/editable. Image embedding is optional; the renderer can build diagrams, charts and visual cards from native PowerPoint shapes alone.

## Automatic quality pipeline

Before export, `create_presentation` now runs two local, deterministic stages:

1. **Taste-inspired art direction** selects a profile from the chosen presentation theme. It reinforces palette, visual-material and layout-rhythm rules; medical titles also receive an explicit anatomy/clinical-accuracy constraint. It does not call an external model or rewrite slide content.
2. **Impeccable-inspired preflight** audits the slide JSON for structural and composition issues. Critical structural errors (for example, a chart without categories/series or a malformed table) stop export and return a concrete error. Warnings and suggestions are included in the successful tool response with a heuristic score.

The preflight does not silently alter facts, numbers, references, or clinical wording. A structural quality score is not a medical accuracy score. Alice is instructed to repair layout/export errors and retry up to three times without deleting evidence or weakening clinical caveats. Where the Alice environment supports slide rendering, it should inspect each rendered slide before delivery; when no rendering engine is available, it must disclose that pixel-level inspection was not performed.

After rendering, the generator performs a separate export-integrity check: it reopens the PPTX package, verifies the expected slide count, checks object geometry, detects substantial overlap between text boxes, and confirms that requested speaker notes were actually saved. Text boxes use conservative pre-fit sizing with a readable minimum and do not break long words to force a fit; if the text cannot fit, export stops and returns a concrete error instead of silently shrinking or splitting it. Compact 4–6 card grids keep an explicit vertical gutter between each card heading and its description so the overlap validator does not mistake touching text frames for a successful layout. Long 5–8-step processes automatically switch from a one-line timeline to a two-column card layout. Four to six cards use an adaptive grid. Closing slides render up to four visible takeaways; if none are supplied, the generator attempts to derive them from the closing slide's speaker notes and stops if it cannot create a meaningful visible conclusion. Chart values containing NaN or infinity are rejected.

The generator also enforces a medical claim-evidence ledger. It blocks a substantive medical slide when no claim-to-source record is supplied, when the cited source has not been read beyond metadata/abstract, when the exact passage locator is missing, or when the source does not support the stated claim. A partial match requires an explicit qualification. These are provenance and workflow gates, not an automated GRADE assessment; the model must still accurately read and interpret the cited source.

### Automatic bibliography checks

When a source contains a DOI, the generator resolves that exact DOI against Crossref before export. It compares an explicitly named first author and year against returned metadata, stops on a DOI or metadata mismatch, and adds a canonical reference to a references slide. Sources without a DOI/PMID/official URL are reported as not automatically identified. Crossref resolution verifies bibliographic metadata only: it does not prove that the linked paper's full text supports the slide claim, and it does not perform clinical evidence appraisal. Alice must still read the source, connect each claim to the relevant passage/table/guideline recommendation, and distinguish guideline recommendations from review-level statements or hypotheses.

The layout and overlap checks are structural estimates, not a pixel-perfect rendering in Microsoft PowerPoint. Actual font rendering can differ between systems. For true screenshot-based inspection on the server, a document-rendering runtime (for example LibreOffice in a container) is required; that dependency is not part of the current native Render service.

## Content and design standards for Alice

1. Clarify the audience, objective, level of detail, language, and requested slide count before planning the deck when those details materially affect the result.
2. If the user asks for a comprehensive deck but gives no slide count, use about 20–35 content slides. For a deep-dive module or substantial literature review, 30–50 can be appropriate. Always respect an explicit slide count.
3. Build a narrative arc: opening question → context → key concepts → evidence or demonstration → interpretation → practical application → limitations → takeaways → references.
4. Make each slide answer one question. Avoid walls of text. Prefer 2–5 concise points, a meaningful visual, or a single chart/table over dense paragraphs.
5. Vary layout, rhythm, scale and information density. Use section dividers, big-number slides, diagrams, comparisons, timelines and image-led slides to create a distinctive deck.
6. For medical content, verify clinical facts, recommendations, doses and numerical values against current primary sources and official guidance. Include publication year/version and DOI or official URL. Never invent references, statistics or clinical recommendations; label uncertain or illustrative material.
7. For programming content, check current official API/language documentation and version numbers. Use short readable code excerpts and diagrams for architecture, data flow and algorithms.
8. Keep labels readable when projected. Prefer concise headings and strong contrast. Do not trade legibility for decoration.
9. Do not expose identifiable patient information. Use de-identified or synthetic examples only.
10. Generate a real .pptx file for a presentation request; do not stop after returning an outline unless the user asks for an outline.

## File availability

Generated files are stored in the Render instance's temporary directory. The download URL works while that file remains on the running instance; the file can disappear after a restart or redeploy. Download the file promptly after generation.
