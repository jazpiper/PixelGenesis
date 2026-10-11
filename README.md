# PixelGenesis (픽셀 제네시스)

> **Offline, on-device AI retro RPG: type any universe, play a 3-chapter campaign with engine-adjudicated turns, AI narration, and AI-drawn 16x16 pixel sprites.**

PixelGenesis is a fully offline, turn-based sandbox adventure for Android powered by **Google Gemma 4 E2B** running on-device through **LiteRT-LM** (model file `gemma-4-E2B-it.litertlm`, Google's QAT-based mixed 2/4/8-bit mobile quantization, Apache 2.0).

The player types any concept at launch. The model forges a world (3–4 bespoke stats, objective, hero, 3 chapter goals, audio theme). From then on, a **deterministic client-side adjudication engine** (d20 + stat modifier vs. risk DC) decides every outcome, stat change, chapter progress, and VICTORY/DEFEAT, while the model **narrates** the result, proposes the next three actions, and draws a sprite. Each turn is **one inference call**, streamed: narration text appears in under a second, the sprite arrives last and is revealed row by row as a "pixel draw" animation.

> [!NOTE]
> Status: design documents (v2, 2026-10-10). No app code yet. All token and latency figures are estimates pending **Phase 0** on-device measurement — see [docs/FEASIBILITY_REVIEW.md](docs/FEASIBILITY_REVIEW.md).

---

## Key Features

1. **Dynamic World Genesis & Language Mirroring**
   - Enter any concept in Korean or English (max 120 chars). Hangul in the input locks the session to Korean; otherwise English.
   - Genesis derives 3–4 stats (each with a direction `failAt: min|max` and a danger threshold), objective, fail condition, hero with a perk bound to one stat, **3 chapter goals**, prologue, 3 opening action chips, an audio theme, and an initial sprite.

2. **Engine Adjudication + LLM Narration**
   - Action chips carry `approach` (BOLD / TACTICAL / CREATIVE), a governing `statId`, and `risk` (LOW / MEDIUM / HIGH). Free text is allowed (max 80 chars) and is treated as a CREATIVE, HIGH-risk attempt.
   - The engine rolls d20 + modifier against DC 8 / 12 / 15 → `CRITICAL / SUCCESS / PARTIAL / FAIL`, applies a fixed effects table (progress, stat harm/safety, risk and phase multipliers), and decides chapter clear, Second Wind, and VICTORY/DEFEAT. "I win the game" inputs cannot break the rules.
   - The model receives the ENGINE RESULT and writes the narration (KR 120–200 chars / EN 45–70 words), a milestone, an optional small side effect (±5), next action chips, sfx, and a sprite.

3. **3-Chapter Campaign (15–27 turns)**
   - 3 chapters × max 9 turns, with BUILDUP → ESCALATION → CLIMAX phases. Chapter transitions and an epilogue with an earned epithet are separate short calls. Save/resume after every turn.

4. **Hybrid 16x16 Pixel Sprites**
   - The model emits only the **left half (16 rows × 8 cols)** with a 2–6 color palette and an archetype; the client mirrors it to 16x16, scores it (fill ratio, connectivity, color count, not a copy), and falls back to a bundled parametric silhouette (24 archetypes × 3 variants) recolored with the model palette.
   - Compose `Canvas` integer-scaled renderer + AGSL CRT shader (scanlines, curvature, RGB triad, vignette) on API 33+, Canvas scanline fallback on API 31–32.

5. **Procedural 8-Bit Audio (0 MB of audio assets)**
   - 4-channel chiptune synthesizer (2 pulse, triangle, LFSR noise) with a seeded composer (per-scale chord progressions, 8-bar phrases, weighted random-walk melody), sfxr-style SFX, typewriter blips, BGM ducking, and audio focus handling — all streamed as 16-bit PCM to `AudioTrack`.

6. **On-Device & Private**
   - After a one-time model download (~2.6 GB, SHA-256 verified), the game runs fully offline in airplane mode. No accounts, no servers, no telemetry.

---

## Realistic Performance (estimates, flagship GPU)

| Metric | Korean session | English session |
|---|---|---|
| Input / output tokens per turn | ~980 / ~460 | ~700 / ~355 |
| First narration character | < 1 s | < 1 s |
| Narration complete | ~2–3 s | ~2–3 s |
| Full turn incl. sprite | ~7–9 s | ~5–7 s |

Basis: Samsung S26 Ultra GPU decode 52.1 tok/s (66.5 tok/s with speculative decoding), TTFT ~0.3 s (LiteRT community benchmark). Replaced by Phase 0 measurements.

## Supported Devices

Flagship / upper-mid only: **minSdk 31**, targetSdk 35, **RAM ≥ 8 GB class** (`totalMem ≥ 7.5 GB`), LiteRT-LM **GPU backend must initialize**, first-run 128-token benchmark ≥ 20 tok/s (12–20 tok/s: "slow" warning; < 12 tok/s: blocked). CPU fallback is not supported for play.

---

## Repository Structure

```
PixelGenesis/
├── README.md                      # Project overview, tech stack, and setup
├── docs/
│   ├── GDD.md                     # Game Design: genesis, adjudication loop, chapters, sprites, audio
│   ├── SPEC.md                    # Technical spec: LiteRT-LM, schemas, adjudication engine, sprite pipeline, audio, Room
│   ├── PROMPTS_AND_SCHEMAS.md     # Prompt contracts (EN/KR), interpolation, token budget, composite schema
│   └── FEASIBILITY_REVIEW.md      # Feasibility review (KR) + v2 resolution status
├── examples/
│   ├── raw_genesis_response_sample.json     # Raw GenesisResponse fixture (EN)
│   ├── raw_genesis_response_kr_sample.json  # Raw GenesisResponse fixture (KR)
│   ├── raw_turn_response_sample.json        # Raw TurnResponse fixture (EN)
│   ├── raw_turn_response_kr_sample.json     # Raw TurnResponse fixture (KR)
│   ├── raw_chapter_transition_kr_sample.json # Raw ChapterTransitionResponse fixture (KR)
│   ├── raw_epilogue_sample.json             # Raw EpilogueResponse fixture (EN)
│   ├── raw_epilogue_kr_sample.json          # Raw EpilogueResponse fixture (KR)
│   ├── genesis_red_devils_2002_kr.json      # Composite archive (2002 붉은악마 KR, chapter clear + transition)
│   ├── genesis_joseon_cyber_exorcist.json   # Composite archive (조선 퓨전 판타지 KR)
│   ├── genesis_red_devils_2002.json         # Composite archive (Red Devils EN)
│   └── genesis_monster_hunter.json          # Composite archive (Monster Hunter EN, free-text action)
└── scripts/
    └── validate_spec.py           # Schema, half-sprite, adjudication, parser, shader & audio checks on fixtures
```

---

## Specification Verification

Validate the fixtures against the v2 schemas, half-sprite geometry, adjudication math, parser recovery, shader constraints, and audio math:

```bash
python3 scripts/validate_spec.py
```

> [!IMPORTANT]
> The fixtures are hand-written. Real model-output quality (JSON validity, stat-id accuracy, sprite PASS rate) is measured only by the Phase 0 evaluation harness described in [docs/SPEC.md](docs/SPEC.md) §11.

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Platform** | Android, minSdk 31, targetSdk 35 (AGSL CRT on API 33+, Canvas scanline fallback on API 31–32) |
| **Language & UI** | Kotlin 2.1+, Jetpack Compose, Material 3 |
| **Architecture** | MVI (unidirectional data flow) + Clean Architecture |
| **AI Runtime** | LiteRT-LM (`com.google.ai.edge.litertlm:litertlm-android`), GPU backend, streaming `sendMessageAsync` |
| **Model** | Gemma 4 E2B instruction-tuned, `gemma-4-E2B-it.litertlm` (2.588 GB, mixed 2/4/8-bit QAT, up to 32K context; app uses 3,072). License: Apache 2.0 |
| **Game Logic** | Deterministic adjudication engine (seeded RNG per session) |
| **Rendering** | Compose `Canvas` + AGSL `RuntimeShader` (scanline, curvature, RGB triad, vignette) |
| **Audio** | `AudioTrack` PCM 16-bit 44.1 kHz, low-latency mode, 4-channel chiptune composer, sfxr generator |
| **Persistence** | AndroidX Room (sessions, chapter summaries, turn logs; resume after every turn) |
| **Serialization** | Kotlinx Serialization + incremental streaming JSON parser with truncation repair |

Not used: MediaPipe LLM Inference (maintenance mode; Gemma 4 ships as `.litertlm`). Documented alternatives: llama.cpp + GGUF `Q4_K_M` with GBNF grammar (only if the JSON validity gate fails), Android AICore / Gemini Nano (future, device-limited).

---

## Licensing & Content Policy

- Gemma 4 E2B is distributed under **Apache 2.0**; the app ships the Apache-2.0 NOTICE and a link to the Gemma 4 license page in its licenses screen.
- Per-turn **Report** button (Google Play Generative AI policy), on-device input blocklist, IARC questionnaire declaring AI-generated content.
- Example concepts in these docs reference real teams, people, and game titles for internal illustration only; store listings and marketing must not use real person names or third-party trademarks.

---

## Quick Navigation

- 🎮 **Game Design Document:** [`docs/GDD.md`](docs/GDD.md) — genesis, adjudication loop, chapters, sprites, audio, reference scenarios.
- 🛠️ **Technical Specification:** [`docs/SPEC.md`](docs/SPEC.md) — LiteRT-LM integration, schemas, adjudication engine code, sprite pipeline, persistence, roadmap.
- 📐 **Prompts & Schemas:** [`docs/PROMPTS_AND_SCHEMAS.md`](docs/PROMPTS_AND_SCHEMAS.md) — EN/KR prompt templates, interpolation contract, token budget.
- 🔍 **Feasibility Review:** [`docs/FEASIBILITY_REVIEW.md`](docs/FEASIBILITY_REVIEW.md) — risks, gaps, and v2 resolution status.
