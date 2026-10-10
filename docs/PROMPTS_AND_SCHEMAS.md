# Prompt Engineering & JSON Schema Handbook — PixelGenesis

This document specifies the exact prompt contracts, few-shot examples, token budgeting, and schema recovery algorithms used for **Google Gemma 4 E2B INT4** in *PixelGenesis*.

---

## 1. Design Principles for On-Device SLMs (2B Parameter Scale)

Operating an on-device 2B SLM requires strict prompt hygiene:
1. **Dynamic Multilingual Mirroring (Gemma 4 Native Architecture):**
   - Gemma 4 incorporates an expanded **256,000-token vocabulary** and Parameter-efficient Language Embeddings (PLE) natively supporting 140+ languages.
   - For Korean, Gemma 4 delivers direct byte-level BPE encodings for Hangul syllables and morphemes, keeping the token expansion ratio to a modest **1.3x ~ 1.8x** compared to Latin English text (overcoming the 3.5x~4.5x fragmentation of legacy models).
   - **The Language Mirroring Contract:** The model automatically detects and mirrors the player's language. A Korean concept or action generates Korean world titles, narration, stat display names, and action chips; an English input generates English.
   - **ASCII Identifier Guard:** To ensure bulletproof Kotlin serialization and Room SQLite indexing, JSON schema keys (`worldTitle`, `stats`, `id`, `palette`, `matrix`, `nextActions`, `status`) and stat `id` values (e.g. `morale`, `sync_rate`) MUST remain ASCII `lower_snake_case`. All user-facing values are full UTF-8 Unicode.
2. **Explicit Format Locking:**
   - 2B models can fail if asked to reason in free text and then format. The prompt must force the response to start immediately with the `{` character.
3. **No Redundant JSON Keys:**
   - Keep key names short and predictable (`narration`, `statDeltas`, `sprite`, `palette`, `matrix`, `nextActions`).
4. **Spatial Matrix Representation (16x16):**
   - An array of 16 strings, each exactly 16 characters long (`"....AAAAAA......"`), maps directly to monospace line-by-line rasterization.
   - Avoid comma-separated numbers like `[[0, 0, 1, 1], ...]` which explodes token count by 400% (each bracket, comma, and number is a separate token).

---

## 2. Dynamic World Genesis Prompt

### 2.1 System & Instruction Template

```text
You are the Game Engine of PixelGenesis, an infinite sandbox RPG.
Your task is to forge a complete, customized RPG world from the player's scenario concept.

RULES:
1. Derive 3 or 4 theme-appropriate stats. Each stat starts between 20 and 80 (Min: 0, Max: 100).
2. Clearly define a win objective and a failure condition.
3. Generate an initial 16x16 pixel art sprite representing the protagonist or world sigil.
   - Use a palette of '.' (transparent) and uppercase letters 'A' to 'H' mapped to hex colors.
   - The matrix MUST contain exactly 16 string rows, each exactly 16 characters.
4. Provide an opening dilemma (50-70 words) and 3 distinct action choices.
5. LANGUAGE MIRRORING & CODE-MIXED INPUT: Automatically detect and respond in the language used in USER SCENARIO. If Korean (Hangul) is present in the input (including code-mixed prompts like '2002 Red Devils 월드컵 우승'), generate all creative content (title, theme, objective, failCondition, stat names, hero details, prologue, actions, sprite name) in Korean. If pure English, respond in English. Always keep JSON keys and stat 'id' values in ASCII lower_snake_case (e.g., 'morale', 'stamina').
6. Output ONLY valid raw JSON starting with '{' and ending with '}'. Do not wrap with markdown or commentary.

USER SCENARIO:
"{USER_SCENARIO}"

OUTPUT FORMAT:
{
  "worldTitle": "...",
  "theme": "...",
  "objective": "...",
  "failCondition": "...",
  "stats": [
    { "id": "stat_id", "name": "Display Name", "value": 50, "min": 0, "max": 100, "dangerThreshold": 15 }
  ],
  "hero": {
    "name": "...",
    "title": "...",
    "perk": "..."
  },
  "prologue": "...",
  "openingActions": [
    "Action 1 (Aggressive)",
    "Action 2 (Tactical/Cautious)",
    "Action 3 (Unorthodox/Social)"
  ],
  "initialSprite": {
    "name": "Hero Crest",
    "palette": {
      ".": "TRANSPARENT",
      "A": "#181425",
      "B": "#ffaa00",
      "C": "#ffffff"
    },
    "matrix": [
      "......AAAA......",
      ".....ABBAA......",
      "....ABBBAA......",
      "...ABBBBBA......",
      "..ABCCCCCCBA....",
      ".ABCCCCCCCCBA...",
      ".ABCCAAAAACCBA..",
      ".ABCCABBAACCBA..",
      ".ABCCABBAACCBA..",
      ".ABCCAAAAACCBA..",
      ".ABCCCCCCCCBA...",
      "..ABCCCCCCBA....",
      "...ABBBBBA......",
      "....ABBBAA......",
      ".....ABBAA......",
      "......AAAA......"
    ]
  }
}
```

### 2.2 Korean Genesis Generation Sample (Few-Shot Reference)

```json
{
  "worldTitle": "2002 붉은악마: 운명의 연장전",
  "theme": "스포츠 판타지 / 열혈 애국 에포크",
  "objective": "2002년 월드컵 결승에서 외계 사이보그 군단을 붉은 함성과 투혼으로 꺾고 은하 챔피언에 등극하라.",
  "failCondition": "붉은악마 사기가 0으로 떨어지거나, 심판 경고가 100에 도달하여 몰수패를 당할 때.",
  "stats": [
    { "id": "morale", "name": "붉은악마 사기", "value": 85, "min": 0, "max": 100, "dangerThreshold": 20 },
    { "id": "stamina", "name": "불닭 지구력", "value": 75, "min": 0, "max": 100, "dangerThreshold": 15 },
    { "id": "shout_gauge", "name": "함성 게이지", "value": 60, "min": 0, "max": 100, "dangerThreshold": 10 },
    { "id": "ref_caution", "name": "심판 경고도", "value": 15, "min": 0, "max": 100, "dangerThreshold": 85 }
  ],
  "hero": {
    "name": "캡틴 지성",
    "title": "산소탱크 엔진",
    "perk": "무한 압박: 위기 상황에서 지치지 않고 불닭 지구력을 5 회복한다."
  },
  "prologue": "2002년 상암벌, 6만 붉은악마의 함성이 대지를 뒤흔듭니다. 사이보그 아주리 군단과의 운명을 가를 4강전 후반 추가시간, 붉은 섬광이 그라운드를 가르고 왼쪽 측면에서 황금빛 찬스가 열립니다.",
  "openingActions": [
    "폭발적인 스피드로 측면을 돌파하여 문전으로 크로스를 올린다",
    "벤치로 달려가 불타는 매운 컵라면 국물을 들이켜고 스태미나를 폭발시킨다",
    "양팔을 들어 6만 관중과 함께 천둥 같은 '대~한~민~국' 박수를 지휘한다"
  ],
  "initialSprite": {
    "name": "붉은악마 도깨비 엠블럼",
    "palette": {
      ".": "TRANSPARENT",
      "A": "#0c0b10",
      "B": "#b81414",
      "C": "#ff3838",
      "D": "#ffd700",
      "E": "#ffffff"
    },
    "matrix": [
      "....A......A....",
      "...ABA....ABA...",
      "...ACCA..ACCA...",
      "....ACCBCCA.....",
      "...ACCCCCCCCA...",
      "..ACCCCCCCCCA...",
      "..ACCEACCAECA...",
      "..ACCEACCAECA...",
      "..ACCCCCCCCCA...",
      "..ACCDDDDCCA....",
      "...ACDCCCCDA....",
      "....ACCCCA......",
      ".....ACCA.......",
      "....ABCCBA......",
      "...ABCA.ACBA....",
      "...AA.....AA...."
    ]
  }
}
```

---

## 3. Single-Turn Unified Inference Prompt

### 3.1 Prompt Structure (Rolling Context Window)

```text
You are the Game Engine for PixelGenesis. Execute the next RPG turn based on the player's action.

WORLD CONTEXT:
Universe: {WORLD_TITLE}
Primary Goal: {OBJECTIVE}
Fail Condition: {FAIL_CONDITION}

CURRENT STATS:
{CURRENT_STATS_FORMATTED}

PRIOR EVENTS:
{CONDENSED_MILESTONES}
Turn {N-1} Story: {LAST_NARRATION}

PLAYER ACTION:
"{PLAYER_ACTION}"

RULES:
1. Narrate the direct outcome of the player's action (45-75 words). Be vivid, punchy, and consequential.
2. Evaluate stat deltas based on realism and difficulty (-30 to +20).
3. If any vital stat reaches its fail condition, set "status": "DEFEAT". If goal is achieved, set "status": "VICTORY". Otherwise "IN_PROGRESS".
4. Create a new 16x16 pixel art sprite reflecting the current scene, monster, reaction, or landmark.
   - Must have '.' (transparent) and uppercase letters mapped to hex colors.
   - Exactly 16 rows, each exactly 16 characters.
5. Provide 3 context-aware next action options.
6. LANGUAGE MIRRORING: Continue generating narration, statDelta reasons, action chips, and sprite name in the language of the session (Korean for Korean session, English for English session). Even if the player inputs a code-mixed action (e.g. 'Flash bomb 투척'), maintain the established session language. Keep JSON keys and stat 'id' values matching the established ASCII ids.
7. Output ONLY raw valid JSON starting with '{'.

JSON FORMAT:
{
  "narration": "...",
  "statDeltas": [
    { "id": "stat_id", "delta": -10, "reason": "Short explanation" }
  ],
  "status": "IN_PROGRESS",
  "sprite": {
    "name": "Clash Spark",
    "palette": {
      ".": "TRANSPARENT",
      "A": "#110b1a",
      "B": "#ff3838",
      "C": "#ffcc00",
      "D": "#ffffff"
    },
    "matrix": [
      ".......AA.......",
      "......ACCA......",
      ".....ACDCCA.....",
      "....ACDDDCCA....",
      "...ACDDDDDCCA...",
      "..ACDDBBBBCCA...",
      ".ACDDBBBBBBCCA..",
      "AADDDBBCCBBDDDAA",
      "AADDDBBCCBBDDDAA",
      ".ACDDBBBBBBCCA..",
      "..ACDDBBBBCCA...",
      "...ACDDDDDCCA...",
      "....ACDDDCCA....",
      ".....ACDCCA.....",
      "......ACCA......",
      ".......AA......."
    ]
  },
  "nextActions": [
    "Option 1",
    "Option 2",
    "Option 3"
  ]
}
```

### 3.1.1 Prompt Interpolation Contract

To ensure 2B SLM prompt compliance and prevent hallucinated stat keys:
- **`{CURRENT_STATS_FORMATTED}`:**
  - *English:*
    ```text
    - Red Devil Morale [id: morale]: 85/100 (Danger threshold: <= 20)
    - Spicy Stamina [id: stamina]: 75/100 (Danger threshold: <= 15)
    - Tactical Hype [id: hype]: 60/100 (Danger threshold: <= 10)
    - Ref Caution [id: caution]: 15/100 (Danger threshold: >= 85)
    ```
  - *Korean:*
    ```text
    - 붉은악마 사기 [id: morale]: 85/100 (위험 임계치: <= 20)
    - 불닭 지구력 [id: stamina]: 75/100 (위험 임계치: <= 15)
    - 함성 게이지 [id: shout_gauge]: 60/100 (위험 임계치: <= 10)
    - 심판 경고도 [id: ref_caution]: 15/100 (위험 임계치: >= 85)
    ```
- **`{CONDENSED_MILESTONES}`:**
  - *English:* `"Prior milestones: T1 Reached outer ridge (paintball applied), T2 Dodged fire breath."`
  - *Korean:* `"이전 주요 사건: T1 상암벌 함성으로 아주리 수비벽 붕괴, T2 골든골 작렬로 결승 진출."`

### 3.2 Korean Turn Execution Output Sample

```json
{
  "narration": "양팔을 치켜들자 6만 관중의 천둥 같은 함성과 박수가 상암벌을 뒤흔듭니다! 음파 진동에 사이보그 아주리의 레이더가 과부하를 일으키며 수비벽이 무너지고, 튕겨 나온 공이 당신의 오른발 앞에 정확히 떨어집니다.",
  "statDeltas": [
    { "id": "morale", "delta": 10, "reason": "전 관중의 함성이 공명하여 사기 충천 (+10 사기)" },
    { "id": "shout_gauge", "delta": 20, "reason": "대~한~민~국 5연타 박수로 게이지 풀차지 (+20 함성)" },
    { "id": "stamina", "delta": -5, "reason": "격렬한 관중 호응 유도로 숨이 참 (-5 지구력)" }
  ],
  "status": "IN_PROGRESS",
  "sprite": {
    "name": "음파 함성 충격파",
    "palette": {
      ".": "TRANSPARENT",
      "A": "#110b1a",
      "B": "#ff3838",
      "C": "#ffffff",
      "D": "#ffcc00"
    },
    "matrix": [
      "......AAAA......",
      "....AADDDDAA....",
      "...ADDCCCCDDA...",
      "..ADDCAAAACDDA..",
      ".ADDCAABBAACDDA.",
      ".ADCAABBBBAACDA.",
      "ADCAABCCCCBAACDA",
      "ADCAABCCCCBAACDA",
      ".ADCAABBBBAACDA.",
      ".ADDCAABBAACDDA.",
      "..ADDCAAAACDDA..",
      "...ADDCCCCDDA...",
      "....AADDDDAA....",
      "......AAAA......",
      "................",
      "................"
    ]
  },
  "nextActions": [
    "흘러나온 공을 지체 없이 빨랫줄 논스톱 발리슛으로 연결한다",
    "골키퍼를 속이는 환상적인 헛다리 페인트로 제친 뒤 밀어 넣는다",
    "쇄도하는 동료 공격수에게 절묘한 노룩 스루패스를 찔러준다"
  ]
}
```

---

## 4. Token Budget Analysis (English vs Korean)

The table below contrasts the per-turn token consumption for English vs. Korean sessions under Gemma 4's 256K PLE tokenizer:

| Component | English Tokens | Korean Tokens (1.3x~1.8x BPE) | Frequency & Cache Strategy |
|---|---|---|---|
| **System Instruction** | ~140 tokens | ~170 tokens | Cached in KV / Reused |
| **World Rules & Stats** | ~85 tokens | ~140 tokens | Static session header |
| **Recent Turns Context** | ~130 tokens | ~220 tokens | Rolling last 2 turns |
| **Player Action** | ~18 tokens | ~30 tokens | Per-turn input |
| **Total Prompt Input** | **~373 tokens** | **~560 tokens** | **Input Phase** |
| | | | |
| **Narration (50-75 words)** | ~75 tokens | ~130 tokens | Output Phase |
| **Stat Deltas** | ~40 tokens | ~65 tokens | Output Phase |
| **16x16 Palette Table** | ~30 tokens | ~30 tokens | Output Phase (Hex chars) |
| **16x16 Dot Matrix** | ~42 tokens | ~42 tokens | Output Phase (256 ASCII chars) |
| **Next Action Chips** | ~40 tokens | ~75 tokens | Output Phase |
| **Total Generated Output** | **~227 tokens** | **~342 tokens** | **Output Phase** |

**Per-Turn Token Footprint & Headroom Comparison:**
- **Base Turn (Turns 1~3, No Milestones Yet):**
  - **English:** ~600 tokens total (~373 input + ~227 output). Mobile GPU latency: **~1.6s warm**. Headroom: **~1,448 tokens**.
  - **Korean:** ~902 tokens total (~560 input + ~342 output). Mobile GPU latency: **~2.3s warm**. Headroom: **~1,146 tokens** ($>1,100$ tokens safety margin).
- **Extended Rolling Turn (Turns 4+, Full Context + Milestone Memory Summary):**
  - **English:** ~880 tokens total (Prompt ~580 tokens, reserved output buffer ~300 tokens). Headroom: **~1,168 tokens**.
  - **Korean:** ~1,315 tokens total (Prompt ~865 tokens with ~130-token milestone summary, reserved output buffer ~450 tokens / max 512). Headroom: **~733 tokens** against the 2,048 KV-cache ceiling.

This tiered context compaction guarantees that Korean sessions stay well below the 1,350-token prompt safety ceiling, leaving generous headroom for generation without risk of JSON truncation.

---

## 5. 16x16 Matrix Representation Comparison

| Format | Representation | Tokens / 16x16 | SLM Error Rate | Mobile Parsing Speed |
|---|---|---|---|---|
| **Character Matrix (Chosen)** | 16 strings of 16 chars (`"....AAAAAA......"`) | **~42 tokens** | **< 2%** | **Instant (Direct string access)** |
| **2D Integer Array** | `[[0,0,1,1],[...]]` | ~240 tokens | ~18% (missing commas) | Slow (Double JSON loop) |
| **Run-Length Encoding (RLE)** | `"4.6A6."` | ~65 tokens | ~35% (SLMs struggle with arithmetic length counts) | Moderate |
| **Base64 Bitmap** | `"iVBORw0KGgoAAA..."` | ~50 tokens | ~95% (SLMs cannot compute PNG headers) | High crash rate |

**Decision:** The 16-row character matrix (`List<String>`) provides the optimal trade-off: highly token-efficient, visually intuitive for the SLM's attention mechanism, and instantly indexable on Android Canvas.

---

## 6. Schema Architecture: Raw Model Payloads vs Composite Sessions

To maintain architectural clarity, PixelGenesis distinguishes between **Raw Model Responses** (emitted on-the-fly by Gemma 4 E2B) and **Composite Session Archives** (persisted in SQLite Room and exported for test fixtures):

### 6.1 Raw Genesis Response (`GenesisResponse`)
- **Producer:** Gemma 4 E2B Genesis pass.
- **Top-Level Keys:** `worldTitle`, `theme`, `objective`, `failCondition`, `stats`, `hero`, `prologue`, `openingActions`, `initialSprite`.
- **Reference Fixtures:**
  - 🇺🇸 English: [`examples/raw_genesis_response_sample.json`](examples/raw_genesis_response_sample.json)
  - 🇰🇷 Korean: [`examples/raw_genesis_response_kr_sample.json`](examples/raw_genesis_response_kr_sample.json)

### 6.2 Raw Turn Response (`TurnResponse`)
- **Producer:** Gemma 4 E2B Single-Turn Inference pass.
- **Top-Level Keys:** `narration`, `statDeltas`, `status`, `sprite`, `nextActions`.
- **Note:** `playerAction` is the player's client-side input submitted *to* the model; it is not echoed back by the model to save generation tokens.
- **Reference Fixtures:**
  - 🇺🇸 English: [`examples/raw_turn_response_sample.json`](examples/raw_turn_response_sample.json)
  - 🇰🇷 Korean: [`examples/raw_turn_response_kr_sample.json`](examples/raw_turn_response_kr_sample.json)

### 6.3 Composite Session Archive (`CompositeSession`)
- **Producer:** Client App Room Database / Export Engine.
- **Structure:** Root contains `"genesis": GenesisResponse` and sequential turn logs `"turn1": TurnWithInput`, `"turn2": ...`.
- **Reference Fixtures:**
  - 🇰🇷 Korean Red Devils: [`examples/genesis_red_devils_2002_kr.json`](examples/genesis_red_devils_2002_kr.json)
  - 🇰🇷 Korean Joseon Cyber-Exorcist: [`examples/genesis_joseon_cyber_exorcist.json`](examples/genesis_joseon_cyber_exorcist.json)
  - 🇺🇸 English Red Devils: [`examples/genesis_red_devils_2002.json`](examples/genesis_red_devils_2002.json)
  - 🇺🇸 English Monster Hunter: [`examples/genesis_monster_hunter.json`](examples/genesis_monster_hunter.json)

