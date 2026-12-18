---
name: pptx
description: "Use whenever a .pptx or .potx file is mentioned, created, read, edited, converted, combined, split, or reviewed. Covers slide planning, content, source verification, editable PowerPoint construction, speaker notes, tables, charts, QA, and delivery."
version: 1.0.0
license: Original workflow authored for Universal MCP Assistant
---

# PPTX — PowerPoint authoring and review

Use this skill whenever a PowerPoint file is part of the task. The goal is a complete, editable presentation, not merely an outline.

## Routing in Alice

1. Use `list_presentation_designs` when the user has not specified a visual direction.
2. Use `create_presentation` to build the editable 16:9 PowerPoint. It accepts a JSON array of slide objects in `slides_json`.
3. Use `impeccable_design_audit` and `impeccable_design_critique` for a separate quality pass when appropriate.
4. Use `download_presentation` only when a user needs the generated file again. The creation tool normally returns the download URL.
5. Do not claim that a pixel-level visual review was performed unless the deck was actually rendered and every slide inspected.

## Planning

- Confirm audience, purpose, desired length, language, and whether the user wants a lecture, report, pitch, training deck, or case presentation.
- Build a narrative: problem/context → evidence → interpretation → decision/implications → conclusion.
- One main message per slide. Vary layouts; avoid repetitive bullet-only slides.
- Prefer diagrams, tables, timelines, process flows, and charts when they communicate more clearly than prose.
- Use speaker notes for explanatory detail that would overload the slide, but do not hide essential conclusions in notes.

## Content and evidence

- Never invent facts, statistics, citations, quotations, sample sizes, dates, or clinical recommendations.
- Keep source statements, units, denominators, uncertainty, and caveats intact.
- Separate observed results from interpretation and recommendations.
- For medical or scientific decks, use primary research, official guidelines, and authoritative sources. Verify DOI/PMID metadata and the actual claim support separately; a valid DOI alone does not prove a claim.
- Every material clinical/scientific claim must have a traceable source and locator (page, section, table, figure, or paragraph). If full text is unavailable, state that limitation and do not present an abstract-only inference as full-text verified.
- Preserve conflicting evidence and limitations. Never remove caveats merely to pass an automated audit.
- Use consistent citation style and include readable references.

## Visual design

- Use a clear hierarchy: title, key message, evidence/visual, source.
- Keep body text readable; shorten copy or split a dense slide rather than shrinking type excessively.
- Maintain consistent grid, alignment, spacing, color semantics, and typography.
- Ensure adequate contrast and accessible chart labels. Do not encode meaning by color alone.
- Tables should have concise headers, consistent units, and readable row density.
- Charts must use accurate scales, labels, legends, and units. Never infer missing values or fabricate data.
- Use images only when they add information; cite or identify their source where required.

## PowerPoint QA

Before delivery:
- Reopen/validate the exported PPTX and confirm it is not corrupt.
- Check slide count, order, titles, notes, references, and editable objects.
- Check for text overflow, clipping, overlaps, off-slide objects, unreadable font sizes, broken tables, and inconsistent alignment.
- Verify every chart value against its source data.
- Confirm that all references resolve and metadata match.
- If rendering is available, export to PDF/images and inspect every slide at presentation size. Fix defects and rerender.
- If rendering is unavailable, report structural checks separately from visual inspection.
- Never state “no overlap” or “visually checked” based only on a generated score or text-only export.

## Medical presentation safeguards

- Scope algorithms and recommendations to the population and etiology actually covered by the cited guideline.
- Distinguish strong recommendations, conditional recommendations, consensus statements, observational associations, and low-certainty evidence.
- Do not turn one cohort or case series into a universal standard of care.
- Do not present a differential diagnosis as a confirmed diagnosis.
- Include clinically relevant contraindications, safety caveats, and follow-up requirements when supported by sources.

## Supported MCP payload

Each element in `slides_json` is one slide object. Common fields include:
`heading`, `type`, `kicker`, `subtitle`, `bullets`, `takeaways`, `columns`, `steps`, `claim_evidence`, `left`, `right`, `quote`, `stats`, `chart`, `headers`, `rows`, `references`, `sources`, and `notes`.

Supported slide types include:
`section`, `statement`, `bullets`, `cards`, `grid`, `split`, `comparison`, `process`, `timeline`, `roadmap`, `diagram`, `agenda`, `quote`, `stats`, `big_number`, `hero`, `image_text`, `callout`, `chart`, `table`, `matrix`, `references`, and `closing`.

Use the exact schema described by the live `create_presentation` tool. If a field is unsupported, do not silently assume it will be rendered.

## Boundaries

This is an independently authored workflow for Alice's MCP presentation engine. It is not copied from or derived from Anthropic's restricted PPTX skill. It does not grant permission to run arbitrary shell commands or upload user files to external services.
