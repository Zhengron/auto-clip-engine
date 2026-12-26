# Changelog

## 2026-09-07 Adaptive Incoming Styles

- Extracted P-01/P-02/P-03 palette relationships into incoming_style_profiles.json, selected by measured source brightness/texture and recorded with evidence. Copy reading time controls duration and shot allocation; incoming no longer invokes legacy client/style/storyboard planners. Configured organization music-library defaults. Passed 14 incoming and 11 existing production tests plus 47 overlay checks; real v3 is 15.56 seconds with five different source clips. Style transfer remains an initial vocabulary, with full visual semantics and dynamic local contrast deferred.

## 2026-09-07 Cross-client Copy Regression

- Added a manufacturing-input regression through the incoming request and text renderer: visible text must equal supplied manufacturing sentences, absent CTA stays absent, and no agency defaults are introduced. This verifies source isolation, not complete style or semantic generalization. Existing Web remains a separate entry pending migration.

## 2026-09-07 Incoming Material Production

- Added incoming.py, incoming_copy.py and incoming_timeline.py: supplied copy is preserved with provenance, a registered client is optional, video cuts and visible copy have independent timing. Added input/boundary tests and real-output decoding/contact-sheet verification. Existing production supports task-scoped profile/copy overrides, actual source in-points and configurable safe-area/character gates. Missing music now produces declared silence rather than a synthesized tone. This is a first production slice, not completion of semantic or aesthetic acceptance.

## 2026-09-05 General Production Pipeline

- Added a client-profile-controlled style matrix spanning layout, typography treatment, rhythm, transition and audio. Each production manifest now records a stable recipe, semantic storyboard fields and asset-match evidence.
- Replaced fixed-index copy pairing with atom-matrix composition, within-video repetition rejection, cross-output reuse minimization and seeded reproducibility. LLM atoms now participate in final packages instead of being discarded before assembly.
- Generalized material intake to recursive categorized pools with source-path persistence, seeded subset selection and inferred shot/location/privacy metadata. Unblurred customer-site footage is excluded before composition.
- Hardened client-profile CLI errors, source-path normalization, layout fallback warnings, video-frame extraction for `half_sku`, structured production JSON and the 1-9 output-count contract.
- Verification: focused copy, material, storyboard, style, production and profile regression suites.

## 2026-08-02 Theme Copy Diversity

- Replaced per-render isolated random copy selection with declarative, theme-scoped semantic combinations and batch-level same-template deduplication.
- Expanded approved copy atoms and candidate slots for ST-01 through ST-06 while retaining each reference layout's fixed geometry and forbidden-copy guardrails.
- Same-template candidates now prefer the largest available semantic-slot difference from already generated candidates; a manifest records the combination fingerprint and reuse policy.
- Verification: nine unique combinations per template, six-template overlay smoke test, and two rendered ST-04 candidates with different price, service-scope, and value statements.

## 2026-08-02 Batch Stability

- Raised ST-05 local Qwen voice time-fit allowance to `1.35x`; normal overflow is compressed before composition. An unavailable local TTS service or extreme overflow falls back to the approved BGM path instead of failing the entire batch.
- Added generic mobile-safe overlay retry: a copy combination rejected for entering the Douyin interaction rail is replaced by another declared semantic combination before video composition.
- Verification: full six-template, one-candidate-per-template production smoke batch completed with six MP4s; ST-05 retained voiceover at `1.18x` time fit.
