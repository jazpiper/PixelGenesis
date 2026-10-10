# Game Design Document (GDD) — PixelGenesis

**Project Codename:** PixelGenesis  
**Target Platform:** Android (Native, Kotlin & Jetpack Compose)  
**Target AI Engine:** Google Gemma 4 E2B INT4 `.task` (MediaPipe GenAI / LiteRT on-device)  
**Game Language:** English-only (Optimized for SLM reasoning speed and token density)  
**Genre:** Turn-based Chat RPG / Infinite Conceptual Sandbox Adventure  
**Aesthetic:** Retro 16-Bit / 16x16 Micro-Pixel Art with Dynamic CRT Scanline & Bloom Shaders  

---

## 1. Executive Summary & Vision

### 1.1 The High Concept
*PixelGenesis* turns any player imagination into an interactive, turn-based retro RPG without servers, clouds, or predefined game files. By leveraging Google's **Gemma 4 E2B** (a 2-billion parameter on-device Small Language Model optimized with INT4 quantization), the entire game runs locally on the player's Android phone.

The player enters any premise—from *"2002 World Domination by Korean Red Devils"* to *"Monster Hunter style wyvern hunt in misty peaks"* or *"Princess Maker in an elven royal court"*—and the on-device AI generates a full custom RPG campaign on the fly:
1. **Dynamic World Genesis:** Creates 3~4 custom stats, underlying game rules, inventory, and an opening narrative hook.
2. **Single-Turn Unified Inference:** With a single local LLM call per turn, the game calculates narrative consequences, stat fluctuations, next action choices, and a **16x16 pixel art sprite** reflecting the current scene.
3. **Hardware-Accelerated Retro Canvas:** Renders the 16x16 sprite matrix directly onto Jetpack Compose `Canvas` accompanied by AGSL-driven CRT scanlines, aperture grille artifacts, and phosphor bloom.

### 1.2 Core Experience Pillars

| Pillar | Description |
|---|---|
| **Infinite Conceptual Freedom** | No hardcoded classes, fixed maps, or rigid trees. Any concept the player conceives becomes playable immediately. |
| **Zero Cloud Latency & Total Privacy** | 100% on-device inference via LiteRT / MediaPipe GenAI. No network required, zero API costs, zero data tracking. |
| **Symbiotic Text & Pixel Art** | Every narrative turn is accompanied by a freshly synthesized 16x16 pixel art sprite visualizing the focal entity (hero, monster, relic, or location). |
| **Mobile-First Resource Conservation** | Single-pass unified inference guarantees minimal token generation per turn, eliminating thermal throttling and battery drain. |

---

## 2. Dynamic World Genesis System

### 2.1 The Genesis Prompt
At the beginning of every session, the player is presented with a minimalist terminal-style input screen:
> *"What universe shall we forge today, traveler?"*

The player types any freeform concept or scenario (max 120 characters). Examples:
- `"2002 World Cup Red Devils conquering the galaxy with stadium cheers and spicy ramen"`
- `"Monster Hunter 4 low-rank hunter tracking a wounded Rathian in Ancestral Steppe"`
- `"Princess Maker: raising a rebellious dragon-blooded princess in Victorian London"`
- `"Solo survivor inside a malfunctioning orbital elevator descending into a storm"`

### 2.2 Dynamic Stat & Rule Derivation
Gemma 4 E2B analyzes the player's scenario and dynamically creates a tailor-made RPG rule system:

```
[ Player Concept ]
       │
       ▼ (Gemma 4 E2B Genesis Pass)
┌────────────────────────────────────────────────────────┐
│ 1. Theme Classification & World Setting Lore           │
│ 2. Primary Objective (Win / Climax Trigger)            │
│ 3. Failure State (Lose / Death Condition)              │
│ 4. Bespoke Stats (3 to 4 metrics, Initial 10-100)      │
│ 5. Initial Hero Loadout & Traits                       │
│ 6. Initial 16x16 Sprite (Hero or Emblem)               │
│ 7. Prologue Narration & 3 Opening Action Chips         │
└────────────────────────────────────────────────────────┘
```

#### Example Derivations:

#### Case A: "2002 World Domination by Red Devils"
- **Primary Goal:** Conquer the World Cup Finals and unite humanity through football euphoria.
- **Defeat State:** `Crowd Morale` drops to 0 or `FIFA Corruption` reaches 100.
- **Custom Stats:**
  - `Red Devil Morale` (Base: 80 / Max: 100) — Represents crowd energy and sonic cheering power.
  - `Spicy Stamina` (Base: 70 / Max: 100) — Physical endurance fueled by spicy snacks.
  - `Tactical Hype` (Base: 50 / Max: 100) — Tactical unpredictability on the field.
  - `Ref Caution` (Base: 20 / Max: 100) — Yellow card / disciplinary risk.

#### Case B: "Monster Hunter 4 Style Low-Rank Hunt"
- **Primary Goal:** Slay or capture the target Wyvern before time runs out.
- **Defeat State:** `Hunter HP` reaches 0 (Cart 3 times) or `Stamina Exhaustion`.
- **Custom Stats:**
  - `Hunter HP` (Base: 100 / Max: 100)
  - `Weapon Sharpness` (Base: 80 / Max: 100) — Green gauge, dulls on strike, requires whetstones.
  - `Wyvern Enrage` (Base: 10 / Max: 100) — Monster fury level, unlocks lethal combos.
  - `Paintball Scent` (Base: 100 / Max: 100) — Tracking duration before monster flees to next zone.

#### Case C: "Princess Maker: Victorian Dragon Heiress"
- **Primary Goal:** Guide the princess to a grand coronation at age 18.
- **Defeat State:** `Stress` hits 100 (runaway/breakdown) or `Royal Scandal` hits 100.
- **Custom Stats:**
  - `Grace & Etiquette` (Base: 30 / Max: 100)
  - `Dragon Blood Heat` (Base: 40 / Max: 100) — Primal fire magic & temper.
  - `Stress` (Base: 10 / Max: 100)
  - `Royal Treasury` (Base: 50 / Max: 100)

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
   │ ├── Narration: 50~80 concise English words   │
   │ ├── Stat Changes: [ { id, delta, reason } ]  │
   │ ├── Sprite 16x16: Palette + Matrix           │
   │ ├── Actions: [ "Opt 1", "Opt 2", "Opt 3" ]   │
   │ └── Event: "NORMAL" | "CLIMAX" | "DEFEAT"    │
   └──────────────────┬───────────────────────────┘
                      │
       ┌──────────────┴────────────────┐
       ▼                               ▼
┌──────────────────┐          ┌──────────────────┐
│ Compose Canvas   │          │ Narration Text   │
│ CRT Pixel Render │          │ & Stat Bar Anim  │
└──────────────────┘          └──────────────────┘
```

### 3.3 Turn Progression Lifecycle
1. **Input Phase:** Player selects one of 3 contextual Action Chips or types a custom command.
2. **Context Compilation:** The app bundles:
   - Immutable Genesis World Rules & Stat Definitions (~150 tokens)
   - Rolling Window of last 2~3 turn summaries (~250 tokens)
   - Current Stat values (~50 tokens)
   - Player's latest action (~20 tokens)
3. **Model Generation:** Gemma 4 E2B outputs the unified JSON block (approx. 200~260 tokens).
4. **Validation & Repair:** Android client validates the JSON structure using an error-tolerant parser. If formatting slips, regex extractors recover narration, stats, and sprite lines.
5. **Presentation:**
   - Text streams or reveals with typewriter sound.
   - Stat deltas slide in with color-coded feedback (`+15 Green`, `-20 Red`).
   - The 16x16 Canvas sprite renders immediately with retro CRT scanline shader pass.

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

### 7.2 Sound & Haptics
- **Procedural 8-bit Audio (SoundPool):**
  - Text typewriter blip (high-pitch square wave).
  - Positive stat chime (arpeggiated major chord).
  - Negative stat thud (low-frequency triangle wave).
  - CRT monitor power-on hum at genesis.
- **Haptics (VibrationEffect):**
  - Crisp click on chip selection.
  - Heavy rumble on stat damage or boss arrival.

---

## 8. Reference Scenarios (Deep Walkthrough)

### Scenario 1: "2002 World Domination by Red Devils"
- **User Prompt:** `"2002 World Cup Red Devils conquering the galaxy with stadium cheers and spicy ramen"`
- **Derived Stats:** `Red Devil Morale (80)`, `Spicy Stamina (75)`, `Tactical Hype (60)`, `Ref Caution (15)`
- **Turn 1 Situation:** Stadium seats rumble as the opposing galactic referee hovers over the pitch, blowing a grav-whistle.
- **Turn 1 Sprite:** A flaming red horned devil skull waving a flag.
- **Sample Actions:** `[ "Lead 60,000 fans in roaring 'Dae~Han~Min~Guk'!", "Slurp ultra-spicy Shin Ramyun to boost kick velocity", "Dribble past the Martian sweeper with lightning footwork" ]`

### Scenario 2: "Monster Hunter 4 Low-Rank Hunt"
- **User Prompt:** `"Monster Hunter 4 low-rank hunter tracking a wounded Rathian in Ancestral Steppe"`
- **Derived Stats:** `Hunter HP (100)`, `Weapon Sharpness (85)`, `Wyvern Enrage (15)`, `Paintball Tracker (100)`
- **Turn 1 Situation:** Rain pours over Area 4. A roar echoes from the cliffside as poisonous venom drips from a barbed green tail.
- **Turn 1 Sprite:** Green Rathian head profile with piercing red eye.
- **Sample Actions:** `[ "Draw Great Sword and charge Lv3 slash on the tail", "Flash bomb the wyvern as it takes flight", "Drink Mega Potion behind the boulder" ]`
