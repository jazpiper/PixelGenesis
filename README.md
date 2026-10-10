# PixelGenesis (픽셀 제네시스)

> **On-Device SLM Powered Infinite Sandbox Turn-Based RPG with Real-Time 16x16 Pixel Art Generation**

PixelGenesis is a fully offline, turn-based sandbox adventure game for Android powered by Google's on-device Small Language Model (**Google Gemma 4 E2B INT4** via **MediaPipe GenAI / LiteRT**).

By eliminating cloud API dependencies and latency, PixelGenesis delivers unbounded conceptual freedom: players can type any universe or theme at launch, and the on-device model dynamically derives custom stats, rules, narrative arcs, and a **real-time 16x16 pixel art sprite** every single turn using a unified single-turn JSON inference pipeline.

---

## Key Features

1. **Dynamic World Genesis**
   - No hardcoded classes, stats, or fantasy tropes. Enter any concept: *"2002 World Domination by Red Devils"*, *"Steampunk Victorian Clockmaker"*, *"Princess Maker"*, or *"Monster Hunter Low-Rank Quest"*.
   - Gemma 4 E2B analyzes the concept and dynamically establishes 3~4 bespoke stats, win/loss rules, and an opening narrative dilemma.

2. **Single-Turn Unified JSON Inference**
   - To preserve mobile battery, prevent thermal throttling, and eliminate multi-call token latency, each turn triggers **exactly one** model inference pass.
   - The response delivers:
     - Dynamic Story Narration (50~80 words)
     - Stat Deltas (with reasons & trigger checks)
     - 16x16 Pixel Art Sprite (dynamic 4~8 color hex palette + 16x16 dot matrix)
     - Suggested Action Chips (3 context-aware choices + open text input)

3. **Real-Time 16x16 Pixel Art & CRT Shader Engine**
   - Custom Jetpack Compose Canvas renderer running with nearest-neighbor integer scaling.
   - Hardware-accelerated AGSL (Android Graphics Shading Language) shader simulating retro CRT scanlines, phosphor bloom, and subtle screen curvature.

4. **100% On-Device & Privacy-Preserving**
   - Powered by Google Gemma 4 E2B INT4 `.task` running locally on the device's GPU/NPU.
   - Zero cloud subscriptions, zero latency fluctuations, zero data leakage, and full offline airplane-mode support.

---

## Repository Structure

```
PixelGenesis/
├── README.md                      # Project overview, tech stack, and setup
├── docs/
│   ├── GDD.md                     # Game Design Document (World Genesis, Loop, Aesthetics)
│   ├── SPEC.md                    # Technical Architecture & Android Specification
│   └── PROMPTS_AND_SCHEMAS.md     # Prompt engineering, JSON schemas, & token budgeting
├── examples/
│   ├── raw_genesis_response_sample.json  # Raw GenesisResponse fixture from Gemma 4 E2B
│   ├── raw_turn_response_sample.json     # Raw TurnResponse fixture from Gemma 4 E2B
│   ├── genesis_red_devils_2002.json      # Composite session archive (Red Devils scenario)
│   └── genesis_monster_hunter.json       # Composite session archive (Monster Hunter scenario)
└── scripts/
    └── validate_spec.py           # Automated schema, matrix, parser & shader test suite
```

---

## Specification Verification

Run the automated test suite to validate all JSON schemas, 16x16 pixel matrix geometries, AGSL shader constraints, and resilient parser recovery algorithms:

```bash
python3 scripts/validate_spec.py
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Platform** | Android (Min SDK 26, Target SDK 35, AGSL features on Android 13+ / API 33+) |
| **Language & UI** | Kotlin 2.1+, Jetpack Compose, Material 3 |
| **Architecture** | Unidirectional Data Flow (MVI) + Clean Architecture |
| **AI Runtime** | MediaPipe GenAI Tasks (`LlmInference`) / Google LiteRT |
| **Model** | Google Gemma 4 E2B INT4 Quantized (`.task`) |
| **Rendering** | Compose `Canvas` + AGSL `RuntimeShader` (CRT scanline / bloom) |
| **Persistence** | AndroidX Room (Turn history, character cards, world archives) |
| **Serialization** | Kotlinx Serialization (with robust SLM stream parser) |

---

## Quick Navigation

- 🎮 **Game Design Document:** Read [`docs/GDD.md`](docs/GDD.md) for gameplay mechanics, scenario designs, and player feedback loops.
- 🛠️ **Technical Specification:** Read [`docs/SPEC.md`](docs/SPEC.md) for model loading, memory budgeting, context rolling windows, and AGSL shader code.
- 📐 **Prompts & Schemas:** Read [`docs/PROMPTS_AND_SCHEMAS.md`](docs/PROMPTS_AND_SCHEMAS.md) for strict system prompts and token-efficient pixel matrices.
