# PixelGenesis (픽셀 제네시스)

> **On-Device SLM Powered Infinite Sandbox Turn-Based RPG with Real-Time 16x16 Pixel Art Generation**

PixelGenesis is a fully offline, turn-based sandbox adventure game for Android powered by Google's on-device Small Language Model (**Google Gemma 4 E2B INT4** via **MediaPipe GenAI / LiteRT**).

By eliminating cloud API dependencies and latency, PixelGenesis delivers unbounded conceptual freedom: players can type any universe or theme at launch, and the on-device model dynamically derives custom stats, rules, narrative arcs, and a **real-time 16x16 pixel art sprite** every single turn using a unified single-turn JSON inference pipeline.

---

## Key Features

1. **Dynamic World Genesis & Native Multilingual Support**
   - Powered by Google Gemma 4 E2B's native 256K tokenizer and PLE architecture supporting 140+ languages.
   - **Dynamic Language Mirroring:** Seamless dual-support for Korean and English. Korean concepts yield Korean lore, stats, and actions; English concepts yield English.
   - Enter any concept: *"2002년 붉은악마 은하 축구 제패"*, *"조선 퓨전 마도 암행어사"*, or *"Monster Hunter Low-Rank Quest"*.
   - Gemma 4 E2B dynamically establishes 3~4 bespoke stats, win/loss rules, and an opening narrative dilemma.

2. **Single-Turn Unified JSON Inference**
   - To preserve mobile battery, prevent thermal throttling, and eliminate multi-call token latency, each turn triggers **exactly one** model inference pass.
   - The response delivers:
     - Dynamic Story Narration (50~80 words in player's language)
     - Stat Deltas (with reasons & trigger checks)
     - 16x16 Pixel Art Sprite (dynamic 4~8 color hex palette + 16x16 dot matrix)
     - Suggested Action Chips (3 context-aware choices + open text input)
     - Dynamic Audio Cues (retro SFX trigger + tension / tempoDelta modulation)

3. **Real-Time 16x16 Pixel Art & CRT Shader Engine**
   - Custom Jetpack Compose Canvas renderer running with nearest-neighbor integer scaling.
   - Hardware-accelerated AGSL (Android Graphics Shading Language) shader simulating retro CRT scanlines, phosphor bloom, and subtle screen curvature.

4. **Dynamic Procedural 8-Bit Audio System (0MB Asset Footprint)**
   - Zero bundled audio files (.mp3, .ogg, .wav) — 100% mathematical waveform synthesis directly streaming 16-bit PCM at 44.1kHz to Android `AudioTrack`.
   - Adaptive 4-channel retro chiptune sequencer (Pulse 1 lead, Pulse 2 harmony, Triangle bass, LFSR noise percussion) dynamically reacting to world mood, scale, BPM, and situational tension.
   - Real-time procedural retro sound effects engine (sfxr / bfxr algorithm) triggering on narrative cues (`hit`, `powerup`, `danger`, `magic`, `coin`, `victory`, `defeat`) and typewriter dialogue speech blips.

5. **100% On-Device & Privacy-Preserving**
   - Powered by Google Gemma 4 E2B INT4 `.task` running locally on the device's GPU/NPU.
   - Zero cloud subscriptions, zero latency fluctuations, zero data leakage, and full offline airplane-mode support.

---

## Repository Structure

```
PixelGenesis/
├── README.md                      # Project overview, tech stack, and setup
├── docs/
│   ├── GDD.md                     # Game Design Document (World Genesis, Loop, Aesthetics, Audio)
│   ├── SPEC.md                    # Technical Architecture & Android Specification (:core:audio, :core:ai)
│   └── PROMPTS_AND_SCHEMAS.md     # Prompt engineering, JSON schemas, & token budgeting
├── examples/
│   ├── raw_genesis_response_sample.json     # Raw GenesisResponse fixture (EN)
│   ├── raw_genesis_response_kr_sample.json  # Raw GenesisResponse fixture (KR)
│   ├── raw_turn_response_sample.json        # Raw TurnResponse fixture (EN)
│   ├── raw_turn_response_kr_sample.json     # Raw TurnResponse fixture (KR)
│   ├── genesis_red_devils_2002_kr.json      # Composite session archive (2002 붉은악마 KR)
│   ├── genesis_joseon_cyber_exorcist.json   # Composite session archive (조선 퓨전 판타지 KR)
│   ├── genesis_red_devils_2002.json         # Composite session archive (Red Devils EN)
│   └── genesis_monster_hunter.json          # Composite session archive (Monster Hunter EN)
└── scripts/
    └── validate_spec.py           # Automated schema, matrix, parser, shader & audio test suite
```

---

## Specification Verification

Run the automated test suite to validate all JSON schemas, 16x16 pixel matrix geometries, AGSL shader constraints, resilient parser recovery algorithms, and procedural audio engine math:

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
| **Audio** | Android `AudioTrack` PCM 44.1kHz (0MB footprint, 4-Ch chiptune synthesizer, sfxr generator) |
| **Persistence** | AndroidX Room (Turn history, character cards, world archives) |
| **Serialization** | Kotlinx Serialization (with robust SLM stream parser) |

---

## Quick Navigation

- 🎮 **Game Design Document:** Read [`docs/GDD.md`](docs/GDD.md) for gameplay mechanics, scenario designs, and player feedback loops.
- 🛠️ **Technical Specification:** Read [`docs/SPEC.md`](docs/SPEC.md) for model loading, memory budgeting, context rolling windows, and AGSL shader code.
- 📐 **Prompts & Schemas:** Read [`docs/PROMPTS_AND_SCHEMAS.md`](docs/PROMPTS_AND_SCHEMAS.md) for strict system prompts and token-efficient pixel matrices.
