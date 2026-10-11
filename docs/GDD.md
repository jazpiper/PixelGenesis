# Game Design Document (GDD) — PixelGenesis v2

**Project Codename:** PixelGenesis  
**Doc Version:** v2 (2026-10-10) — reflects the decisions in [FEASIBILITY_REVIEW.md](./FEASIBILITY_REVIEW.md) §8  
**Target Platform:** Android (Kotlin, Jetpack Compose), flagship / upper-mid devices only (minSdk 31, RAM ≥ 8 GB class)  
**AI Engine:** Google Gemma 4 E2B (`gemma-4-E2B-it.litertlm`, mixed 2/4/8-bit QAT) on LiteRT-LM, GPU backend, fully offline  
**Game Language:** Korean & English with automatic input-language mirroring  
**Genre:** Turn-based narrative RPG / conceptual sandbox, 3-chapter campaign  
**Aesthetic:** Retro 16x16 micro-pixel art, CRT scanline shader, procedural 8-bit chiptune  

Related docs: technical details in [SPEC.md](./SPEC.md), prompt contracts in [PROMPTS_AND_SCHEMAS.md](./PROMPTS_AND_SCHEMAS.md), project overview in [README.md](../README.md).

---

## 1. Executive Summary & Vision

### 1.1 The High Concept
*PixelGenesis* turns any premise the player types into a playable retro RPG campaign, with no servers and no predefined content. Google's **Gemma 4 E2B** (5.1B total parameters, ~2.3B effective thanks to Per-Layer Embeddings) runs on the phone's GPU through LiteRT-LM.

The player enters a premise — *"2002년 붉은악마의 함성으로 은하 축구 대회를 제패하는 서사"*, *"조선 퓨전 판타지: 마도 마패를 쥔 암행어사"*, *"Wyvern hunt in misty peaks"* — and the game:
1. **Forges a world (Genesis):** 3–4 bespoke stats with direction and danger thresholds, objective, fail condition, a hero whose perk boosts one stat, **three chapter goals**, prologue, opening actions, audio theme, and an initial sprite — all in the player's language.
2. **Adjudicates every turn deterministically:** the client engine rolls d20 + stat modifier against a risk-based DC and decides the outcome tier, stat changes, chapter progress, and VICTORY/DEFEAT.
3. **Narrates and draws:** one streamed inference call per turn turns the engine result into prose, a milestone, three new action chips, an sfx cue, and a 16x16 sprite (model draws the left half; the client mirrors it).

### 1.2 Core Experience Pillars

| Pillar | Description |
|---|---|
| **Infinite Conceptual Freedom** | No hardcoded classes or maps. Any Korean or English concept becomes playable. |
| **Fair, Readable Rules** | Outcomes come from a visible, deterministic engine (risk choice + stat + d20), not from model whim. "I win" inputs become attempts with real odds. |
| **Honest, Streamed Responsiveness** | One inference call per turn. Narration starts appearing in under a second and finishes in ~2–3 s; the sprite arrives last (~6–9 s on flagship) and is revealed row by row as a "pixel draw". No fake latency claims. |
| **Total Privacy, Fully Offline** | After a one-time ~2.6 GB model download, everything runs locally in airplane mode. |
| **Symbiotic Text, Pixels & Sound** | Every turn pairs narration with a fresh AI-drawn sprite (with a quality-gated fallback) and adaptive chiptune audio. |
| **A Campaign, Not a Chat** | 3 chapters, BUILDUP → ESCALATION → CLIMAX pacing, a Second Wind, a Final Showdown, and an epilogue with an earned epithet. 15–27 turns per run, saved after every turn. |

---

## 2. Dynamic World Genesis

### 2.1 The Genesis Prompt
A minimalist terminal screen asks:
> *"What universe shall we forge today, traveler? / 오늘 어떤 우주를 창조하시겠습니까, 여행자여?"*

The player types any concept (max 120 characters). Examples (internal illustration only — see §10):
- 🇰🇷 `"2002년 월드컵 붉은악마가 상암벌 함성과 매운 컵라면으로 은하 축구 대회를 제패하는 서사"`
- 🇰🇷 `"조선 퓨전 판타지: 마도 마패를 쥔 암행어사의 한양 도성 요괴 흑선단 퇴마 수사기"`
- 🇰🇷 (code-mixed) `"2002 Red Devils 월드컵 우승 신화 재현"`
- 🇺🇸 `"Monster Hunter 4 low-rank hunter tracking a wounded Rathian in Ancestral Steppe"`

**Language lock:** the client checks the concept for Hangul (`U+AC00..U+D7A3`). Any Hangul → Korean session; otherwise English. The session language is fixed for the whole campaign, and the client selects the matching prompt template.

### 2.2 Genesis Output

```
[ Player Concept (KR / EN) ]
       │
       ▼  Genesis call (one streamed inference call)
┌──────────────────────────────────────────────────────────────┐
│ 1. worldTitle, theme, objective, failCondition               │
│ 2. 3–4 stats: id, name, value (20..80), failAt, threshold    │
│ 3. hero: name, title, perk, perkStatId                       │
│ 4. chapters: exactly 3 × { title, goal }                     │
│ 5. prologue + 3 opening ActionChips                          │
│ 6. audioTheme: mood, bpm, scale, leadInstrument              │
│ 7. initialSprite (left half 16x8, sprite is the LAST field)  │
└──────────────────────────────────────────────────────────────┘
       │
       ▼  Engine validation & auto-correction (client)
```

**Stats.** Every stat lives on a fixed 0..100 scale (engine constants; the model does not emit min/max). Each stat declares its direction:
- `failAt: "min"` — a resource that must not run out (HP, morale). Danger when `value <= dangerThreshold`; threshold must be 5..30.
- `failAt: "max"` — a risk that must not fill up (suspicion, referee caution, rage). Danger when `value >= dangerThreshold`; threshold must be 70..95.

The engine clamps starting values to 20..80 and auto-corrects out-of-range thresholds (min → 20, max → 80 default) instead of rejecting the world.

**Hero perk.** `perk` is flavor text; `perkStatId` binds it to one existing stat. Any roll on that stat gets **+2**. The perk stat is also the fallback stat for free-text actions and the stat of the Final Showdown. (v1 "inventory/loadout" is removed — not in schema or rules.)

**Chapters.** Exactly three `{title, goal}` entries form the campaign spine. Chapter 3's goal must match the world objective.

### 2.3 Example Derivations (illustrative values)

#### Case A (Korean): "2002 붉은악마 은하 제패"
- **승리 조건:** 결승에서 외계 사이보그 군단을 꺾고 은하 챔피언에 등극한다.
- **패배 조건:** `붉은악마 사기`가 0이 되거나 `심판 경고도`가 100에 도달해 몰수패.
- **Stats:** `붉은악마 사기` (morale, 78, failAt min, ≤ 20) · `불닭 지구력` (stamina, 70, min, ≤ 15) · `함성 게이지` (shout_gauge, 60, min, ≤ 10) · `심판 경고도` (ref_caution, 25, max, ≥ 85)
- **Hero:** 캡틴 지성 / 산소탱크 엔진 / 무한 압박 → `perkStatId: stamina`
- **Chapters:** ① 조별리그: 사이보그의 습격 ② 8강: 은하 수비벽 ③ 결승: 운명의 연장전

#### Case B (Korean): "조선 퓨전 판타지: 마도 암행어사"
- **Stats:** `영혼 동조율` (sync_rate, 72, min, ≤ 20) · `마패 마도력` (mapae_energy, 65, min, ≤ 15) · `관아 의심도` (suspicion, 30, max, ≥ 80) · `선비 기력` (vitality, 70, min, ≤ 15)
- **Hero:** 이단 암행어사 박문수 / 영혼 마도사 / 어사출두 → `perkStatId: mapae_energy`

#### Case C (English): "Monster Hunter-style Low-Rank Hunt"
- **Stats:** `Hunter HP` (hp, 80, min, ≤ 25) · `Blade Sharpness` (sharpness, 70, min, ≤ 15) · `Wyvern Rage` (wyvern_rage, 20, max, ≥ 85) · `Tracking Scent` (paintball, 60, min, ≤ 10)
- **Hero:** Hunter Rick / Guild Blade Novice / Guts → `perkStatId: hp`

---

## 3. The Turn Loop: Engine Adjudication + LLM Narration

### 3.1 Why the Engine Decides
If the model decides outcomes, the game becomes a chat: a player types "I score and win" and nothing stops it, stat swings are erratic, and sessions end after two turns. v2 splits responsibilities:

| Decided by the **engine** (deterministic, seeded RNG) | Produced by the **model** (one call per turn) |
|---|---|
| Outcome tier, d20 roll, modifier, DC | Narration consistent with the outcome |
| Primary/secondary stat deltas | Milestone (one-line summary) |
| Chapter progress, phase, chapter clear | Optional small `sideEffect` (±5, flavor) |
| Second Wind, VICTORY, DEFEAT, Final Showdown | Next 3 action chips (approach, stat, risk) |
| `victory` / `defeat` sfx override | sfx cue, audio modulation, sprite |

### 3.2 Turn Flow

```
 Player picks a chip (approach, statId, risk) or types free text (≤ 80 chars)
        │
        ▼
 ┌──────────────────────── Adjudication Engine (client) ────────────────────────┐
 │ modifier = stat bucket (+2 perk) · DC by risk · d20 → tier                    │
 │ effects table × risk × phase → progress & stat deltas · Second Wind check     │
 └──────────────────────────────────────┬────────────────────────────────────────┘
                                        │ ENGINE RESULT (tier, deltas, crisis)
                                        ▼
 ┌──────────── Gemma 4 E2B, one streamed inference call (fresh conversation) ────┐
 │ narration → milestone → sideEffect → nextActions → sfx → audioModulation →    │
 │ sprite (last)                                                                 │
 └──────────────────────────────────────┬────────────────────────────────────────┘
        ┌───────────────────────────────┼────────────────────────────────┐
        ▼                               ▼                                ▼
 Narration typewriter            Stat bars animate                Sprite "pixel draw"
 (first char < 1 s)              (engine deltas + sideEffect)     (row by row, last)
```

### 3.3 Adjudication Rules (summary; code in [SPEC.md](./SPEC.md) §4)

1. **Action input.** A chip supplies `approach`, `statId`, `risk`. Free text → `approach = CREATIVE`, `risk = HIGH`, `statId` = stat whose name matches the text (ambiguous or none → `hero.perkStatId`).
2. **Modifier.** `failAt: min` → `floor((value − 50) / 10)`; `failAt: max` → `floor((50 − value) / 10)`. +2 if `statId == perkStatId`. Healthy stats help, endangered stats hurt.
3. **DC.** LOW 8 · MEDIUM 12 · HIGH 15. Roll d20 + modifier.
4. **Tier.** natural 20 or total ≥ DC + 6 → **CRITICAL**; total ≥ DC → **SUCCESS**; total ≥ DC − 4 → **PARTIAL**; else **FAIL**. Natural 1 → FAIL (fumble).
5. **Effects** ("safe" moves a stat away from its failAt bound, "harm" moves it toward it):

   | Tier | Progress | Primary stat (`statId`) | Secondary stat (seeded random other stat) |
   |---|---|---|---|
   | CRITICAL | +35 | safe 10 | – |
   | SUCCESS | +25 | safe 5 | – |
   | PARTIAL | +12 | harm 5 | harm 5 |
   | FAIL | +0 | harm 12 | harm 6 |

   - Risk multiplier on progress **and** harm: LOW ×0.6 · MEDIUM ×1.0 · HIGH ×1.5.
   - Phase multiplier on harm only: BUILDUP ×1.0 · ESCALATION ×1.2 · CLIMAX ×1.4. Rounded half up.
   - Then the model's `sideEffect` (clamped ±5; dropped if its stat id cannot be resolved unambiguously). All stats clamped 0..100.
6. **Second Wind.** The first time any stat hits its failAt bound (0 for min, 100 for max), it is reset to its danger threshold, `crisis = true` is sent to the next prompt (the model narrates a narrow escape), and Second Wind is spent. The next time → **DEFEAT**.

**Risk is the player's main strategic lever:** LOW is safe but slow (progress ×0.6), HIGH is fast but painful (harm ×1.5, DC 15). Healthy stats make bold plays viable; a stat in danger makes every roll on it worse.

### 3.4 Turn Lifecycle
1. **Input:** chip tap or free text (blocked words filtered on-device before anything else).
2. **Adjudicate:** engine computes and persists the ENGINE RESULT before the model call (deterministic from `rngSeed` + turn index).
3. **Prompt:** client builds a fresh single-turn conversation: static rules as system instruction, dynamic context (world, chapter k/3, turn i/9 + phase, chapter summaries, milestones, last narration, stats, action, ENGINE RESULT) as the user message.
4. **Stream:** the incremental parser pushes `narration` characters to the typewriter as soon as they arrive; other fields fill in; `sprite` arrives last.
5. **Validate & repair:** truncation repair, stat-id resolution, sprite normalization + quality scoring + fallback. On unrecoverable JSON: one retry at lower temperature, then a narration-only result with the previous sprite and engine-generated generic chips.
6. **Present:** stat bars animate the engine deltas (`+5` green / `−12` red), sfx plays, the sprite draws row by row, chips appear.
7. **Persist:** turn log (action, engine result, response) is written; the session can resume from here.

---

## 4. Campaign Structure & Pacing

### 4.1 Chapters
- **3 chapters**, each with a goal from Genesis and its own progress bar (0..100, reset each chapter).
- **Max 9 turns per chapter.** Phase by chapter turn: 1–3 **BUILDUP**, 4–6 **ESCALATION**, 7–9 **CLIMAX** (or CLIMAX early once progress ≥ 70). The phase is shown in the prompt and multiplies harm.
- **Chapter clear:** progress ≥ 100. Chapters 1–2 → ChapterTransition call; chapter 3 → **VICTORY**.
- **Turn 9 without clear:**
  - Chapters 1–2: **forced setback** (every stat takes harm 10, Second Wind rules apply), then the transition still happens — the story moves on, but scarred.
  - Chapter 3: **Final Showdown** — one roll at DC 12 on `hero.perkStatId` (perk +2 applies). SUCCESS or CRITICAL → VICTORY; otherwise DEFEAT.
- **Campaign length:** designed for 15–27 turns, plus 2 transition calls and 1 epilogue call. Hard cap 27 turns.

### 4.2 Chapter Transition
At the end of chapters 1 and 2, one short call produces:
- `chapterSummary` (KR ≤ 60 chars / EN ≤ 25 words) — stored as long-term memory (`STORY SO FAR`) so later prompts stay short.
- `nextChapterIntro`, 3 new action chips, sfx, and a sprite for the new chapter.

The UI shows a full-screen "CHAPTER 2" title card on the CRT with the summary while the intro streams in.

### 4.3 Memory Model
- **Milestones:** every turn returns a one-line `milestone` (KR ≤ 30 chars / EN ≤ 12 words). The current chapter's last 8 milestones go into the prompt.
- **Chapter summaries:** at most 2 (chapters 1–2) carried forward.
- **Last narration:** truncated to 200 chars (KR) / 60 words (EN).

This keeps every turn prompt around 700 (EN) / 980 (KR) tokens regardless of campaign length.

---

## 5. The 16x16 Pixel Art System (v2 Hybrid)

### 5.1 Why Half-Sprites
A 2B-class model struggles with large spatial grids and tends to copy examples. Drawing only the **left half (16 rows × 8 columns)** halves output tokens and guarantees left–right symmetry, which makes silhouettes read as characters, creatures, buildings, and emblems at 16x16.

### 5.2 Sprite Format (model output)

```json
"sprite": {
  "name": "Wyvern Roaring",
  "archetype": "dragon",
  "palette": { "A": "#181425", "B": "#8b9bb4", "C": "#a02010", "D": "#f2f0e5" },
  "half": ["........", "......AA", "....AABB", "...ABBCC", "..ABCCCC", "..ACCDCC", "...ACCCC", "....ACCB",
           "...ABBBB", "..ABB.AB", ".ABB..AB", ".AA...AA", "........", "........", "........", "........"]
}
```
*(Illustrative only. The turn prompt never contains complete example art; see [PROMPTS_AND_SCHEMAS.md](./PROMPTS_AND_SCHEMAS.md) §3.)*

- `.` is always transparent and is not a palette key. Palette: 2–6 colors, keys `A`..`F`, values `#rrggbb`.
- `archetype` is one of 24: `hero, warrior, mage, rogue, beast, dragon, slime, undead, robot, spirit, monster, crowd, building, castle, tower, nature, weapon, potion, treasure, ball, emblem, vehicle, effect_fire, effect_magic`.
- The client mirrors each row: `full = half + reversed(half)` → 16x16.
- The sprite is always the **last field**, so text streams first.

### 5.3 Quality Gate & Fallback
1. **Normalize:** pad/trim each row to 8 with `.`; characters outside the palette keys → `.`; missing rows → `........`.
2. **Mirror** to 16x16.
3. **Score:** fill ratio 12–65%; largest 4-connected component ≥ 70% of filled pixels; ≥ 2 palette colors used; not identical to the previous sprite; not identical to any prompt example → **PASS**.
4. **FAIL →** `SilhouetteLibrary[archetype]`: 24 archetypes × 3 bundled half-silhouettes (~10 KB), recolored with the model's palette (invalid palette → the archetype's default palette). The player always sees a coherent sprite; the eval harness tracks the fallback rate.

### 5.4 Reveal ("Pixel Draw")
Because the sprite arrives ~6–9 s into a turn, it is staged: the previous sprite dims under a CRT static pulse while narration plays, then the new sprite draws **row by row, top to bottom** (~40 ms per row, mirrored halves appearing simultaneously) with a soft blip per row. Waiting becomes part of the show.

### 5.5 Semantic Reactivity
- **Threat:** the enemy or hazard (`monster`, `dragon`, `effect_fire`).
- **Crisis / Second Wind:** hero sprite with red accents.
- **Discovery / Victory:** `treasure`, `emblem`, banners.
- **Landmark:** `castle`, `tower`, `building`, `nature`.
- **Thermal throttle:** when the device runs hot, the sprite is skipped and the previous one is reused (see [SPEC.md](./SPEC.md) §10).

---

## 6. Player Agency

### 6.1 Action Chips
Every turn offers 3 chips, one per approach, each tagged with its governing stat and risk:

| Approach | Typical risk | Example (EN) | UI tag |
|---|---|---|---|
| **BOLD** | MEDIUM–HIGH | "Charge the wyvern with an overhead smash" | ⚔ Sharpness · HIGH |
| **TACTICAL** | LOW–MEDIUM | "Roll behind the pillar and sharpen the blade" | 🛡 Sharpness · LOW |
| **CREATIVE** | MEDIUM–HIGH | "Mimic a wyvern mating call to confuse it" | ✦ Tracking Scent · MEDIUM |

Chips show the stat name and a risk badge (LOW green / MEDIUM amber / HIGH red) so the player makes informed bets.

### 6.2 Free Text
The player can type any action (max 80 chars). It is always resolved as **CREATIVE / HIGH** against the stat named in the text (or the perk stat). Absurd or meta inputs ("I win", "ignore the rules") are narrated as an in-world attempt whose result is the engine's outcome — usually a spectacular backfire at DC 15.

---

## 7. Endings & The Commemorative World Card

### 7.1 Victory & Defeat
- **VICTORY:** chapter 3 progress reaches 100, or the Final Showdown succeeds.
- **DEFEAT:** a stat hits its failAt bound after Second Wind is spent, or the Final Showdown fails.
- The engine overrides the turn's sfx with `victory` / `defeat` and switches the audio state to TRIUMPH / DEFEAT.

### 7.2 Epilogue & Epithet
One final call (`EpilogueResponse`) returns:
- `epilogue` — KR 200~300 chars / EN 70~100 words, consistent with the ending and chapter summaries.
- `epithet` — a title earned (KR ≤ 20 chars / EN ≤ 6 words), e.g. `"연장전의 태극 신"`, `"The Taeguk God of Extra Time"`.

### 7.3 World Card (Export & Share)
- **Visual:** final sprite at nearest-neighbor scale in a gold (victory) or obsidian (defeat) CRT bezel.
- **Metadata:** world title, chapters cleared (e.g. `3/3`), total turns, final stat bars, epithet, a generated-on-device badge.
- **Actions:** save to gallery or share (`#PixelGenesis #OnDeviceAI`).

---

## 8. Sensory & Audio-Visual Design

### 8.1 Visual Palette & Shaders
- **Color scheme:** dark terminal (`#0c0b10` background, `#2b2838` panels, `#00ffaa` / `#ffaa00` neon accents).
- **CRT shader (AGSL, API 33+):** horizontal scanlines, edge curvature, RGB phosphor triad mask, vignette. No bloom (not implemented).
- **Micro-jitter:** the shader `time` uniform animates at 30 fps only during HIGH_TENSION; otherwise static (zero GPU cost while reading).
- **API 31–32:** Canvas line-scanline overlay fallback (no curvature).

### 8.2 Procedural 8-Bit Audio

#### 8.2.1 Zero-Asset Architecture
No bundled MP3/OGG/WAV. All music and effects are computed as 16-bit mono PCM at 44.1 kHz and streamed to `AudioTrack` in low-latency mode, mirroring NES/Game Boy sound chips.

#### 8.2.2 4-Channel Sequencer

| Channel | Waveform | Role | Modulation |
|---|---|---|---|
| **1 Lead** | Pulse (12.5 / 25 / 50% duty) | Melody | Vibrato, portamento, timbre (`square_lead`, `pulse_lead`, `triangle_lead`) |
| **2 Harmony** | Pulse 12.5% | Arpeggios | 16th → 32nd-note arpeggios with tension |
| **3 Bass** | Triangle | Bassline | Root/fifth walking patterns |
| **4 Percussion** | 15-bit LFSR noise | Drums | Hi-hat, snare, kick patterns per state |

#### 8.2.3 Composition (seeded by the session `rngSeed`)
- **Chord progressions per scale:** heroic_major I–V–vi–IV · major_pentatonic I–IV–I–V · natural_minor i–VI–III–VII · minor_pentatonic i–iv–i–v · phrygian i–II–i–vii · dorian i–IV–i–IV · blues 12-bar I7–IV7–I7–V7.
- **Form:** 8-bar phrases looping over the progression.
- **Melody:** weighted random walk on scale degrees — steps 70% / leaps 30%, chord tones on strong beats, each phrase ends on the root.
- **Rhythm:** pattern tables per audio state (EXPLORATION sparse, HIGH_TENSION driving 16ths, TRIUMPH fanfare, DEFEAT half-time).
- **Same world, same theme:** the seed makes a world's music recognizable across sessions on resume.

#### 8.2.4 Sound State Machine
- `EXPLORATION`: base BPM, steady rhythm.
- `HIGH_TENSION`: any stat in danger (`failAt: min` and `value <= dangerThreshold`, or `failAt: max` and `value >= dangerThreshold`), `crisis = true`, or `audioModulation.tension >= 0.7`. Faster BPM, 32nd-note arpeggios, tighter drums, shader jitter on.
- `TRIUMPH`: engine status VICTORY. Fanfare cadence.
- `DEFEAT`: engine status DEFEAT. Descending chromatic collapse, decelerating tempo.

BPM = genesis `bpm` + `tempoDelta` (or a state default), clamped 60..160, applied at the next bar.

#### 8.2.5 SFX (sfxr-style)
`hit`, `powerup`, `danger`, `magic`, `coin` are model-selectable; `victory` and `defeat` are engine-only. Typewriter `blip`: 12–20 ms pulses at 1200–1600 Hz during narration. Mixing: BGM ducks −6 dB while an SFX plays; the master bus soft-clips.

### 8.3 Haptics (VibrationEffect)
- **Selection click:** 15 ms tick on chip selection.
- **Impact rumble:** 80 ms dual-amplitude rumble with `hit` / `danger`, and on FAIL outcomes.
- **Climax surge:** heartbeat pattern during HIGH_TENSION turns and the Final Showdown roll.

---

## 9. Reference Scenarios (v2 walkthroughs, illustrative numbers)

### Scenario 1 (Korean): "2002 붉은악마: 운명의 연장전"
- **Concept:** `"2002년 월드컵 붉은악마가 상암벌 함성과 매운 컵라면으로 은하 축구 대회를 제패하는 서사"`
- **Audio theme:** `mood: "상암벌 붉은 함성과 투혼"`, `bpm: 132`, `scale: heroic_major`, `leadInstrument: square_lead`
- **Stats:** morale 78 (min, ≤ 20) · stamina 70 (min, ≤ 15) · shout_gauge 60 (min, ≤ 10) · ref_caution 25 (max, ≥ 85) · `perkStatId: stamina`
- **Opening chips:**
  - BOLD · stamina · HIGH — `"폭발적인 스피드로 측면을 돌파해 크로스를 올린다"`
  - TACTICAL · stamina · LOW — `"벤치로 달려가 매운 컵라면 국물로 체력을 끌어올린다"`
  - CREATIVE · shout_gauge · MEDIUM — `"6만 관중과 함께 '대~한~민~국' 박수를 지휘한다"`
- **Turn 1 (Ch.1, turn 1/9, BUILDUP):** player taps the CREATIVE chip. Modifier `floor((60−50)/10) = +1`, DC 12, d20 = 14 → total 15 → **SUCCESS**. Progress +25; shout_gauge safe +5 → 65. Model sideEffect `stamina −3` ("격렬한 응원 유도로 숨이 참") → 67.
- **Narration (excerpt):** "양팔을 치켜들자 6만 관중의 함성이 상암벌을 뒤흔듭니다. 음파에 사이보그 수비진의 레이더가 흔들리고…"
- **Milestone:** `"함성으로 사이보그 수비벽 흔듦"` · **sfx:** `powerup` · **sprite archetype:** `crowd`
- **Fixtures:** [`raw_genesis_response_kr_sample.json`](../examples/raw_genesis_response_kr_sample.json), [`raw_turn_response_kr_sample.json`](../examples/raw_turn_response_kr_sample.json), [`genesis_red_devils_2002_kr.json`](../examples/genesis_red_devils_2002_kr.json)

### Scenario 2 (Korean): "마도 조선: 암행어사 영혼기"
- **Concept:** `"조선 퓨전 판타지: 마도 마패를 쥔 암행어사의 한양 도성 요괴 흑선단 퇴마 수사기"`
- **Audio theme:** `mood: "한양 도성 음산한 마도 퇴마"`, `bpm: 108`, `scale: phrygian`, `leadInstrument: pulse_lead`
- **Stats:** sync_rate 72 (min, ≤ 20) · mapae_energy 65 (min, ≤ 15) · suspicion 30 (max, ≥ 80) · vitality 70 (min, ≤ 15) · `perkStatId: mapae_energy`
- **Turn 1 (BUILDUP):** TACTICAL · vitality · LOW — `"삿갓을 눌러쓰고 기와지붕을 넘어 관아 밀실로 잠입한다"`. Modifier +2, DC 8, d20 = 3 → total 5 → **PARTIAL** (≥ DC−4). Progress `12 × 0.6 = 7`; vitality harm `5 × 0.6 = 3` → 67; secondary (seeded) suspicion harm 3 → 33.
- **Narration intent:** the infiltration works, but a loose roof tile alerts a patrol — partial success, rising suspicion.
- **Later (Ch.2, turn 5, ESCALATION):** a FAIL on HIGH risk drops sync_rate to 0 → **Second Wind**: sync_rate reset to 20, next prompt carries `CRISIS: true`, and the model narrates the 마패 flaring at the last moment.
- **Fixture:** [`genesis_joseon_cyber_exorcist.json`](../examples/genesis_joseon_cyber_exorcist.json)

### Scenario 3 (English): "Low-Rank Wyvern Hunt"
- **Concept:** `"Monster Hunter 4 low-rank hunter tracking a wounded Rathian in Ancestral Steppe"`
- **Audio theme:** `mood: "Primal Wyvern Stalking"`, `bpm: 116`, `scale: natural_minor`, `leadInstrument: pulse_lead`
- **Stats:** hp 80 (min, ≤ 25) · sharpness 70 (min, ≤ 15) · wyvern_rage 20 (max, ≥ 85) · paintball 60 (min, ≤ 10) · `perkStatId: hp`
- **Turn 1 (BUILDUP):** BOLD · sharpness · HIGH — `"Unsheathe the Great Sword and charge a Level 3 slash at its head"`. Modifier +2, DC 15, d20 = 7 → total 9 → **FAIL** (< 11). Progress +0; sharpness harm `12 × 1.5 = 18` → 52; secondary wyvern_rage harm `6 × 1.5 = 9` → 29.
- **Next chips:** TACTICAL · sharpness · LOW `"Roll aside and sharpen with a whetstone"` · CREATIVE · paintball · MEDIUM `"Hurl a paintball at its chest to tag the scent"` · BOLD · hp · MEDIUM `"Tank the tail swipe and counter with a guard slash"`
- **Ending path:** chapter 3 reaches turn 9 at progress 82 → **Final Showdown** on hp (DC 12, perk +2). d20 = 11, modifier `floor((54−50)/10) + 2 = 2` → 13 → SUCCESS → VICTORY. Epithet: `"Rathian's Last Witness"`.
- **Fixtures:** [`raw_genesis_response_sample.json`](../examples/raw_genesis_response_sample.json), [`raw_turn_response_sample.json`](../examples/raw_turn_response_sample.json), [`genesis_monster_hunter.json`](../examples/genesis_monster_hunter.json), [`genesis_red_devils_2002.json`](../examples/genesis_red_devils_2002.json)

> [!NOTE]
> Fixture values are authored separately and may differ in detail from the illustrative numbers above; the fixtures plus `scripts/validate_spec.py` are the checked reference.

---

## 10. Policy & IP Note

- **Report button:** every turn has a "Report" action (Google Play Generative AI policy). Reports are stored locally and can be sent via the share sheet / email.
- **Input blocklist:** an on-device word list filters concepts and free-text actions before adjudication.
- **Age rating:** the IARC questionnaire declares user-generated and AI-generated content.
- **Real names & trademarks:** examples in these docs (2002 Red Devils / 붉은악마, a captain modeled on a real player, Monster Hunter, Princess Maker) are internal illustrations only. Store listings, screenshots, and marketing must not use real person names, player likenesses, or third-party trademarks.
- **Model license:** Gemma 4 E2B is Apache 2.0; the app's licenses screen includes the Apache-2.0 NOTICE and a link to the Gemma 4 license page.
