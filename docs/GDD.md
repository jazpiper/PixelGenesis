# Game Design Document (GDD) — PixelGenesis

**Project Codename:** PixelGenesis  
**Target Platform:** Android (Native, Kotlin & Jetpack Compose)  
**Target AI Engine:** Google Gemma 4 E2B INT4 `.task` (MediaPipe GenAI / LiteRT on-device)  
**Game Language:** Dynamic Multilingual (Native Korean & English dual-support with automatic input language mirroring; 140+ languages via Gemma 4 expanded 256k tokenizer & PLE architecture)  
**Genre:** Turn-based Chat RPG / Infinite Conceptual Sandbox Adventure  
**Aesthetic:** Retro 16-Bit / 16x16 Micro-Pixel Art with Dynamic CRT Scanline & Bloom Shaders  

---

## 1. Executive Summary & Vision

### 1.1 The High Concept
*PixelGenesis* turns any player imagination into an interactive, turn-based retro RPG without servers, clouds, or predefined game files. By leveraging Google's **Gemma 4 E2B** (a 2-billion parameter on-device Small Language Model featuring native multilingual PLE architecture and an expanded 256K tokenizer), the entire game runs locally on the player's Android phone with full native Korean and English dynamic dual-language support.

The player enters any premise—from *"2002년 붉은악마의 함성과 투혼으로 은하 축구 대회를 제패하는 월드컵 서사"* or *"조선 퓨전 판타지: 마도 마패를 쥔 암행어사의 한양 도성 퇴마 수사기"* to *"Monster Hunter style wyvern hunt in misty peaks"*—and the on-device AI generates a full custom RPG campaign on the fly:
1. **Dynamic World Genesis:** Automatically mirrors the player's input language, deriving 3~4 custom stats, underlying game rules, inventory, and an opening narrative hook.
2. **Single-Turn Unified Inference:** With a single local LLM call per turn, the game calculates narrative consequences, stat fluctuations, next action choices, and a **16x16 pixel art sprite** reflecting the current scene in the matching language.
3. **Hardware-Accelerated Retro Canvas:** Renders the 16x16 sprite matrix directly onto Jetpack Compose `Canvas` accompanied by AGSL-driven CRT scanlines, aperture grille artifacts, and phosphor bloom.

### 1.2 Core Experience Pillars

| Pillar | Description |
|---|---|
| **Infinite Conceptual Freedom** | No hardcoded classes, fixed maps, or rigid trees. Any concept in Korean or English becomes playable immediately with zero language barriers. |
| **Zero Cloud Latency & Total Privacy** | 100% on-device inference via LiteRT / MediaPipe GenAI. No network required, zero API costs, zero data tracking. |
| **Dynamic Language Mirroring** | The engine automatically mirrors player language: Korean concept prompts generate authentic Korean narration, stat names, and action chips; English prompts generate English. |
| **Symbiotic Text & Pixel Art** | Every narrative turn is accompanied by a freshly synthesized 16x16 pixel art sprite visualizing the focal entity (hero, monster, relic, or location). |
| **Dynamic Procedural 8-Bit Audio** | 0MB asset footprint with 100% mathematical waveform synthesis via Android `AudioTrack`. Adaptive 4-channel retro sequencer (Pulse 1, Pulse 2, Triangle, Noise) dynamically reacts to the world's genre, mood, scale, BPM, and situational tension, paired with real-time sfxr retro sound effects and typewriter speech blips. |
| **Mobile-First Resource Conservation** | Single-pass unified inference guarantees minimal token generation per turn, eliminating thermal throttling and battery drain. |

---

## 2. Dynamic World Genesis System

### 2.1 The Genesis Prompt
At the beginning of every session, the player is presented with a minimalist terminal-style input screen:
> *"What universe shall we forge today, traveler? / 오늘 어떤 우주를 창조하시겠습니까, 여행자여?"*

The player types any freeform concept or scenario in Korean or English (max 120 characters). Examples:
- 🇰🇷 `"2002년 월드컵 붉은악마가 상암벌 함성과 매운 컵라면으로 은하 축구 대회를 제패하는 서사"`
- 🇰🇷 `"조선 퓨전 판타지: 마도 마패를 쥔 암행어사의 한양 도성 요괴 흑선단 퇴마 수사기"`
- 🇰🇷 (Code-Mixed) `"2002 Red Devils 월드컵 우승 신화 재현"` (Hangul presence prioritizes Korean generation)
- 🇺🇸 `"Monster Hunter 4 low-rank hunter tracking a wounded Rathian in Ancestral Steppe"`
- 🇺🇸 `"Princess Maker: raising a rebellious dragon-blooded princess in Victorian London"`

*Code-Mixed Handling:* When an input contains Hangul characters mixed with English keywords (e.g., `"2002 Red Devils 월드컵 우승"`), the engine deterministically establishes Korean as the active session language, preventing jarring mid-session language fragmentation.

### 2.2 Dynamic Stat & Rule Derivation
Gemma 4 E2B analyzes the player's scenario, detects the input language, and dynamically creates a tailor-made RPG rule system mirroring that language:

```
[ Player Concept (KR / EN) ]
       │
       ▼ (Gemma 4 E2B Genesis Pass — Dynamic Language Mirroring)
┌────────────────────────────────────────────────────────┐
│ 1. Theme Classification & World Setting Lore           │
│ 2. Primary Objective (Win / Climax Trigger)            │
│ 3. Failure State (Lose / Death Condition)              │
│ 4. Bespoke Stats (3 to 4 metrics, Initial 10-100)      │
│ 5. Initial Hero Loadout & Traits                       │
│ 6. Initial 16x16 Sprite (Hero or Emblem)               │
│ 7. Prologue Narration & 3 Opening Action Chips         │
│ 8. Dynamic Audio Theme (Mood, BPM, Scale, Instrument)  │
└────────────────────────────────────────────────────────┘
```

#### Example Derivations:

#### Case A (Korean): "2002 붉은악마 은하 제패"
- **Primary Goal (승리 조건):** 2002년 월드컵 결승에서 외계 사이보그 군단을 붉은 함성과 투혼으로 꺾고 은하 챔피언에 등극하라.
- **Defeat State (패배 조건):** `붉은악마 사기`가 0으로 떨어지거나 `심판 경고도`가 100에 도달하여 몰수패를 당할 때.
- **Custom Stats:**
  - `붉은악마 사기` (id: `morale`, Base: 85 / Max: 100) — 관중 함성의 음파 위력 및 정신력.
  - `불닭 지구력` (id: `stamina`, Base: 75 / Max: 100) — 매운 라면으로 충전되는 육체적 스태미나.
  - `함성 게이지` (id: `shout_gauge`, Base: 60 / Max: 100) — 상암벌 6만 관중의 박수 및 서포팅 결집도.
  - `심판 경고도` (id: `ref_caution`, Base: 15 / Max: 100) — 거친 태클로 인한 옐로카드 누적 리스크.

#### Case B (Korean): "조선 퓨전 판타지: 마도 암행어사"
- **Primary Goal (승리 조건):** 한양 도성을 오염시키는 사악한 요괴 흑선단을 마도 마패의 영혼력으로 정벌하고 백성을 구원하라.
- **Defeat State (패배 조건):** `영혼 동조율`이 0에 도달해 마패가 파괴되거나, `관아 의심도`가 100에 도달해 역모죄로 투옥될 때.
- **Custom Stats:**
  - `영혼 동조율` (id: `sync_rate`, Base: 80 / Max: 100) — 마도 마패의 영마(靈馬) 소환 유지력.
  - `마패 마도력` (id: `mapae_energy`, Base: 70 / Max: 100) — 놋쇠 마패에 축적된 도성 지맥의 영기.
  - `관아 의심도` (id: `suspicion`, Base: 20 / Max: 100) — 탐관오리와 포졸들의 경계 레벨.
  - `선비 기력` (id: `vitality`, Base: 75 / Max: 100) — 신체 지구력 및 기혈 순환.

#### Case C (English): "Monster Hunter 4 Style Low-Rank Hunt"
- **Primary Goal:** Slay or capture the target Wyvern before time runs out.
- **Defeat State:** `Hunter HP` reaches 0 (Cart 3 times) or `Blade Sharpness` shatters.
- **Custom Stats:**
  - `Hunter HP` (id: `hp`, Base: 100 / Max: 100)
  - `Blade Sharpness` (id: `sharpness`, Base: 85 / Max: 100) — Green gauge, dulls on strike, requires whetstones.
  - `Wyvern Rage` (id: `wyvern_rage`, Base: 10 / Max: 100) — Monster fury level, unlocks lethal combos.
  - `Tracking Scent` (id: `paintball`, Base: 100 / Max: 100) — Tracking duration before monster flees to next zone.

---

## 3. The Turn Loop & Single-Turn Unified Inference

### 3.1 The Mobile Constraint Problem
Running multi-agent or multi-step LLM pipelines on mobile devices causes severe issues:
- Multiple LLM passes per turn $\rightarrow$ 3x latency (6~10 seconds per turn).
- High thermal buildup $\rightarrow$ device throttles GPU/NPU clock after 4~5 turns.
- Rapid battery drain.

### 3.2 The Solution: Unified Single-Turn JSON Protocol
Every turn executes **exactly one forward pass** of Gemma 4 E2B. The model emits a strictly formatted JSON payload encompassing narrative text, numeric stat mutations, the updated 16x16 pixel sprite, and context-aware action choices.

```
       ┌───────────────────────────────┐
       │   Player Action Submission    │
       │ (Chip Tap or Free-form Text)  │
       └──────────────┬────────────────┘
                      │
                      ▼
       ┌───────────────────────────────┐
       │  Gemma 4 E2B On-Device Run    │
       │  Single Forward Pass (<1.8s)  │
       └──────────────┬────────────────┘
                      │
                      ▼
   ┌──────────────────────────────────────────────┐
   │ Single Structured JSON Output                │
   │ ├── Narration: 50~80 words (Korean / English)│
   │ ├── Stat Changes: [ { id, delta, reason } ]  │
   │ ├── Sprite 16x16: Palette + Matrix           │
   │ ├── Actions: [ "Opt 1", "Opt 2", "Opt 3" ]   │
   │ ├── Audio Cue: SFX + Tension / Tempo Delta   │
   │ └── Event: "NORMAL" | "CLIMAX" | "DEFEAT"    │
   └──────────────────┬───────────────────────────┘
                      │
       ┌──────────────┼────────────────┐
       ▼              ▼                ▼
┌──────────────┐ ┌──────────────┐ ┌──────────────────┐
│Compose Canvas│ │Narration Text│ │4-Ch BGM / Sfxr   │
│CRT Pixel Ren.│ │& Stat Bar An.│ │AudioTrack Stream │
└──────────────┘ └──────────────┘ └──────────────────┘
```

### 3.3 Turn Progression Lifecycle
1. **Input Phase:** Player selects one of 3 contextual Action Chips or types a custom command.
2. **Context Compilation:** The app bundles:
   - Immutable Genesis World Rules, Stat Definitions & Audio Theme (~165 tokens)
   - Rolling Window of last 2~3 turn summaries (~250 tokens)
   - Current Stat values (~50 tokens)
   - Player's latest action (~20 tokens)
3. **Model Generation:** Gemma 4 E2B outputs the unified JSON block (approx. 220~280 tokens).
4. **Validation & Repair:** Android client validates the JSON structure using an error-tolerant parser. If formatting slips, regex extractors recover narration, stats, sprite lines, and audio cues.
5. **Presentation:**
   - Text streams or reveals with typewriter sound blips (10-25ms procedural pulse chirps).
   - Stat deltas slide in with color-coded feedback (`+15 Green`, `-20 Red`).
   - The 16x16 Canvas sprite renders immediately with retro CRT scanline shader pass.
   - Procedural retro SFX triggers via `AudioTrack` (`hit`, `powerup`, `danger`, `magic`, etc.) and the 4-channel retro sequencer dynamically modulates BGM tempo and tension.

---

## 4. The 16x16 Pixel Art System

### 4.1 Why 16x16?
1. **Token Efficiency:** A 16x16 grid contains exactly 256 pixel values. Encoded as 16 strings of 16 characters, it consumes roughly 35~45 tokens. In contrast, 32x32 consumes 1,024 pixels (>200 tokens), which would overwhelm an on-device SLM's output budget.
2. **Iconic Retro Charm:** 16x16 is the classic resolution of NES/Game Boy sprites, Pokémon party icons, and PICO-8 carts. It forces visual abstraction into recognizable silhouettes.
3. **High Coherence for 2B SLM:** A 2B SLM struggles with large spatial matrices, but easily grasps small symmetric 16x16 silhouettes when guided by strict palette mappings.

### 4.2 Sprite Encoding Specification
The sprite is structured with a **Color Palette Table** (4 to 8 colors) and a **16-Row Dot Matrix**:

```json
"sprite": {
  "name": "Wyvern Roaring",
  "palette": {
    ".": "TRANSPARENT",
    "A": "#181425",
    "B": "#8b9bb4",
    "C": "#a02010",
    "D": "#d95763",
    "E": "#f2f0e5"
  },
  "matrix": [
    "....AAAAAA......",
    "...ABBBBBBA.....",
    "..ABCCCCCCBA....",
    "..ACCDDDCCBA....",
    ".ACDDDDDDCCBA...",
    ".ACDDEDDDCCBA...",
    ".ACDEEEDDCCBA...",
    ".ACDDEDDDCCBA...",
    "..ACDDDDCCBA....",
    "..ABCCCCBA......",
    "...ABBAABBA.....",
    "..ABBA..ABBA....",
    ".ABBA....ABBA...",
    ".AA........AA...",
    "................",
    "................"
  ]
}
```

### 4.3 Sprite Semantic Reactivity
The sprite changes dynamically based on the narrative state:
- **Combat / Threat:** The monster or enemy sprite is drawn (e.g. flashing eyes, striking fangs).
- **Injury / Peril:** Red accents or cracks appear in the player's sprite.
- **Victory / Discovery:** Treasure chests, glittering artifacts, or triumphant banners are rendered.
- **Atmosphere / Landmark:** An ominous tower, campfire, or football stadium silhouette.

---

## 5. Player Agency & Resolution Mechanics

### 5.1 Free-Form Freedom vs. Guided Action Chips
To prevent "blank canvas paralysis" on mobile touchscreens, every turn provides:
- **3 Adaptive Action Chips:** Contextual options derived by the model:
  - *Option 1: Aggressive / Direct* (e.g., `"Charge with overhead axe smash"`)
  - *Option 2: Tactical / Defensive* (e.g., `"Roll behind pillar and sharpen blade"`)
  - *Option 3: Lateral / Creative* (e.g., `"Mimic wyvern mating call to confuse it"`)
- **Custom Text Input Field:** The player can tap the text box and write any wild or unorthodox action at any time.

### 5.2 Resolution Logic
Gemma 4 E2B evaluates player actions against:
1. **Stat Checks:** If an action requires high `Spicy Stamina` but the stat is at 12, the action results in exhaustion or a hilarious backfire.
2. **Context Consistency:** The model respects previous occurrences (e.g. if the wyvern's tail was severed 2 turns ago, it cannot perform a tail swipe).
3. **Dramatic Pacing:**
   - Turns 1~4: World exploration, build-up, initial minor encounters.
   - Turns 5~8: Escalating complications, resource depletion, rival interventions.
   - Turn 9+: Climax emergence, critical life-or-death decisions.

---

## 6. Endings, Climax & The Commemorative World Card

### 6.1 Victory & Defeat Conditions
- **Victory (Triumph):** Fulfilling the primary objective established during World Genesis.
- **Defeat (Doom / Fadeout):** Any vital stat reaching its critical failure threshold (0 or 100).
- **Epilogue Narration:** Gemma generates a poetic, satisfying 100-word epilogue summarizing the player's heroic legacy or tragic demise.

### 6.2 The Commemorative World Card (Export & Share)
Upon completion, the game composites a high-contrast retro collectible card:
- **Visual:** The final 16x16 sprite scaled up with nearest-neighbor crispness in a golden or obsidian CRT bezel.
- **Metadata:**
  - Universe Name (e.g. `"2002 Red Devils Chronicle"`)
  - Total Turns Survived (e.g. `14 Turns`)
  - Final Stat Graph (bar meters)
  - Epitaph / Title earned (e.g. `"The Taeguk God of Extra Time"`)
- **Actions:** Saved to local gallery or shared to social media with `#PixelGenesis #OnDeviceAI`.

---

## 7. Sensory & Audio-Visual Design

### 7.1 Visual Palette & Shaders
- **Color Scheme:** Dark retro terminal aesthetic (`#0c0b10` background, `#2b2838` panels, `#00ffaa` and `#ffaa00` neon accents).
- **CRT Shader FX (AGSL):**
  - Horizontal scanline raster simulation.
  - Subtle curvature distortion at edges (Pincushion effect).
  - Phosphor glow & bloom around vibrant sprite pixels.
  - Occasional micro-jitter or static pulse during high-stakes turns.

### 7.2 Dynamic Procedural 8-Bit Audio System

#### 7.2.1 Experiential Vision & Zero-Asset Architecture (0MB Footprint)
Just as PixelGenesis achieves infinite visual scenarios with dynamic 16x16 raster matrices rather than pre-rendered sprite sheets, the audio architecture achieves infinite sonic variety with **zero bundled audio files (0MB asset footprint)**.
- **Pure Mathematical Waveform Synthesis:** No MP3, OGG, or WAV files are bundled into the APK. 100% of the music and sound effects are generated in real-time by computing raw PCM samples ($\text{PCM 44.1kHz}$, 16-bit mono) directly into Android's low-latency `AudioTrack` stream.
- **Aesthetic Symbiosis with 16x16 CRT Visuals:** Pure mathematical pulse, triangle, and noise waveforms authentically mirror the hardware constraints of 8-bit/16-bit sound chips (such as the NES Ricoh 2A03 and Game Boy DMG-01 APU), complementing the 16x16 pixel art and AGSL phosphor bloom.

#### 7.2.2 Adaptive 4-Channel Retro Chiptune BGM Sequencer
The background music is rendered by a real-time 4-channel polyphonic retro sequencer that reacts dynamically to the narrative context:

| Channel | Waveform & Duty Cycle | Musical Role | Dynamic Modulation |
|---|---|---|---|
| **Channel 1 (Lead)** | Pulse / Square (12.5%, 25%, 50% duty cycle) | Melodic Lead | Vibrato depth, portamento glide, and lead timbre select (`square_lead`, `pulse_lead`, `triangle_lead`). |
| **Channel 2 (Harmony)** | Pulse / Square (12.5% duty cycle) | Counterpoint & Rapid Arpeggiator | Harmonized thirds/fifths, rapid 16th-note chiptune arpeggios that intensify with tension. |
| **Channel 3 (Bass)** | Triangle Wave (pure, aliasing-free) | Harmonic Foundation & Bassline | Walking basslines, syncopated pedal tones grounded in the active musical scale. |
| **Channel 4 (Percussion)** | Pseudo-Random Noise (LFSR) | Rhythm & Drum Hits | Dynamic hi-hats, snare crackles, and kick drops with variable decay rates. |

- **Musical Reactivity Matrix:**
  - **Scale & Mode:** The world's theme dictates the musical scale: `heroic_major` (anthemic sports/epic fantasy), `phrygian` (dark magic, mystic tension), `dorian` (cyberpunk retro-future), `natural_minor` (gritty wilderness survival), `blues` (noir intrigue), `major_pentatonic` (uplifting folklore), or `minor_pentatonic` (ancient martial arts).
  - **Dynamic BPM & Tempo:** Base tempo derived at genesis (60 to 160 BPM), modulated per-turn by `tempoDelta` (e.g. +5 to +20 BPM during frantic combat or chases).
  - **Dynamic Sound State Machine:**
    - `EXPLORATION`: Relaxed tempo, steady rhythm, mellow filter cutoff.
    - `HIGH_TENSION`: Triggered when any vital stat breaches its `dangerThreshold` (e.g. `value <= dangerThreshold` for low-vitality stats like HP/Morale, or `value >= dangerThreshold` for risk accumulation stats like Caution/Suspicion/Rage) or `audioModulation.tension >= 0.7`. BPM accelerates, arpeggios speed up to 32nd-note sweeps, bass drives relentlessly, and noise percussion tightens.
    - `TRIUMPH`: Triggered when `status == "VICTORY"`. Ascending heroic fanfare cadence, celebratory major arpeggios, and resonant pulse chords.
    - `DEFEAT`: Triggered when `status == "DEFEAT"`. Slow descending chromatic collapse, decelerating tempo, and bitcrushed frequency decay.

#### 7.2.3 Procedural Real-Time Retro SFX Engine (sfxr / bfxr Algorithm)
Sound effects are mathematically calculated on-demand using parameter envelopes (attack, sustain, punch, decay, frequency jump, slide, and vibrato) inspired by Tomas Pettersson's sfxr algorithm:
- **`hit`:** Low-frequency square wave drop with instantaneous white noise burst and high pitch-decay.
- **`powerup`:** Ascending fast two-stage arpeggiated pulse sweep with bright harmonics.
- **`danger`:** Low discordant oscillating square wave with deep vibrato and abrasive resonance.
- **`magic`:** Shimmering high-pitch frequency modulation with sweeping sinusoidal duty cycles.
- **`coin`:** Crisp dual-tone high bell chime (B5 $\rightarrow$ E6, 40ms interval).
- **`victory`:** 8-bit multi-tone fanfare burst resolving to a triumphant major triad.
- **`defeat`:** Downward pitch slide with harsh noise cutoff and sad low-frequency drone.
- **`blip` (Typewriter Dialogue Speech):** Rapid 12-20ms micro-pulses synthesized during character dialogue and narration text reveal, with slight randomized pitch modulation (1200Hz - 1600Hz) producing classic retro JRPG voice chatter.

### 7.3 Haptics (VibrationEffect)
- **Selection Click:** Crisp 15ms haptic tick on action chip selection.
- **Impact Rumble:** 80ms dual-amplitude rumble synchronized with `hit` or `danger` SFX triggers.
- **Climax Surge:** Heartbeat pulse pattern during `HIGH_TENSION` state turns.

---

## 8. Reference Scenarios (Deep Walkthrough)

### Scenario 1 (Korean): "2002 붉은악마: 운명의 연장전"
- **User Prompt:** `"2002년 월드컵 붉은악마가 상암벌 함성과 매운 컵라면으로 은하 축구 대회를 제패하는 서사"`
- **Audio Theme:** `mood: "상암벌 붉은 함성과 투혼"`, `bpm: 132`, `scale: heroic_major`, `leadInstrument: square_lead`
- **Derived Stats:** `붉은악마 사기 (morale: 85)`, `불닭 지구력 (stamina: 75)`, `함성 게이지 (shout_gauge: 60)`, `심판 경고도 (ref_caution: 15)`
- **Hero:** 캡틴 지성 (칭호: 산소탱크 엔진 / 특성: 무한 압박)
- **Turn 1 Situation:** 상암벌 6만 관중의 붉은 함성이 밤하늘을 가르고, 사이보그 아주리 군단의 수비벽 사이로 황금 찬스가 열림.
- **Turn 1 Sprite:** 음파 함성 충격파 (황금빛과 붉은빛 파동의 16x16 매트릭스).
- **Turn 1 Audio Cue:** `sfx: powerup`, `audioModulation: { tension: 0.65, tempoDelta: 6 }`
- **Opening Actions:** `[ "폭발적인 스피드로 측면을 돌파하여 문전으로 크로스를 올린다", "벤치로 달려가 불타는 매운 컵라면 국물을 들이켜고 스태미나를 폭발시킨다", "양팔을 들어 6만 관중과 함께 천둥 같은 '대~한~민~국' 박수를 지휘한다" ]`
- **Turn 1 Next Actions:** `[ "흘러나온 공을 지체 없이 빨랫줄 논스톱 발리슛으로 연결한다", "골키퍼를 속이는 환상적인 헛다리 페인트로 제친 뒤 밀어 넣는다", "쇄도하는 동료 공격수에게 절묘한 노룩 스루패스를 찔러준다" ]`
- **Turn 2 Outcome (Victory):** 골든골 작렬로 결승 진출. `sfx: victory`, `audioModulation: { tension: 0.20, tempoDelta: 10 }`
- **Reference Fixtures:** [`examples/raw_genesis_response_kr_sample.json`](examples/raw_genesis_response_kr_sample.json), [`examples/genesis_red_devils_2002_kr.json`](examples/genesis_red_devils_2002_kr.json)

### Scenario 2 (Korean): "마도 조선: 암행어사 영혼기령기"
- **User Prompt:** `"조선 퓨전 판타지: 마도 마패를 쥔 암행어사의 한양 도성 요괴 흑선단 퇴마 수사기"`
- **Audio Theme:** `mood: "한양 도성 음산한 마도 퇴마"`, `bpm: 108`, `scale: phrygian`, `leadInstrument: pulse_lead`
- **Derived Stats:** `영혼 동조율 (sync_rate: 80)`, `마패 마도력 (mapae_energy: 70)`, `관아 의심도 (suspicion: 20)`, `선비 기력 (vitality: 75)`
- **Hero:** 이단 암행어사 박문수 (칭호: 영혼 마도사 / 특성: 어사출두)
- **Turn 1 Situation:** 핏빛 달빛 아래 관아 동헌 담장 너머로 귀면 요괴들의 음산한 기운이 솟구치며 마도 마패가 청색으로 공명.
- **Turn 1 Sprite:** 청룡 영마의 안광 (푸른 마도 에너지와 영마의 눈 16x16 매트릭스).
- **Turn 1 Audio Cue:** `sfx: magic`, `audioModulation: { tension: 0.70, tempoDelta: 4 }`
- **Opening Actions:** `[ "삿갓을 깊게 눌러쓰고 기와지붕 위를 뛰어넘어 관아 밀실로 잠입한다", "허리춤의 마도 마패에 영혼력을 주입하여 청룡의 환영을 준비한다", "주막에 들러 봇짐장수로 위장하고 주모에게 관아의 비밀 통로를 묻는다" ]`
- **Turn 1 Next Actions:** `[ "암행어사 출두를 외치며 마도 격문으로 요괴들을 일거에 제압한다", "혼란을 틈타 동헌 지하 비밀 제단으로 단숨에 잠입한다", "청룡의 영마를 타고 포위망을 뚫고 수령의 침전을 기습한다" ]`
- **Reference Fixture:** [`examples/genesis_joseon_cyber_exorcist.json`](examples/genesis_joseon_cyber_exorcist.json)

### Scenario 3 (English): "Monster Hunter 4 Low-Rank Hunt"
- **User Prompt:** `"Monster Hunter 4 low-rank hunter tracking a wounded Rathian in Ancestral Steppe"`
- **Audio Theme:** `mood: "Primal Wyvern Stalking"`, `bpm: 116`, `scale: natural_minor`, `leadInstrument: pulse_lead`
- **Derived Stats:** `Hunter HP (hp: 100)`, `Blade Sharpness (sharpness: 85)`, `Wyvern Rage (wyvern_rage: 10)`, `Tracking Scent (paintball: 100)`
- **Hero:** Hunter Rick (Title: Guild Blade Novice / Perk: Guts)
- **Turn 1 Situation:** A violent gale sweeps across the jagged cliffs of Area 4. Rathian descends, toxic saliva sizzling upon the grass.
- **Turn 1 Sprite:** Flash Stunned Wyvern Stars (16x16 matrix).
- **Turn 1 Audio Cue:** `sfx: hit`, `audioModulation: { tension: 0.75, tempoDelta: 8 }`
- **Opening Actions:** `[ "Hurl a paintball at the wyvern's chest to tag its scent", "Unsheathe Great Sword and begin a Level 3 overhead charge on its head", "Toss a flash bomb directly into its field of vision as it lands" ]`
- **Turn 1 Next Actions:** `[ "Unsheathe Great Sword and execute a Lv3 charged slash on the thrashing head", "Sever the barbed tail while the wyvern is blinded", "Roll sideways and sharpen blade with a whetstone" ]`
- **Reference Fixture:** [`examples/genesis_monster_hunter.json`](examples/genesis_monster_hunter.json)
