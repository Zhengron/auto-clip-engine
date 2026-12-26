# auto_clip Architecture

## Adaptive Incoming Update

The incoming route now bypasses legacy profile, storyboard and style-matrix selection entirely. Source copy creates reading-time events, source durations determine feasible shot counts, and incoming_style resolves a source-traceable palette using sampled selected-material measurements. Rendering records actual style parameters and glyph bounds. This is coarse background adaptation; product semantics, temporal local contrast and additional style primitives remain open. The Web standard action invokes this same CLI.

## Incoming Production Slice (2026-09-07)

`incoming.py` accepts a video directory plus supplied TXT/MD/DOCX copy without a pre-registered client. `incoming_copy.py` preserves source sentences and creates task-scoped configuration; `incoming_timeline.py` schedules video cuts independently from persistent text events. The existing production renderer and draft exporter remain shared. This slice does not yet provide complete product-semantic matching or background-aware style selection; manifests explicitly request human semantic review. See `INCOMING_PRODUCTION.md`.

## Product Boundary

`auto_clip` is the general video-production engine. Reference samples are calibration inputs, not the product boundary. Client-specific business facts, allowed style atoms, semantic dictionaries, music paths and safety constraints belong in `profiles/<client_id>/profile.json`; the engine must not add client-name branches.

The delivery target is an automatically rendered review MP4 plus a structurally editable Jianying draft that a human editor can finish rather than rebuild.

## Production Pipeline

```text
client profile + business brief + material tree
  -> copy_generator: atom extraction and controlled copy combinations
  -> material_intake: recursive screening, category/privacy inference, risk grading
  -> style_matrix: cartesian style recipes, scoring and seeded selection
  -> storyboard_planner: semantic copy-to-visual matching and rhythm allocation
  -> layout_atoms / generic overlays / transition_engine / audio_effects
  -> MP4 + manifest + Jianying draft
  -> acceptance_gate
```

## Core Contracts

1. Copy is assembled from independent role atoms. Exact or substring-equivalent copy cannot repeat within one package. Multiple outputs minimize reused atoms and use a stable seed when supplied.
2. Material intake supports flat folders and categorized trees. Standard production scans a seeded subset of up to the client profile's `material_scan_limit`; source path, inferred shot type, location and privacy state are preserved in every `ScreenResult`.
3. Unblurred customer-site material is excluded before storyboard planning. Unverified privacy and `needs_review` quality states are recorded as manifest warnings.
4. Style is selected from the client-allowed matrix: layout, text style, rhythm, transition and audio. Every result records a stable `recipe_id`.
5. Semantic matching outranks diversity. Random selection is allowed only among equal or near-equal candidates; one video cannot reuse a source clip.
6. The manifest is the production truth. It records copy provenance, selected assets, semantic roles, match evidence, style recipe, QA result, warnings and editable-draft path.

## Modes

- Standard production: general client profile, business brief and material tree.
- Sample calibration: the reviewed ST-01 to ST-06 route used to measure and validate visual fidelity.

The two modes share lower-level rendering, media, audio and QA capabilities but remain separate orchestration paths. Calibration-specific identifiers must never leak into standard production copy.

## Remaining Engineering Work

- Persist material screening results by file hash and modification time to avoid rescanning large pools.
- Replace generic overlay atoms with a larger background-aware visual grammar while keeping the style matrix declarative.
- Add production-worker concurrency limits and cancellation checkpoints.
- Expand Jianying native text/effect mappings so more rendered styling remains editable.
