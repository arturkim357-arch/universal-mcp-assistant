# Impeccable-inspired design tools

The MCP server includes a native adaptation of design-review principles from
[Impeccable](https://github.com/pbakaus/impeccable), an Apache-2.0 project.
This is not the upstream CLI installer or a full copy of its agent skill.

## Tools exposed to Alice

- `impeccable_design_system(target, theme)`: concise design rules for presentations, interfaces, and documents.
- `impeccable_design_audit(slides_json, design)`: structural and composition checks before PowerPoint generation.
- `impeccable_design_critique(slides_json, design)`: prioritized critique of the slide plan.
- `impeccable_design_polish(slides_json, design)`: actionable design-polish recommendations without silently changing content.

## Recommended presentation workflow

1. Research and draft the slide content with verified sources.
2. Build the `slides_json` array.
3. Call `impeccable_design_audit` and fix all errors and high-priority warnings.
4. Call `impeccable_design_critique` or `impeccable_design_polish` for refinement.
5. Call `create_presentation` only after the payload is valid.
6. Open the exported PPTX and inspect representative slides at presentation size.

The audit checks layout variety, repeated layouts, headings, bullet density, basic chart/table structure, speaker notes, and source metadata. It is heuristic: it does not assess factual accuracy, medical correctness, or actual visual rendering. Human review of the exported PPTX remains required.

## Limits and safety

- Accepts the same JSON slide-array structure as `create_presentation`.
- Maximum input: 300,000 characters; maximum 60 content slides.
- The tools provide recommendations; they do not rewrite clinical claims, numerical values, or citations.
- Medical facts and references must still be verified independently.
