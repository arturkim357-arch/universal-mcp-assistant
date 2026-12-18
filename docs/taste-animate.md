# Taste and Animate integrations

This project exposes small MCP-native adaptations of two open design skill projects.

## Taste-inspired tools

### `taste_design_direction`
Inputs:
- `brief` — what is being designed and for whom.
- `medium` — `web`, `product`, `dashboard`, `presentation`, `document`, `brand`, `image`, or `medical_visual`.
- `design_variance`, `motion_intensity`, `visual_density` — integer dials from 1 to 10.
- `constraints` — brand, platform, audience, accessibility or clinical constraints.

Returns a structured art direction: purpose, visual idea, hierarchy, system rules, medium-specific priorities and a pre-flight checklist.

### `taste_design_critique`
Reviews a written design brief or specification against clarity, hierarchy, composition, typography, color, materials, accessibility and function. It must not claim to have seen a screenshot or run a browser test when only text was provided.

## Animate-inspired tool

### `animate_motion_plan`
Inputs:
- `component`, `interaction`
- `frequency`: `keyboard_or_100_daily`, `frequent`, `occasional`, `rare`, `unknown`
- `purpose`: `auto`, `feedback`, `spatial`, `state`, `continuity`, `explanation`, `delight`
- `existing_motion_tokens` — optional project tokens, which take priority over defaults.
- `reduced_motion` — defaults to true.

The tool rejects unnecessary motion for keyboard actions and very frequent interactions, favors CSS for simple transitions, transform/opacity for performance, hover/pointer gating, and reduced-motion support. It provides reference timings and curves, not a substitute for checking the actual project's tokens and testing motion on devices.

## Recommended Alice workflow

1. Call `taste_design_direction` before designing a new site, deck, document or visual.
2. Build the first draft in the requested medium.
3. Call `taste_design_critique` on the design description or slide/page plan. For real visual QC, inspect the exported result or screenshots separately.
4. For interactive web/UI elements, call `animate_motion_plan` only when motion has a user-facing purpose.
5. Keep medical facts and anatomical detail separately source-verified; these design tools do not verify clinical accuracy.

## Scope and attribution

Inspired by:
- [Taste Skill](https://github.com/Leonxlnx/taste-skill), MIT.
- [Emil Kowalski's skills](https://github.com/emilkowalski/skills), MIT.

This repository contains independent MCP adaptations of selected design principles. It does not vendor the upstream skill packages, scripts, reference assets, or CLI installers and does not claim complete feature parity.
