# Technical Architecture & Specification (SPEC) — PixelGenesis v2

**Doc Version:** v2 (2026-10-10)  
**Target Platform:** Android, Kotlin 2.1+, Jetpack Compose, Material 3  
**SDK:** minSdk **31** (Android 12) · targetSdk 35 · AGSL CRT shader on API 33+, Canvas scanline fallback on API 31–32  
**AI Runtime:** **LiteRT-LM** (`com.google.ai.edge.litertlm:litertlm-android`) — single runtime  
**Model:** Gemma 4 E2B instruction-tuned, `gemma-4-E2B-it.litertlm` (2.588 GB, mixed 2/4/8-bit QAT), Apache 2.0  
**Architecture:** MVI + Clean Architecture, deterministic client-side adjudication engine  

Related docs: game rules in [GDD.md](./GDD.md), prompt templates in [PROMPTS_AND_SCHEMAS.md](./PROMPTS_AND_SCHEMAS.md), risk review and v2 resolution status in [FEASIBILITY_REVIEW.md](./FEASIBILITY_REVIEW.md), overview in [README.md](../README.md).

> [!IMPORTANT]
> Items marked **(verify per version)** depend on LiteRT-LM library versions or Play policies and must be confirmed in Phase 0. All token and latency numbers are estimates until replaced by Phase 0 measurements (§11).

---

## 1. System Architecture Overview

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ :app — Navigation, DI (Hilt), lifecycle, onboarding (device gate, download)  │
└───────────────────────────────────────┬──────────────────────────────────────┘
          ┌─────────────────────────────┴──────────────────────────────┐
          ▼                                                            ▼
┌─────────────────────────────┐                     ┌────────────────────────────────┐
│ :feature:genesis            │                     │ :feature:adventure             │
│ - Concept input             │                     │ - Turn screen, chips, stats    │
│ - Genesis streaming         │                     │ - Chapter transition, epilogue │
└──────────────┬──────────────┘                     │ - World Card, Report           │
               │                                    └───────────────┬────────────────┘
               └──────────────────────┬─────────────────────────────┘
                                      ▼
┌──────────────────────────────────────────────────────────────────────────────────────┐
│ :core                                                                                │
│ ┌────────────────┐ ┌────────────────┐ ┌────────────────┐ ┌────────────┐ ┌──────────┐ │
│ │ :core:ai       │ │ :core:engine   │ │ :core:renderer │ │ :core:audio│ │ :core:db │ │
│ │ LiteRtLmEngine │ │ Adjudication   │ │ SpritePipeline │ │ Composer   │ │ Room     │ │
│ │ PromptBuilder  │ │ Engine         │ │ Canvas + AGSL  │ │ Synth/sfxr │ │ sessions │ │
│ │ Streaming      │ │ GenesisNormal. │ │ Silhouette lib │ │ Mixer      │ │ turns    │ │
│ │ parser, repair │ │ (seeded RNG)   │ │ PNG exporter   │ │ Director   │ │ reports  │ │
│ └────────────────┘ └────────────────┘ └────────────────┘ └────────────┘ └──────────┘ │
│ ┌──────────────────────────────────────────────────────────────────────────────────┐ │
│ │ :core:model — GenesisResponse, TurnResponse, ActionChip, SpriteSpec, Sprite16,   │ │
│ │ StatState, EngineResult, CampaignState, AudioTheme                               │ │
│ └──────────────────────────────────────────────────────────────────────────────────┘ │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

`:core:engine` has no Android dependencies and is unit-testable on the JVM; the Phase 0 desktop harness reuses it.

---

## 2. On-Device AI Engine (`:core:ai`)

### 2.1 Model Artifacts (litert-community/gemma-4-E2B-it-litert-lm, checked 2026-10-10)

| File | Size | Target | Use in PixelGenesis |
|---|---|---|---|
| `gemma-4-E2B-it.litertlm` | **2.588 GB** | Universal CPU/GPU (default) | **Primary download** |
| `gemma-4-E2B-it-gpu.litertlm` | 2.008 GB | GPU variant (not described in README) | Candidate; contents/text-only status **TO VERIFY in Phase 0** |
| `gemma-4-E2B-it_qualcomm_sm8750.litertlm` | 3.016 GB | Snapdragon 8 Elite NPU | Not in v1 scope |
| `gemma-4-E2B-it_Google_Tensor_G5.litertlm` | 3.114 GB | Tensor G5 NPU | Not in v1 scope |
| `gemma-4-E2B-it_Google_Tensor_G6.litertlm` | 3.314 GB | Tensor G6 NPU | Not in v1 scope |
| `gemma-4-E2B-it-web.task` | 2.004 GB | MediaPipe, web only (maintenance mode) | Not used |

- **Quantization:** Google's QAT-based "Gemma-4 mobile quantization scheme" — **mixed 2-bit / 4-bit / 8-bit weights**. 4-bit-class quantization is therefore already built in; there is no separate "INT4 `.task`" file.
- **Parameters:** 5.1B total, ~2.3B effective. **PLE = Per-Layer Embeddings**: the 1.12 GB embedding parameters are memory-mapped, not resident.
- **Memory:** text-only in-memory weights as low as ~0.8 GB; vision/audio encoders load on demand (unused here). Benchmark CPU memory on S26 Ultra GPU backend: 676 MB.
- **Context:** the LiteRT-LM artifact supports **up to 32K tokens**. PixelGenesis configures **3,072** (§2.5).
- **License:** **Apache 2.0** (model card; license page ai.google.dev/gemma/docs/gemma_4_license). Obligation: ship the Apache-2.0 license text and NOTICE in the app's licenses screen.

**Reference benchmarks (Samsung S26 Ultra; 1024 prefill / 256 decode / 2048 context):**

| Backend | Prefill | Decode | TTFT | CPU memory |
|---|---|---|---|---|
| GPU | 3,808 tok/s | **52.1 tok/s** | 0.3 s | 676 MB |
| GPU + speculative decoding | – | 66.5 tok/s free-form (91.7 summarize) | – | – |
| CPU | – | 46.9 tok/s | 1.8 s | 1,733 MB |

Speculative decoding (GPU) requires a model file downloaded after 2026-05-05 **(verify per version)**. iPhone 17 Pro GPU: 56.5 tok/s (reference only).

### 2.2 Runtime Decision & Alternatives

| Option | Status | Notes |
|---|---|---|
| **LiteRT-LM + `.litertlm`** | **Chosen** | Official artifact, GPU/NPU, streaming Kotlin API, chat template applied by `Conversation`. **No JSON-schema constrained decoding in the Kotlin API** → prompt contract + repair parser (§3.3). |
| llama.cpp + GGUF `Q4_K_M` (3.46 GB; `Q4_0` 3.38 GB, `Q8_0` 4.97 GB) | Fallback | Larger than `.litertlm` but supports **GBNF grammar-constrained decoding**. Adopt only if the Phase 0 JSON validity gate fails. |
| Android AICore (Gemini Nano, Gemma 4 based) | Future option | Google's recommended production path on supported devices; device-limited, less control over prompts/sampling. |
| MediaPipe LLM Inference | Not used | Maintenance mode; Gemma 4 is distributed as `.litertlm`. |

### 2.3 Integration (verified API surface)

**Gradle & manifest**

```kotlin
// build.gradle.kts (:core:ai)
dependencies {
    implementation("com.google.ai.edge.litertlm:litertlm-android:<version>") // pin after Phase 0
}
```

```xml
<!-- AndroidManifest.xml, inside <application>: required for the GPU backend -->
<uses-native-library android:name="libOpenCL.so" android:required="false" />
<uses-native-library android:name="libvndksupport.so" android:required="false" />
```

**Engine wrapper**

```kotlin
package com.pixelgenesis.core.ai

import android.content.Context
import com.google.ai.edge.litertlm.Backend
import com.google.ai.edge.litertlm.Contents
import com.google.ai.edge.litertlm.ConversationConfig
import com.google.ai.edge.litertlm.Engine
import com.google.ai.edge.litertlm.EngineConfig
import com.google.ai.edge.litertlm.SamplerConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.withContext
import java.io.File

data class SamplerSettings(
    val topK: Int = 40,
    val topP: Double = 0.95,
    val temperature: Double = 0.7, // swept in Phase 0; retry uses 0.4
)

interface LlmEngine {
    suspend fun initialize()
    /** One inference call: fresh single-turn conversation, streamed text chunks. */
    fun stream(systemInstruction: String, userMessage: String, sampler: SamplerSettings): Flow<String>
    fun close()
}

class LiteRtLmEngine(
    private val context: Context,
    private val modelFile: File,
) : LlmEngine {

    private var engine: Engine? = null

    override suspend fun initialize() {
        withContext(Dispatchers.IO) {
            val config = EngineConfig(
                modelPath = modelFile.absolutePath,
                backend = Backend.GPU(),            // CPU fallback is not supported for play (§2.6)
                cacheDir = context.cacheDir.path,   // speeds up second and later loads
            )
            // Context size (3,072) is set via the EngineConfig token-limit parameter (verify per version).
            engine = Engine(config).also { it.initialize() } // can take ~10 s: CRT boot animation meanwhile
        }
    }

    override fun stream(
        systemInstruction: String,
        userMessage: String,
        sampler: SamplerSettings,
    ): Flow<String> = flow {
        val active = checkNotNull(engine) { "LiteRtLmEngine.initialize() not called" }
        val conversationConfig = ConversationConfig(
            systemInstruction = Contents.of(systemInstruction),
            samplerConfig = SamplerConfig(
                topK = sampler.topK,
                topP = sampler.topP,
                temperature = sampler.temperature,
            ),
            // Sampling seed parameter: verify per version. Engine RNG (rngSeed) is independent of it.
        )
        active.createConversation(conversationConfig).use { conversation ->
            conversation.sendMessageAsync(userMessage).collect { message ->
                emit(message.toString()) // Message.toString() yields the text chunk (official sample)
            }
        }
    }.flowOn(Dispatchers.Default)

    override fun close() {
        engine?.close()
        engine = null
    }
}
```

**Conversation policy:** every call (genesis, turn, transition, epilogue) creates a **fresh single-turn conversation**: `systemInstruction` = static rules for that call type, user message = dynamic context. There is no cross-turn KV reuse; prefill of ~1k tokens costs ~0.3 s on GPU, which is cheaper than managing a growing conversation. The `Conversation` applies Gemma's chat template — raw template tokens are never hand-inserted. Tool calling (`@Tool` / `ToolSet`) exists in the API but is not used.

**Failure policy per call:** stream → repair → validate. If unrecoverable: retry once with `temperature = 0.4`. If the retry fails: turn calls fall back to "narration only" (whatever narration was streamed, previous sprite, engine-generated generic chips — one per approach on the last used stat, risk MEDIUM); genesis shows an error and offers to retry.

### 2.4 Call Types

| Call | When | Output schema (§3) | Typical output tokens (KR) |
|---|---|---|---|
| Genesis | session start | `GenesisResponse` | ~650 |
| Turn | every turn | `TurnResponse` | ~460 |
| ChapterTransition | end of chapters 1 and 2 | `ChapterTransitionResponse` | ~380 |
| Epilogue | VICTORY / DEFEAT | `EpilogueResponse` | ~220 |

### 2.5 Token Budget & Latency (v2 estimates)

| Turn prompt component | EN | KR |
|---|---|---|
| System instruction + rules | ~260 | ~320 |
| World + chapter + turn/phase | ~80 | ~120 |
| Chapter summaries (≤ 2) | ~60 | ~90 |
| Milestones (≤ 8, current chapter) | ~100 | ~160 |
| Last narration (truncated) | ~80 | ~120 |
| Stats | ~60 | ~80 |
| Player action + ENGINE RESULT | ~60 | ~90 |
| **Input total** | **~700** | **~980** |
| Narration | ~90 | ~150 |
| Milestone + sideEffect | ~35 | ~45 |
| nextActions (3 chips with tags) | ~80 | ~110 |
| sfx + audioModulation | ~20 | ~20 |
| Sprite (name, archetype, palette ≤ 6, half 16x8) | ~130 | ~135 |
| **Output total** | **~355** | **~460** |

- **Context setting:** 3,072 tokens → headroom ~1,600 tokens in the worst KR case. Prompt size is bounded by design (milestones ≤ 8, summaries ≤ 2, last narration truncated), so there is no rolling-compaction logic.
- **Latency (S26 Ultra GPU, 52 tok/s; 66 tok/s with speculative decoding):**

| Milestone in a turn | KR | EN |
|---|---|---|
| TTFT | ~0.3 s | ~0.3 s |
| First narration character visible | < 1 s | < 1 s |
| Narration complete | ~2–3 s | ~2–3 s |
| Sprite received (last field) | ~6–9 s | ~5–7 s |
| **Full turn** | **~7–9 s** | **~5–7 s** |

Phase 0 replaces every number in this section with measurements (including the real Korean/English token ratio).

### 2.6 Device Gate

```kotlin
package com.pixelgenesis.core.ai.device

import android.app.ActivityManager
import android.content.Context
import android.os.Build

sealed interface GateResult {
    data object Ok : GateResult
    data class Slow(val tokensPerSecond: Double) : GateResult
    data class Blocked(val reason: BlockReason) : GateResult
}

enum class BlockReason { SDK_TOO_OLD, RAM_TOO_LOW, GPU_INIT_FAILED, TOO_SLOW, STORAGE_LOW }

object DeviceGate {
    private const val MIN_TOTAL_MEM_BYTES = 7_500_000_000L // "8 GB class"
    const val OK_TOKENS_PER_SECOND = 20.0
    const val BLOCK_TOKENS_PER_SECOND = 12.0

    /** Static checks before download. */
    fun precheck(context: Context): GateResult {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.S) return GateResult.Blocked(BlockReason.SDK_TOO_OLD)
        val memoryInfo = ActivityManager.MemoryInfo()
        context.getSystemService(ActivityManager::class.java).getMemoryInfo(memoryInfo)
        if (memoryInfo.totalMem < MIN_TOTAL_MEM_BYTES) return GateResult.Blocked(BlockReason.RAM_TOO_LOW)
        return GateResult.Ok
    }

    /** First-run benchmark result after a 128-token decode on the GPU backend. */
    fun classify(tokensPerSecond: Double): GateResult = when {
        tokensPerSecond >= OK_TOKENS_PER_SECOND -> GateResult.Ok
        tokensPerSecond >= BLOCK_TOKENS_PER_SECOND -> GateResult.Slow(tokensPerSecond)
        else -> GateResult.Blocked(BlockReason.TOO_SLOW)
    }
}
```

- GPU backend initialization failure → `Blocked(GPU_INIT_FAILED)` with an explanation screen. **CPU fallback is not offered for play.**
- Benchmark: fixed prompt asking for a 128-token response; tokens/s measured from streamed chunk count over decode time (chunk ≈ token; verify per version) and cached with the model checksum.
- `Slow` (12–20 tok/s) shows a warning ("turns may take 15–25 s") and lets the player continue.

### 2.7 Distribution & Onboarding

The model is **not** in the APK.

```mermaid
flowchart LR
    A["Device gate precheck"] --> B["Storage check >= 3.5 GB free"]
    B --> C["Wi-Fi recommendation"]
    C --> D["Resumable download"]
    D --> E["SHA-256 verification"]
    E --> F["Apache-2.0 NOTICE + Gemma 4 license link"]
    F --> G["Engine init with cacheDir (CRT boot animation, ~10 s)"]
    G --> H["128-token benchmark → Ok / Slow / Blocked"]
```

- Download: HTTP range requests (resume), progress UI, stored under `filesDir/models/`, verified against a pinned SHA-256 before first use; mismatch deletes the partial file and restarts.
- Delivery channel: **Play Asset Delivery / Play for On-device AI** vs self-hosted CDN — pack size limits and policy **TO VERIFY in Phase 0**.

---

## 3. Schemas v2 & Resilient Parsing

### 3.1 Model Output Schemas (JSON Schema, draft-07 bundle)

Field order in each object is part of the prompt contract (text first, sprite last); JSON Schema does not enforce order, the eval harness does.

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "$id": "pixelgenesis-v2.schema.json",
  "definitions": {
    "StatId": { "type": "string", "pattern": "^[a-z][a-z0-9_]{0,31}$" },
    "ActionChip": {
      "type": "object",
      "required": ["text", "approach", "statId", "risk"],
      "additionalProperties": false,
      "properties": {
        "text": { "type": "string", "minLength": 1, "maxLength": 80 },
        "approach": { "enum": ["BOLD", "TACTICAL", "CREATIVE"] },
        "statId": { "$ref": "#/definitions/StatId", "description": "Must equal an existing stat id (checked by engine)" },
        "risk": { "enum": ["LOW", "MEDIUM", "HIGH"] }
      }
    },
    "ActionChips": {
      "type": "array", "minItems": 3, "maxItems": 3,
      "items": { "$ref": "#/definitions/ActionChip" }
    },
    "Archetype": {
      "enum": ["hero", "warrior", "mage", "rogue", "beast", "dragon", "slime", "undead", "robot", "spirit",
               "monster", "crowd", "building", "castle", "tower", "nature", "weapon", "potion", "treasure",
               "ball", "emblem", "vehicle", "effect_fire", "effect_magic"]
    },
    "Sprite": {
      "type": "object",
      "required": ["name", "archetype", "palette", "half"],
      "additionalProperties": false,
      "properties": {
        "name": { "type": "string", "minLength": 1, "maxLength": 40 },
        "archetype": { "$ref": "#/definitions/Archetype" },
        "palette": {
          "type": "object",
          "minProperties": 2, "maxProperties": 6,
          "propertyNames": { "enum": ["A", "B", "C", "D", "E", "F"] },
          "additionalProperties": { "type": "string", "pattern": "^#[0-9a-fA-F]{6}$" }
        },
        "half": {
          "type": "array", "minItems": 16, "maxItems": 16,
          "items": { "type": "string", "pattern": "^[.A-F]{8}$" },
          "description": "Left half, 16 rows x 8 cols. '.' is transparent and never a palette key."
        }
      }
    },
    "Sfx": { "enum": ["hit", "powerup", "danger", "magic", "coin", "none"] },
    "AudioTheme": {
      "type": "object",
      "required": ["mood", "bpm", "scale", "leadInstrument"],
      "additionalProperties": false,
      "properties": {
        "mood": { "type": "string" },
        "bpm": { "type": "integer", "minimum": 60, "maximum": 160 },
        "scale": { "enum": ["major_pentatonic", "minor_pentatonic", "natural_minor", "phrygian", "dorian", "blues", "heroic_major"] },
        "leadInstrument": { "enum": ["square_lead", "pulse_lead", "triangle_lead"] }
      }
    },
    "GenesisStat": {
      "type": "object",
      "required": ["id", "name", "value", "failAt", "dangerThreshold"],
      "additionalProperties": false,
      "properties": {
        "id": { "$ref": "#/definitions/StatId" },
        "name": { "type": "string", "minLength": 1, "maxLength": 20 },
        "value": { "type": "integer", "minimum": 20, "maximum": 80 },
        "failAt": { "enum": ["min", "max"] },
        "dangerThreshold": { "type": "integer" }
      },
      "if": { "properties": { "failAt": { "const": "min" } } },
      "then": { "properties": { "dangerThreshold": { "minimum": 5, "maximum": 30 } } },
      "else": { "properties": { "dangerThreshold": { "minimum": 70, "maximum": 95 } } }
    },
    "GenesisResponse": {
      "type": "object",
      "required": ["worldTitle", "theme", "objective", "failCondition", "stats", "hero", "chapters",
                   "prologue", "openingActions", "audioTheme", "initialSprite"],
      "additionalProperties": false,
      "properties": {
        "worldTitle": { "type": "string" },
        "theme": { "type": "string" },
        "objective": { "type": "string" },
        "failCondition": { "type": "string" },
        "stats": { "type": "array", "minItems": 3, "maxItems": 4, "items": { "$ref": "#/definitions/GenesisStat" } },
        "hero": {
          "type": "object",
          "required": ["name", "title", "perk", "perkStatId"],
          "additionalProperties": false,
          "properties": {
            "name": { "type": "string" },
            "title": { "type": "string" },
            "perk": { "type": "string" },
            "perkStatId": { "$ref": "#/definitions/StatId", "description": "Must equal one of stats[].id" }
          }
        },
        "chapters": {
          "type": "array", "minItems": 3, "maxItems": 3,
          "items": {
            "type": "object", "required": ["title", "goal"], "additionalProperties": false,
            "properties": { "title": { "type": "string" }, "goal": { "type": "string" } }
          }
        },
        "prologue": { "type": "string" },
        "openingActions": { "$ref": "#/definitions/ActionChips" },
        "audioTheme": { "$ref": "#/definitions/AudioTheme" },
        "initialSprite": { "$ref": "#/definitions/Sprite" }
      }
    },
    "TurnResponse": {
      "type": "object",
      "required": ["narration", "milestone", "sideEffect", "nextActions", "sfx", "sprite"],
      "additionalProperties": false,
      "properties": {
        "narration": { "type": "string", "description": "KR 120~200 chars / EN 45~70 words (checked by language-aware validator)" },
        "milestone": { "type": "string", "description": "KR <= 30 chars / EN <= 12 words" },
        "sideEffect": {
          "oneOf": [
            { "type": "null" },
            {
              "type": "object", "required": ["id", "delta", "reason"], "additionalProperties": false,
              "properties": {
                "id": { "type": "string" },
                "delta": { "type": "integer", "minimum": -5, "maximum": 5 },
                "reason": { "type": "string" }
              }
            }
          ]
        },
        "nextActions": { "$ref": "#/definitions/ActionChips" },
        "sfx": { "$ref": "#/definitions/Sfx" },
        "audioModulation": {
          "type": "object", "additionalProperties": false,
          "properties": {
            "tension": { "type": "number", "minimum": 0, "maximum": 1 },
            "tempoDelta": { "type": "integer", "minimum": -30, "maximum": 30 }
          }
        },
        "sprite": { "$ref": "#/definitions/Sprite" }
      }
    },
    "ChapterTransitionResponse": {
      "type": "object",
      "required": ["chapterSummary", "nextChapterIntro", "nextActions", "sfx", "sprite"],
      "additionalProperties": false,
      "properties": {
        "chapterSummary": { "type": "string", "description": "KR <= 60 chars / EN <= 25 words" },
        "nextChapterIntro": { "type": "string" },
        "nextActions": { "$ref": "#/definitions/ActionChips" },
        "sfx": { "$ref": "#/definitions/Sfx" },
        "sprite": { "$ref": "#/definitions/Sprite" }
      }
    },
    "EpilogueResponse": {
      "type": "object",
      "required": ["epilogue", "epithet"],
      "additionalProperties": false,
      "properties": {
        "epilogue": { "type": "string", "description": "KR 200~300 chars / EN 70~100 words" },
        "epithet": { "type": "string", "description": "KR <= 20 chars / EN <= 6 words" }
      }
    }
  }
}
```

**Key changes from v1:** the model no longer emits `statDeltas` or `status` (engine-owned); `min`/`max` removed (engine constants 0/100); `failAt` and `perkStatId` added; `chapters` added; inventory dropped; chips are objects; `victory`/`defeat` sfx are engine-only; sprites are half-width with `archetype`; `.` is never a palette key.

### 3.2 Encoding & Identifier Rules
- **Player-facing strings** (titles, names, narration, milestone, chip `text`, `reason`, `sprite.name`, `mood`, summaries, epilogue, epithet): UTF-8, in the session language.
- **Identifiers** (`stats[].id`, `perkStatId`, chip `statId`, `sideEffect.id`): ASCII `lower_snake_case`. The model sometimes emits a display name instead; `resolveStatId` (§3.4) maps it back.
- **Enums** (`failAt`, `approach`, `risk`, `archetype`, `sfx`, `scale`, `leadInstrument`): fixed ASCII; Kotlin `enum` with coercion of unknown values to a documented default (`archetype` → `emblem`, `sfx` → `none`, `risk` → `MEDIUM`, `approach` → `CREATIVE`).

### 3.3 Streaming Parser & Truncation Repair

The parser has two cooperating parts:

1. **`FieldStreamer`** — incremental: watches the stream for the first top-level text field (`narration`, `nextChapterIntro`, or `epilogue`) and emits decoded characters **before the string closes**, so the typewriter starts within ~1 s.
2. **`JsonRepair`** — on stream end (or cut-off): strips fences/noise, scans with a string-aware state machine, removes dangling commas **inside the scanner** (never with a global regex that could touch string contents), and on truncation **rewinds to the last complete key:value pair** before closing open brackets. A dangling key (`..., "pal`) is never emitted.

```kotlin
package com.pixelgenesis.core.ai.parser

/** Emits decoded characters of one top-level string field while it is still streaming. */
class FieldStreamer(fieldName: String) {
    private val keyPattern = Regex("\"" + Regex.escape(fieldName) + "\"\\s*:\\s*\"")
    private val seekBuffer = StringBuilder()
    private var state = State.SEEK
    private var escapePending = false
    private val unicodeDigits = StringBuilder()

    private enum class State { SEEK, IN_VALUE, DONE }

    /** Returns the newly decoded field text contained in [chunk] (possibly empty). */
    fun feed(chunk: String): String {
        val out = StringBuilder()
        var input = chunk
        if (state == State.SEEK) {
            seekBuffer.append(chunk)
            val match = keyPattern.find(seekBuffer) ?: return ""
            input = seekBuffer.substring(match.range.last + 1)
            seekBuffer.clear()
            state = State.IN_VALUE
        }
        if (state == State.DONE) return ""
        for (ch in input) {
            when {
                unicodeDigits.isNotEmpty() || (escapePending && ch == 'u') -> {
                    if (escapePending) { escapePending = false; unicodeDigits.append('u'); continue }
                    unicodeDigits.append(ch)
                    if (unicodeDigits.length == 5) {
                        unicodeDigits.substring(1).toIntOrNull(16)?.let { out.append(it.toChar()) }
                        unicodeDigits.clear()
                    }
                }
                escapePending -> {
                    escapePending = false
                    out.append(
                        when (ch) {
                            'n' -> '\n'; 't' -> '\t'; 'r' -> '\r'; 'b' -> '\b'; 'f' -> '\u000C'
                            else -> ch // \" \\ \/
                        }
                    )
                }
                ch == '\\' -> escapePending = true
                ch == '"' -> { state = State.DONE; break }
                else -> out.append(ch)
            }
        }
        return out.toString()
    }
}

object JsonRepair {
    private class Frame(val open: Char) {
        var expectKey: Boolean = open == '{'
    }

    /**
     * Returns a syntactically closed JSON object, or null if no complete key:value pair exists.
     * - text before the first '{' and after the matching final '}' is ignored (fences, chatter)
     * - trailing commas are dropped by the scanner, never inside strings
     * - on truncation, output is cut back to the last safe point, then open containers are closed
     */
    fun repair(raw: String): String? {
        val start = raw.indexOf('{')
        if (start < 0) return null
        val stack = ArrayList<Frame>()
        val out = StringBuilder()
        var inString = false
        var stringIsKey = false
        var escape = false
        var inPrimitive = false
        var pendingComma = false
        var safeEnd = -1
        var safeStack: List<Char> = emptyList()

        fun markSafe() {
            safeEnd = out.length
            safeStack = stack.map { it.open }
        }

        fun completeValue() {
            if (stack.isNotEmpty()) markSafe()
        }

        fun endPrimitive() {
            if (inPrimitive) {
                inPrimitive = false
                completeValue()
            }
        }

        fun flushComma(next: Char) {
            if (pendingComma) {
                pendingComma = false
                if (next != '}' && next != ']') out.append(',')
            }
        }

        for (i in start until raw.length) {
            val ch = raw[i]
            if (inString) {
                out.append(ch)
                when {
                    escape -> escape = false
                    ch == '\\' -> escape = true
                    ch == '"' -> {
                        inString = false
                        if (!stringIsKey) completeValue()
                    }
                }
                continue
            }
            if (ch.isWhitespace()) {
                endPrimitive()
                continue
            }
            when (ch) {
                '"' -> {
                    flushComma(ch)
                    val top = stack.lastOrNull()
                    stringIsKey = top != null && top.open == '{' && top.expectKey
                    inString = true
                    out.append(ch)
                }
                '{', '[' -> {
                    flushComma(ch)
                    stack.add(Frame(ch))
                    out.append(ch)
                    markSafe() // an empty container can be closed validly
                }
                '}', ']' -> {
                    endPrimitive()
                    flushComma(ch)
                    val expected = if (ch == '}') '{' else '['
                    if (stack.lastOrNull()?.open == expected) {
                        stack.removeAt(stack.lastIndex)
                        out.append(ch)
                        if (stack.isEmpty()) return out.toString() // complete document
                        completeValue()
                    }
                }
                ':' -> {
                    stack.lastOrNull()?.expectKey = false
                    out.append(ch)
                }
                ',' -> {
                    endPrimitive()
                    stack.lastOrNull()?.let { if (it.open == '{') it.expectKey = true }
                    pendingComma = true
                }
                else -> {
                    flushComma(ch)
                    inPrimitive = true
                    out.append(ch)
                }
            }
        }

        // Truncated: rewind to the last complete key:value pair / array element.
        if (safeEnd < 0) return null
        val repaired = StringBuilder(out.substring(0, safeEnd))
        for (open in safeStack.asReversed()) repaired.append(if (open == '{') '}' else ']')
        return repaired.toString()
    }
}
```

After `repair`, the result is decoded with `Json { ignoreUnknownKeys = true; isLenient = true; coerceInputValues = true }`. Missing required fields after a rewind are handled by the per-call failure policy (§2.3): e.g. a turn that lost only its `sprite` keeps narration/chips and reuses the previous sprite.

### 3.4 Stat-ID Resolution (ambiguity → null)

```kotlin
package com.pixelgenesis.core.ai.parser

import com.pixelgenesis.core.model.StatState

object StatResolver {
    private fun norm(s: String) = s.replace(" ", "").lowercase()

    /**
     * Tier 1: case-insensitive id match. Tier 2: exact normalized name match.
     * Tier 3: substring containment — only if exactly one candidate, otherwise null.
     */
    fun resolveStatId(rawId: String, stats: List<StatState>): String? {
        val raw = rawId.trim()
        if (raw.isEmpty()) return null
        stats.firstOrNull { it.id.equals(raw, ignoreCase = true) }?.let { return it.id }
        val cleanRaw = norm(raw)
        stats.firstOrNull { norm(it.name) == cleanRaw }?.let { return it.id }
        val candidates = stats.filter {
            val name = norm(it.name)
            name.contains(cleanRaw) || cleanRaw.contains(name)
        }
        return candidates.singleOrNull()?.id
    }

    /** Free-text action → stat whose name (or a >= 2-char name token) appears in the text; ambiguous → null. */
    fun resolveFromFreeText(text: String, stats: List<StatState>): String? {
        val cleanText = norm(text)
        val candidates = stats.filter { stat ->
            norm(stat.name) in cleanText ||
                stat.name.split(' ').any { token -> token.length >= 2 && norm(token) in cleanText }
        }
        return candidates.singleOrNull()?.id
    }
}
```

### 3.5 Genesis Normalization (engine-side validation)

```kotlin
package com.pixelgenesis.core.engine

import com.pixelgenesis.core.model.FailAt
import com.pixelgenesis.core.model.GenesisResponse
import com.pixelgenesis.core.model.StatState

object GenesisNormalizer {
    sealed interface Result {
        data class Ok(val stats: List<StatState>, val perkStatId: String) : Result
        data class Reject(val reason: String) : Result // triggers the genesis retry
    }

    fun normalize(genesis: GenesisResponse): Result {
        if (genesis.stats.size !in 3..4) return Result.Reject("stats count ${genesis.stats.size}")
        if (genesis.chapters.size != 3) return Result.Reject("chapters count ${genesis.chapters.size}")
        if (genesis.stats.map { it.id }.toSet().size != genesis.stats.size) return Result.Reject("duplicate stat ids")

        val stats = genesis.stats.map { s ->
            val failAt = s.failAt
            val threshold = when (failAt) {
                FailAt.MIN -> if (s.dangerThreshold in 5..30) s.dangerThreshold else 20
                FailAt.MAX -> if (s.dangerThreshold in 70..95) s.dangerThreshold else 80
            }
            StatState(s.id, s.name, s.value.coerceIn(20, 80), failAt, threshold)
        }
        val perk = genesis.hero.perkStatId.let { raw ->
            stats.firstOrNull { it.id == raw }?.id
                ?: stats.firstOrNull { it.failAt == FailAt.MIN }?.id
                ?: stats.first().id
        }
        return Result.Ok(stats, perk)
    }
}
```

Chips whose `statId` does not resolve are re-bound with `StatResolver.resolveStatId`; if still unresolved they fall back to `perkStatId`.

---

## 4. Adjudication Engine (`:core:engine`)

Deterministic, pure Kotlin. The d20 comes from `Random(rngSeed xor (globalTurnIndex × GOLDEN))` and is **recorded** in `engineJson`; the secondary-stat pick uses the portable `mix32(rngSeed, turnIndex)` hash (unsigned 32-bit ops), so any turn replays identically from the session seed plus the recorded roll — in Kotlin and in the Python reference engine of `scripts/validate_spec.py` (resume, bug reports, eval harness). Audit `DeltaReason` codes serialize as `primary`, `secondary`, `secondWind`, `setback`; the model `sideEffect` is applied after the engine block and stored separately.

### 4.1 Rules Recap
- **Action:** chip → `approach/statId/risk`. Free text (≤ 80 chars) → `CREATIVE`, `HIGH`, `statId = resolveFromFreeText(...) ?: perkStatId`.
- **Modifier:** `failAt=min`: `floor((value − 50) / 10)`; `failAt=max`: `floor((50 − value) / 10)`; **+2** if `statId == perkStatId`.
- **DC:** LOW 8 · MEDIUM 12 · HIGH 15. Roll d20.
- **Tier:** nat 20 or total ≥ DC+6 → CRITICAL · total ≥ DC → SUCCESS · total ≥ DC−4 → PARTIAL · else FAIL · nat 1 → FAIL (`fumble = true`).
- **Effects (base):** CRITICAL +35 progress, primary safe 10 · SUCCESS +25, safe 5 · PARTIAL +12, primary harm 5, secondary harm 5 · FAIL +0, primary harm 12, secondary harm 6. "Safe" = toward safety (`min`: +, `max`: −), "harm" = toward danger. Secondary = seeded random *other* stat.
- **Multipliers:** risk on progress and harm (LOW 0.6 / MEDIUM 1.0 / HIGH 1.5); phase on harm only (BUILDUP 1.0 / ESCALATION 1.2 / CLIMAX 1.4). **Rounding:** one round-half-up of the full product, computed in integer tenths (no floating-point drift): `progress = (base × r10 + 5) / 10`, `harm = (base × r10 × p10 + 50) / 100`. Safe amounts are not multiplied.
- **Clamp** all stats to 0..100. Chapter progress capped at 100.
- **Phase:** chapter turn 1–3 BUILDUP, 4–6 ESCALATION, 7–9 CLIMAX; CLIMAX early if progress (before this roll) ≥ 70.
- **Second Wind:** after deltas, any stat at its failAt bound (0 for `min`, 100 for `max`): if unused → every such stat is set to its `dangerThreshold`, `crisis = true` for **this turn's** prompt (model narrates a narrow escape), Second Wind spent; else → **DEFEAT**.
- **Chapter end:** progress ≥ 100 → chapters 1–2 `CHAPTER_CLEAR` (transition call), chapter 3 `VICTORY`. Turn 9 without clear → chapters 1–2: forced setback (every stat harm 10, flat; Second Wind check again) then `CHAPTER_CLEAR`; chapter 3: **Final Showdown** — one d20 roll vs DC 12 on `perkStatId` (perk +2): SUCCESS/CRITICAL → VICTORY, else DEFEAT.
- **Order:** roll → effects → clamp → Second Wind/DEFEAT → chapter clear → turn-9 rules. DEFEAT takes precedence over clear.
- **Model `sideEffect`:** applied **after** the model call, resolved with `resolveStatId` (ambiguous/unknown → dropped), clamped to ±5 and additionally clamped so it can never move a stat onto its failAt bound (`min` stats ≥ 1, `max` stats ≤ 99). Flavor never changes the engine-decided status already narrated.
- **Status enum (engine only):** `IN_PROGRESS | CHAPTER_CLEAR | VICTORY | DEFEAT`.
- **Campaign length:** designed for 15–27 turns (3 × max 9), +2 transitions, +1 epilogue.

### 4.2 Reference Implementation

```kotlin
package com.pixelgenesis.core.model

enum class FailAt { MIN, MAX }
enum class Approach { BOLD, TACTICAL, CREATIVE }
enum class Risk(val dc: Int, val tenths: Int) { LOW(8, 6), MEDIUM(12, 10), HIGH(15, 15) }
enum class Phase(val harmTenths: Int) { BUILDUP(10), ESCALATION(12), CLIMAX(14) }
enum class Outcome { CRITICAL, SUCCESS, PARTIAL, FAIL }
enum class EngineStatus { IN_PROGRESS, CHAPTER_CLEAR, VICTORY, DEFEAT }
enum class DeltaReason { PRIMARY, SECONDARY, SECOND_WIND, SETBACK, SIDE_EFFECT }

data class StatState(
    val id: String,
    val name: String,
    val value: Int,
    val failAt: FailAt,
    val dangerThreshold: Int,
) {
    val atFailBound: Boolean get() = if (failAt == FailAt.MIN) value <= 0 else value >= 100
    val inDanger: Boolean get() = if (failAt == FailAt.MIN) value <= dangerThreshold else value >= dangerThreshold
}

data class PlayerAction(
    val text: String,
    val approach: Approach,
    val statId: String,
    val risk: Risk,
    val isFreeText: Boolean,
)

data class StatDelta(val id: String, val delta: Int, val reason: DeltaReason)

data class ShowdownResult(val roll: Int, val modifier: Int, val dc: Int, val outcome: Outcome)

data class EngineResult(
    val roll: Int,
    val modifier: Int,
    val dc: Int,
    val outcome: Outcome,
    val fumble: Boolean,
    val phase: Phase,
    val statDeltas: List<StatDelta>,
    val progressDelta: Int,
    val chapterProgress: Int,
    val crisis: Boolean,
    val status: EngineStatus,
    val showdown: ShowdownResult? = null,
)

data class CampaignState(
    val stats: List<StatState>,
    val perkStatId: String,
    val chapter: Int,          // 1..3
    val chapterTurn: Int,      // turns already played in this chapter (0..9)
    val chapterProgress: Int,  // 0..100
    val globalTurnIndex: Int,  // turns already played in the campaign
    val secondWindUsed: Boolean,
    val status: EngineStatus,
) {
    fun stat(id: String): StatState = stats.first { it.id == id }
}
```

```kotlin
package com.pixelgenesis.core.engine

import com.pixelgenesis.core.ai.parser.StatResolver
import com.pixelgenesis.core.model.Approach
import com.pixelgenesis.core.model.CampaignState
import com.pixelgenesis.core.model.DeltaReason
import com.pixelgenesis.core.model.EngineResult
import com.pixelgenesis.core.model.EngineStatus
import com.pixelgenesis.core.model.FailAt
import com.pixelgenesis.core.model.Outcome
import com.pixelgenesis.core.model.Phase
import com.pixelgenesis.core.model.PlayerAction
import com.pixelgenesis.core.model.Risk
import com.pixelgenesis.core.model.ShowdownResult
import com.pixelgenesis.core.model.StatDelta
import com.pixelgenesis.core.model.StatState
import kotlin.random.Random

class AdjudicationEngine(private val rngSeed: Long) {

    data class Resolution(val result: EngineResult, val state: CampaignState)

    private data class Effect(val progress: Int, val primarySafe: Int, val primaryHarm: Int, val secondaryHarm: Int)

    companion object {
        const val MAX_CHAPTER_TURNS = 9
        const val CHAPTERS = 3
        const val PERK_BONUS = 2
        const val SHOWDOWN_DC = 12
        const val SETBACK_HARM = 10
        const val MAX_FREE_TEXT = 80
        private const val GOLDEN = -0x61c8864680b583ebL // 0x9E3779B97F4A7C15

        private val EFFECTS = mapOf(
            Outcome.CRITICAL to Effect(progress = 35, primarySafe = 10, primaryHarm = 0, secondaryHarm = 0),
            Outcome.SUCCESS to Effect(progress = 25, primarySafe = 5, primaryHarm = 0, secondaryHarm = 0),
            Outcome.PARTIAL to Effect(progress = 12, primarySafe = 0, primaryHarm = 5, secondaryHarm = 5),
            Outcome.FAIL to Effect(progress = 0, primarySafe = 0, primaryHarm = 12, secondaryHarm = 6),
        )

        fun modifierOf(stat: StatState): Int = when (stat.failAt) {
            FailAt.MIN -> Math.floorDiv(stat.value - 50, 10)
            FailAt.MAX -> Math.floorDiv(50 - stat.value, 10)
        }

        fun tierOf(roll: Int, total: Int, dc: Int): Outcome = when {
            roll == 1 -> Outcome.FAIL
            roll == 20 || total >= dc + 6 -> Outcome.CRITICAL
            total >= dc -> Outcome.SUCCESS
            total >= dc - 4 -> Outcome.PARTIAL
            else -> Outcome.FAIL
        }

        fun phaseOf(chapterTurn: Int, progressBefore: Int): Phase = when {
            progressBefore >= 70 || chapterTurn >= 7 -> Phase.CLIMAX
            chapterTurn >= 4 -> Phase.ESCALATION
            else -> Phase.BUILDUP
        }

        /** Round half up of base × risk, in integer tenths. */
        fun scaleProgress(base: Int, risk: Risk): Int = (base * risk.tenths + 5) / 10

        /** Round half up of base × risk × phase, in integer hundredths. */
        fun scaleHarm(base: Int, risk: Risk, phase: Phase): Int =
            (base * risk.tenths * phase.harmTenths + 50) / 100

        fun safeDelta(stat: StatState, amount: Int): Int = if (stat.failAt == FailAt.MIN) amount else -amount
        fun harmDelta(stat: StatState, amount: Int): Int = if (stat.failAt == FailAt.MIN) -amount else amount

        /** Portable 32-bit hash for the secondary-stat pick; identical to `mix32` in scripts/validate_spec.py. */
        fun mix32(seed: Long, turnIndex: Int, salt: Int = 0): UInt {
            var x = (seed.toUInt() * 0x9E3779B1u) + (turnIndex.toUInt() * 0x85EBCA77u) + (salt.toUInt() * 0xC2B2AE3Du)
            x = x xor (x shr 16)
            x *= 0x7FEB352Du
            x = x xor (x shr 15)
            x *= 0x846CA68Bu
            x = x xor (x shr 16)
            return x
        }

        fun freeTextAction(text: String, stats: List<StatState>, perkStatId: String): PlayerAction {
            val clipped = text.trim().take(MAX_FREE_TEXT)
            val statId = StatResolver.resolveFromFreeText(clipped, stats) ?: perkStatId
            return PlayerAction(clipped, Approach.CREATIVE, statId, Risk.HIGH, isFreeText = true)
        }
    }

    fun resolve(state: CampaignState, action: PlayerAction): Resolution {
        check(state.status == EngineStatus.IN_PROGRESS) { "resolve() requires IN_PROGRESS, was ${state.status}" }
        val rng = Random(rngSeed xor (state.globalTurnIndex.toLong() * GOLDEN))

        val chapterTurn = state.chapterTurn + 1
        val phase = phaseOf(chapterTurn, state.chapterProgress)
        val stat = state.stat(action.statId)
        val modifier = modifierOf(stat) + if (stat.id == state.perkStatId) PERK_BONUS else 0
        val dc = action.risk.dc
        val roll = rng.nextInt(1, 21)
        val outcome = tierOf(roll, roll + modifier, dc)
        val effect = EFFECTS.getValue(outcome)

        val deltas = mutableListOf<StatDelta>()
        if (effect.primarySafe > 0) {
            deltas += StatDelta(stat.id, safeDelta(stat, effect.primarySafe), DeltaReason.PRIMARY)
        }
        if (effect.primaryHarm > 0) {
            deltas += StatDelta(stat.id, harmDelta(stat, scaleHarm(effect.primaryHarm, action.risk, phase)), DeltaReason.PRIMARY)
        }
        if (effect.secondaryHarm > 0) {
            val others = state.stats.filter { it.id != stat.id }
            val turnIndex = state.globalTurnIndex + 1 // 1-based, matches composite `turnIndex`
            val secondary = others[(mix32(rngSeed, turnIndex) % others.size.toUInt()).toInt()]
            deltas += StatDelta(secondary.id, harmDelta(secondary, scaleHarm(effect.secondaryHarm, action.risk, phase)), DeltaReason.SECONDARY)
        }

        var stats = applyDeltas(state.stats, deltas)
        val progressDelta = scaleProgress(effect.progress, action.risk)
        val progress = (state.chapterProgress + progressDelta).coerceAtMost(100)
        var secondWindUsed = state.secondWindUsed
        var crisis = false
        var status = EngineStatus.IN_PROGRESS

        fun boundCheck() {
            if (stats.none { it.atFailBound }) return
            if (secondWindUsed) {
                status = EngineStatus.DEFEAT
                return
            }
            stats = stats.map { s ->
                if (s.atFailBound) {
                    deltas += StatDelta(s.id, s.dangerThreshold - s.value, DeltaReason.SECOND_WIND)
                    s.copy(value = s.dangerThreshold)
                } else s
            }
            secondWindUsed = true
            crisis = true
        }

        boundCheck()

        var showdown: ShowdownResult? = null
        if (status == EngineStatus.IN_PROGRESS) {
            when {
                progress >= 100 ->
                    status = if (state.chapter == CHAPTERS) EngineStatus.VICTORY else EngineStatus.CHAPTER_CLEAR
                chapterTurn >= MAX_CHAPTER_TURNS && state.chapter < CHAPTERS -> {
                    val setback = stats.map { StatDelta(it.id, harmDelta(it, SETBACK_HARM), DeltaReason.SETBACK) }
                    deltas += setback
                    stats = applyDeltas(stats, setback)
                    boundCheck()
                    if (status != EngineStatus.DEFEAT) status = EngineStatus.CHAPTER_CLEAR
                }
                chapterTurn >= MAX_CHAPTER_TURNS -> {
                    val perkStat = stats.first { it.id == state.perkStatId }
                    val sdModifier = modifierOf(perkStat) + PERK_BONUS
                    val sdRoll = rng.nextInt(1, 21)
                    val sdOutcome = tierOf(sdRoll, sdRoll + sdModifier, SHOWDOWN_DC)
                    showdown = ShowdownResult(sdRoll, sdModifier, SHOWDOWN_DC, sdOutcome)
                    status = if (sdOutcome == Outcome.CRITICAL || sdOutcome == Outcome.SUCCESS) {
                        EngineStatus.VICTORY
                    } else {
                        EngineStatus.DEFEAT
                    }
                }
            }
        }

        val result = EngineResult(
            roll = roll,
            modifier = modifier,
            dc = dc,
            outcome = outcome,
            fumble = roll == 1,
            phase = phase,
            statDeltas = deltas.toList(),
            progressDelta = progressDelta,
            chapterProgress = progress,
            crisis = crisis,
            status = status,
            showdown = showdown,
        )
        val next = state.copy(
            stats = stats,
            chapterTurn = chapterTurn,
            chapterProgress = progress,
            globalTurnIndex = state.globalTurnIndex + 1,
            secondWindUsed = secondWindUsed,
            status = status,
        )
        return Resolution(result, next)
    }

    /** Applied after the model call. Returns the updated state and the applied delta (null if dropped). */
    fun applySideEffect(state: CampaignState, rawId: String?, rawDelta: Int?): Pair<CampaignState, StatDelta?> {
        if (rawId == null || rawDelta == null) return state to null
        if (state.status == EngineStatus.VICTORY || state.status == EngineStatus.DEFEAT) return state to null
        val id = StatResolver.resolveStatId(rawId, state.stats) ?: return state to null
        val stat = state.stat(id)
        val bounded = rawDelta.coerceIn(-5, 5)
        val newValue = when (stat.failAt) {
            FailAt.MIN -> (stat.value + bounded).coerceIn(1, 100)
            FailAt.MAX -> (stat.value + bounded).coerceIn(0, 99)
        }
        val applied = newValue - stat.value
        if (applied == 0) return state to null
        val stats = state.stats.map { if (it.id == id) it.copy(value = newValue) else it }
        return state.copy(stats = stats) to StatDelta(id, applied, DeltaReason.SIDE_EFFECT)
    }

    /** Called after the ChapterTransition call has been shown. */
    fun startNextChapter(state: CampaignState): CampaignState {
        check(state.status == EngineStatus.CHAPTER_CLEAR && state.chapter < CHAPTERS)
        return state.copy(chapter = state.chapter + 1, chapterTurn = 0, chapterProgress = 0, status = EngineStatus.IN_PROGRESS)
    }

    private fun applyDeltas(stats: List<StatState>, deltas: List<StatDelta>): List<StatState> =
        stats.map { s ->
            val sum = deltas.filter { it.id == s.id }.sumOf { it.delta }
            if (sum == 0) s else s.copy(value = (s.value + sum).coerceIn(0, 100))
        }
}
```

> [!NOTE]
> `applyDeltas` is called with only the newly added deltas each time (primary/secondary first, then setback), so earlier deltas are never applied twice. The `deltas` list is the audit log sent to the prompt and persisted in `engineJson`.

### 4.3 Worked Examples (match [GDD.md](./GDD.md) §9)

| Case | Stat (value, failAt) | Risk / Phase | d20 + mod vs DC | Tier | Progress | Deltas |
|---|---|---|---|---|---|---|
| Red Devils T1 | shout_gauge 60, min | MEDIUM / BUILDUP | 14 + 1 = 15 vs 12 | SUCCESS | +25 | shout_gauge +5 |
| Joseon T1 | vitality 70, min | LOW / BUILDUP | 3 + 2 = 5 vs 8 | PARTIAL | +7 | vitality −3, suspicion +3 |
| Wyvern T1 | sharpness 70, min | HIGH / BUILDUP | 7 + 2 = 9 vs 15 | FAIL | +0 | sharpness −18, wyvern_rage +9 |
| Rounding | any | HIGH / CLIMAX, PARTIAL | – | PARTIAL | +18 | harm `5 × 1.5 × 1.4 = 10.5 → 11` |

### 4.4 Engine Unit Test Matrix (Phase 1)
- `modifierOf`: values 0, 9, 10, 49, 50, 59, 100 for both directions (floor semantics on negatives).
- `tierOf`: nat 1 with high modifier → FAIL; nat 20 with low total → CRITICAL; boundaries DC−5, DC−4, DC−1, DC, DC+5, DC+6.
- `scaleProgress` / `scaleHarm`: every base × risk × phase combination against a precomputed table (no float drift).
- Second Wind: single stat, two stats in the same turn, second hit → DEFEAT; setback-triggered Second Wind.
- Turn 9: chapters 1–2 setback → CHAPTER_CLEAR; chapter 3 showdown both outcomes; progress ≥ 100 on turn 9 → clear, no setback.
- Replay determinism: same seed + same actions → identical `EngineResult` sequence.

---

## 5. Sprite Pipeline (`:core:renderer`)

```mermaid
flowchart LR
    A["Model sprite: name, archetype, palette, half 16x8"] --> B["Normalize rows & palette"]
    B --> C["Mirror → 16x16"]
    C --> D{"Quality score"}
    D -- PASS --> E["Sprite16 (MODEL)"]
    D -- FAIL --> F["SilhouetteLibrary[archetype] recolored"]
    F --> G["Sprite16 (FALLBACK)"]
```

```kotlin
package com.pixelgenesis.core.renderer.sprite

import android.graphics.Color

enum class Archetype {
    HERO, WARRIOR, MAGE, ROGUE, BEAST, DRAGON, SLIME, UNDEAD, ROBOT, SPIRIT, MONSTER, CROWD,
    BUILDING, CASTLE, TOWER, NATURE, WEAPON, POTION, TREASURE, BALL, EMBLEM, VEHICLE, EFFECT_FIRE, EFFECT_MAGIC;

    companion object {
        fun parse(raw: String?): Archetype =
            entries.firstOrNull { it.name.equals(raw?.trim(), ignoreCase = true) } ?: EMBLEM
    }
}

enum class SpriteSource { MODEL, FALLBACK }

/** Raw model output (after JSON decode). */
data class SpriteSpec(
    val name: String,
    val archetype: String?,
    val palette: Map<String, String>,
    val half: List<String>,
)

/** Render-ready sprite: 16 rows x 16 cols, colors pre-parsed once (never parsed in draw). */
data class Sprite16(
    val name: String,
    val archetype: Archetype,
    val rows: List<String>,
    val colors: Map<Char, Int>,
    val source: SpriteSource,
)

object SpritePipeline {
    private const val ROWS = 16
    private const val HALF = 8
    private val PALETTE_KEYS = setOf('A', 'B', 'C', 'D', 'E', 'F')
    private val HEX = Regex("^#[0-9a-fA-F]{6}$")

    fun sanitizePalette(raw: Map<String, String>): Map<Char, Int>? {
        val valid = raw.entries
            .filter { (k, v) -> k.length == 1 && k[0] in PALETTE_KEYS && HEX.matches(v) }
            .associate { (k, v) -> k[0] to Color.parseColor(v) }
        return if (valid.size >= 2) valid else null
    }

    fun normalizeHalf(half: List<String>, keys: Set<Char>): List<String> =
        (0 until ROWS).map { r ->
            val row = half.getOrNull(r).orEmpty().take(HALF).padEnd(HALF, '.')
            row.map { c -> if (c in keys) c else '.' }.joinToString("")
        }

    fun mirror(half: List<String>): List<String> = half.map { it + it.reversed() }

    fun passesQuality(full: List<String>, previous: List<String>?, examples: List<List<String>>): Boolean {
        val filled = full.sumOf { row -> row.count { it != '.' } }
        val fillRatio = filled / 256.0
        if (fillRatio < 0.12 || fillRatio > 0.65) return false
        if (largestComponent(full) < 0.70 * filled) return false
        if (full.flatMap { row -> row.filter { it != '.' }.toList() }.toSet().size < 2) return false
        if (full == previous) return false
        if (examples.any { it == full }) return false
        return true
    }

    /** Largest 4-connected component of non-transparent pixels. */
    fun largestComponent(full: List<String>): Int {
        val seen = Array(ROWS) { BooleanArray(ROWS) }
        var best = 0
        val queue = ArrayDeque<Int>()
        for (r in 0 until ROWS) for (c in 0 until ROWS) {
            if (seen[r][c] || full[r][c] == '.') continue
            var size = 0
            seen[r][c] = true
            queue.addLast(r * ROWS + c)
            while (queue.isNotEmpty()) {
                val p = queue.removeFirst()
                val pr = p / ROWS
                val pc = p % ROWS
                size++
                for ((dr, dc) in listOf(1 to 0, -1 to 0, 0 to 1, 0 to -1)) {
                    val nr = pr + dr
                    val nc = pc + dc
                    if (nr in 0 until ROWS && nc in 0 until ROWS && !seen[nr][nc] && full[nr][nc] != '.') {
                        seen[nr][nc] = true
                        queue.addLast(nr * ROWS + nc)
                    }
                }
            }
            if (size > best) best = size
        }
        return best
    }

    fun build(
        spec: SpriteSpec,
        previous: Sprite16?,
        promptExamples: List<List<String>>,
        library: SilhouetteLibrary,
    ): Sprite16 {
        val archetype = Archetype.parse(spec.archetype)
        val palette = sanitizePalette(spec.palette)
        if (palette != null) {
            val full = mirror(normalizeHalf(spec.half, palette.keys))
            if (passesQuality(full, previous?.rows, promptExamples)) {
                return Sprite16(spec.name, archetype, full, palette, SpriteSource.MODEL)
            }
        }
        return library.fallback(spec.name, archetype, palette)
    }
}
```

**`SilhouetteLibrary`** — bundled asset `silhouettes.json` (~10 KB): 24 archetypes × 3 variants, each a 16-row × 8-col half using keys `A`..`D` (`A` = outline/darkest … `D` = highlight), plus one default palette per archetype.

```kotlin
package com.pixelgenesis.core.renderer.sprite

class SilhouetteLibrary(
    private val variants: Map<Archetype, List<List<String>>>, // 3 halves per archetype
    private val defaultPalettes: Map<Archetype, Map<Char, Int>>,
) {
    /** Deterministic variant by sprite name; library keys are remapped onto the model palette by rank. */
    fun fallback(name: String, archetype: Archetype, modelPalette: Map<Char, Int>?): Sprite16 {
        val options = variants.getValue(archetype)
        val half = options[Math.floorMod(name.hashCode(), options.size)]
        val palette = modelPalette ?: defaultPalettes.getValue(archetype)
        val modelColors = palette.toSortedMap().values.toList()
        val colors = ('A'..'D').mapIndexed { i, key -> key to modelColors[minOf(i, modelColors.lastIndex)] }.toMap()
        return Sprite16(name, archetype, SpritePipeline.mirror(half), colors, SpriteSource.FALLBACK)
    }
}
```

Example library entry (`slime`, variant 0):

```json
["........", "........", "........", "........", "........", "......AA", "....AABB", "...ABBBB",
 "..ABBCBB", "..ABBCBB", ".ABBBBBB", ".ABBDBBB", ".ABBBBBB", "..AAAAAA", "........", "........"]
```

- `promptExamples` = halves shown in the genesis prompt (mirrored) — used for the example-copy check.
- The eval harness logs PASS rate, fallback rate per archetype, and example-copy rate (§11 gates).

---

## 6. Renderer: Canvas & CRT Shader (`:core:renderer`)

### 6.1 Sprite View with Row Reveal, Jitter Policy, and API 31–32 Fallback

```kotlin
package com.pixelgenesis.core.renderer

import android.graphics.RenderEffect
import android.graphics.RuntimeShader
import android.os.Build
import androidx.annotation.RequiresApi
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.State
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asComposeRenderEffect
import androidx.compose.ui.graphics.graphicsLayer
import com.pixelgenesis.core.renderer.sprite.Sprite16

private const val CRT_SHADER_SRC = """
    uniform shader composableImage;
    uniform float2 resolution;
    uniform float time;
    uniform float jitterAmount;
    uniform float scanlineIntensity;
    uniform float curvature;

    float2 curveCoordinates(float2 uv) {
        uv = (uv - 0.5) * 2.0;
        float2 offset = abs(uv.yx) / float2(6.0, 4.0);
        uv = uv + uv * offset * offset * (curvature * 10.0);
        return (uv / 2.0) + 0.5;
    }

    half4 main(float2 fragCoord) {
        float2 uv = fragCoord / resolution;
        uv.x += sin(time * 40.0 + fragCoord.y * 0.05) * jitterAmount / resolution.x;
        float2 curvedUv = curveCoordinates(uv);
        if (curvedUv.x < 0.0 || curvedUv.x > 1.0 || curvedUv.y < 0.0 || curvedUv.y > 1.0) {
            return half4(0.0, 0.0, 0.0, 1.0);
        }
        half4 color = composableImage.eval(curvedUv * resolution);

        float scanline = (sin(curvedUv.y * resolution.y * 3.14159265) + 1.0) * 0.5;
        color.rgb *= mix(1.0, scanline, scanlineIntensity);

        // RGB phosphor triad (AGSL has no '%': use mod())
        float subpixel = mod(fragCoord.x, 3.0);
        if (subpixel < 1.0) {
            color.rgb *= half3(1.05, 0.95, 0.95);
        } else if (subpixel < 2.0) {
            color.rgb *= half3(0.95, 1.05, 0.95);
        } else {
            color.rgb *= half3(0.95, 0.95, 1.05);
        }

        float vignette = curvedUv.x * curvedUv.y * (1.0 - curvedUv.x) * (1.0 - curvedUv.y);
        vignette = clamp(pow(16.0 * vignette, 0.25), 0.0, 1.0);
        color.rgb *= vignette;
        return color;
    }
"""

/** Shader time advances at 30 fps only while [active] (HIGH_TENSION); otherwise it stays static. */
@Composable
fun rememberJitterTime(active: Boolean): State<Float> = produceState(0f, active) {
    if (!active) {
        value = 0f
        return@produceState
    }
    var last = 0L
    while (true) {
        withFrameNanos { now ->
            if (now - last >= 33_333_333L) {
                value = now / 1_000_000_000f
                last = now
            }
        }
    }
}

@Composable
fun PixelSpriteView(
    sprite: Sprite16,
    revealedRows: Int,          // 0..16, driven by the "pixel draw" animation (~40 ms per row)
    highTension: Boolean,
    modifier: Modifier = Modifier,
    crtEnabled: Boolean = true,
) {
    val colors = remember(sprite) { sprite.colors.mapValues { Color(it.value) } }
    val time = rememberJitterTime(active = highTension && crtEnabled)
    val useAgsl = crtEnabled && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU
    val shaderModifier = if (useAgsl) crtModifier(time, highTension) else Modifier

    Canvas(modifier.fillMaxWidth().aspectRatio(1f).then(shaderModifier)) {
        val px = size.minDimension / 16f
        val x0 = (size.width - px * 16) / 2f
        val y0 = (size.height - px * 16) / 2f
        for (row in 0 until revealedRows.coerceIn(0, 16)) {
            val line = sprite.rows[row]
            for (col in 0 until 16) {
                val color = colors[line[col]] ?: continue // '.' has no color → transparent
                drawRect(color, Offset(x0 + col * px, y0 + row * px), Size(px, px))
            }
        }
        if (crtEnabled && !useAgsl) {
            // API 31–32 fallback: semi-transparent horizontal scanlines, no curvature.
            var y = 0f
            while (y < size.height) {
                drawLine(Color.Black.copy(alpha = 0.25f), Offset(0f, y), Offset(size.width, y), strokeWidth = 1f)
                y += 3f
            }
        }
    }
}

@RequiresApi(Build.VERSION_CODES.TIRAMISU)
@Composable
private fun crtModifier(time: State<Float>, highTension: Boolean): Modifier {
    val shader = remember { RuntimeShader(CRT_SHADER_SRC) }
    return Modifier.graphicsLayer {
        shader.setFloatUniform("resolution", size.width, size.height)
        shader.setFloatUniform("time", time.value) // state read inside the layer block: redraws only the layer
        shader.setFloatUniform("jitterAmount", if (highTension) 1.5f else 0f)
        shader.setFloatUniform("scanlineIntensity", 0.25f)
        shader.setFloatUniform("curvature", 0.06f)
        renderEffect = RenderEffect.createRuntimeShaderEffect(shader, "composableImage").asComposeRenderEffect()
    }
}
```

### 6.2 Shader Features
- **Curvature:** UV warp toward the edges (pincushion), outside area blacked out.
- **Scanlines:** sine modulation at render resolution.
- **RGB triad mask:** `mod(fragCoord.x, 3.0)` subpixel tint.
- **Vignette:** polynomial falloff.
- **Micro-jitter:** horizontal sine offset driven by `time`, active only in HIGH_TENSION at 30 fps.
- **Not implemented:** phosphor bloom/glow (removed from all claims).
- Palette colors are parsed once in `SpritePipeline.sanitizePalette`; invalid colors never reach the renderer.

---

## 7. Procedural Audio Engine (`:core:audio`)

### 7.1 Pipeline

```
 AudioDirector (state machine, BPM, cues)
      │                      │
      ▼                      ▼
 ChiptuneComposer ──► ChiptuneSynthesizer      SfxrGenerator (+ blips)
 (chords, melody,     Ch1 pulse lead               │
  rhythm, seeded)     Ch2 pulse arpeggio           │
                      Ch3 triangle bass            │
                      Ch4 LFSR noise               │
                             └──────────┬──────────┘
                                        ▼
                     Mixer: channel gains, BGM duck −6 dB during SFX, soft clip
                                        ▼
                     AudioTrack (MODE_STREAM, PERFORMANCE_MODE_LOW_LATENCY, 44.1 kHz mono 16-bit)
```

### 7.2 AudioTrack, Low-Latency Mode & Audio Focus

```kotlin
package com.pixelgenesis.core.audio

import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioFormat
import android.media.AudioManager
import android.media.AudioTrack

class PcmOutput(context: Context, private val onFocus: (FocusAction) -> Unit) {
    enum class FocusAction { RESUME, PAUSE, DUCK }

    private val attributes = AudioAttributes.Builder()
        .setUsage(AudioAttributes.USAGE_GAME)
        .setContentType(AudioAttributes.CONTENT_TYPE_MUSIC)
        .build()

    private val minBuffer = AudioTrack.getMinBufferSize(
        SAMPLE_RATE, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT,
    )

    val track: AudioTrack = AudioTrack.Builder()
        .setAudioAttributes(attributes)
        .setAudioFormat(
            AudioFormat.Builder()
                .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                .setSampleRate(SAMPLE_RATE)
                .setChannelMask(AudioFormat.CHANNEL_OUT_MONO)
                .build(),
        )
        .setTransferMode(AudioTrack.MODE_STREAM)
        .setPerformanceMode(AudioTrack.PERFORMANCE_MODE_LOW_LATENCY)
        .setBufferSizeInBytes(maxOf(minBuffer, FRAMES_PER_BUFFER * 2))
        .build()

    private val audioManager = context.getSystemService(AudioManager::class.java)

    private val focusRequest = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
        .setAudioAttributes(attributes)
        .setOnAudioFocusChangeListener { change ->
            when (change) {
                AudioManager.AUDIOFOCUS_GAIN -> onFocus(FocusAction.RESUME)
                AudioManager.AUDIOFOCUS_LOSS_TRANSIENT_CAN_DUCK -> onFocus(FocusAction.DUCK)
                AudioManager.AUDIOFOCUS_LOSS, AudioManager.AUDIOFOCUS_LOSS_TRANSIENT -> onFocus(FocusAction.PAUSE)
            }
        }
        .build()

    fun start(): Boolean {
        val granted = audioManager.requestAudioFocus(focusRequest) == AudioManager.AUDIOFOCUS_REQUEST_GRANTED
        if (granted) track.play()
        return granted
    }

    fun stop() {
        track.pause()
        track.flush()
        audioManager.abandonAudioFocusRequest(focusRequest)
    }

    companion object {
        const val SAMPLE_RATE = 44_100
        const val FRAMES_PER_BUFFER = 2_048 // ~46 ms
    }
}
```

- `ACTION_AUDIO_BECOMING_NOISY` (headphones unplugged) → pause.
- App background / screen off → `AudioTrack.pause()`, synthesis coroutine suspends (0% CPU).

### 7.3 4-Channel Synthesizer
1. **Pulse 1 (lead):** square/pulse with duty 12.5 / 25 / 50%, vibrato, portamento, timbre from `leadInstrument`.  
   $$S_{\text{pulse}}(t) = \begin{cases} +1 & \text{if } (t f \bmod 1) < D \\ -1 & \text{otherwise} \end{cases},\quad D \in \{0.125, 0.25, 0.5\}$$
2. **Pulse 2 (harmony):** 12.5% pulse, chord arpeggios (16ths; 32nds in HIGH_TENSION).
3. **Triangle (bass):** $S_{\text{tri}}(t) = 2\,|2 (t f \bmod 1) - 1| - 1$; root/fifth patterns.
4. **Noise (drums):** 15-bit LFSR; hi-hat/snare bursts (30–80 ms decay), kick = pitch-swept triangle + noise click.

Frequencies: $f = 440 \cdot 2^{(n-69)/12}$. Scales (semitones from tonic): major_pentatonic 0 2 4 7 9 · minor_pentatonic 0 3 5 7 10 · natural_minor 0 2 3 5 7 8 10 · phrygian 0 1 3 5 7 8 10 · dorian 0 2 3 5 7 9 10 · blues 0 3 5 6 7 10 · heroic_major 0 2 4 5 7 9 11.

### 7.4 Composition Algorithm (seeded by `rngSeed`)

| Scale | Progression (one chord per bar) |
|---|---|
| heroic_major | I – V – vi – IV |
| major_pentatonic | I – IV – I – V |
| natural_minor | i – VI – III – VII |
| minor_pentatonic | i – iv – i – v |
| phrygian | i – II – i – vii |
| dorian | i – IV – i – IV |
| blues | 12-bar dominant: I7 ×4 – IV7 ×2 – I7 ×2 – V7 – IV7 – I7 – V7 |

- **Form:** 8-bar phrases (4-chord progressions play twice); blues uses its 12-bar form as the phrase.
- **Melody:** weighted random walk over scale degrees — steps (±1 degree) 70%, leaps (±2..4) 30%; strong beats (1 and 3) snap to the nearest chord tone; the last note of each phrase is the root.
- **Rhythm:** per-state pattern tables (16 steps per bar) for lead, arpeggio, bass, drums.

```kotlin
package com.pixelgenesis.core.audio.compose

import kotlin.random.Random

enum class Quality(val intervals: IntArray) {
    MAJOR(intArrayOf(0, 4, 7)), MINOR(intArrayOf(0, 3, 7)), DOM7(intArrayOf(0, 4, 7, 10))
}

data class Chord(val rootSemitone: Int, val quality: Quality) {
    val tones: Set<Int> get() = quality.intervals.map { (rootSemitone + it) % 12 }.toSet()
}

object Progressions {
    private fun maj(r: Int) = Chord(r, Quality.MAJOR)
    private fun min(r: Int) = Chord(r, Quality.MINOR)
    private fun dom(r: Int) = Chord(r, Quality.DOM7)

    val table: Map<String, List<Chord>> = mapOf(
        "heroic_major" to listOf(maj(0), maj(7), min(9), maj(5)),
        "major_pentatonic" to listOf(maj(0), maj(5), maj(0), maj(7)),
        "natural_minor" to listOf(min(0), maj(8), maj(3), maj(10)),
        "minor_pentatonic" to listOf(min(0), min(5), min(0), min(7)),
        "phrygian" to listOf(min(0), maj(1), min(0), min(10)),
        "dorian" to listOf(min(0), maj(5), min(0), maj(5)),
        "blues" to listOf(dom(0), dom(0), dom(0), dom(0), dom(5), dom(5), dom(0), dom(0), dom(7), dom(5), dom(0), dom(7)),
    )

    fun phrase(scale: String): List<Chord> {
        val base = table.getValue(scale)
        return if (base.size == 4) base + base else base // 8 bars, or the 12-bar blues form
    }
}

class MelodyGenerator(seed: Long, private val scale: IntArray) {
    private val rng = Random(seed)

    /** Returns semitone offsets from the tonic, [notesPerBar] per bar. */
    fun generate(chords: List<Chord>, notesPerBar: Int = 4): List<Int> {
        var degree = 0
        val notes = ArrayList<Int>(chords.size * notesPerBar)
        chords.forEachIndexed { bar, chord ->
            for (beat in 0 until notesPerBar) {
                val step = if (rng.nextDouble() < 0.7) rng.nextInt(-1, 2) else (rng.nextInt(2, 5) * if (rng.nextBoolean()) 1 else -1)
                degree = (degree + step).coerceIn(-scale.size, scale.size * 2)
                if (beat % 2 == 0) degree = nearestChordDegree(degree, chord)
                if (bar == chords.lastIndex && beat == notesPerBar - 1) degree = 0
                notes += semitoneOf(degree)
            }
        }
        return notes
    }

    private fun semitoneOf(degree: Int): Int {
        val octave = Math.floorDiv(degree, scale.size)
        return scale[Math.floorMod(degree, scale.size)] + 12 * octave
    }

    private fun nearestChordDegree(degree: Int, chord: Chord): Int =
        (0..scale.size).flatMap { d -> listOf(degree + d, degree - d) }
            .firstOrNull { Math.floorMod(semitoneOf(it), 12) in chord.tones } ?: degree
}
```

### 7.5 SFX Generator (sfxr-style)

```kotlin
package com.pixelgenesis.core.audio

enum class WaveType { SQUARE, TRIANGLE, NOISE }

/** HIT..COIN are model-selectable; VICTORY/DEFEAT are engine-only; BLIP is the typewriter voice. */
enum class SfxType { HIT, POWERUP, DANGER, MAGIC, COIN, VICTORY, DEFEAT, BLIP, NONE }

data class SfxParams(
    val waveType: WaveType = WaveType.SQUARE,
    val baseFreq: Float = 0.3f,
    val freqLimit: Float = 0.0f,
    val freqRamp: Float = 0.0f,
    val freqDramp: Float = 0.0f,
    val dutyCycle: Float = 0.5f,
    val dutyRamp: Float = 0.0f,
    val vibDepth: Float = 0.0f,
    val vibSpeed: Float = 0.0f,
    val attackTime: Float = 0.0f,
    val sustainTime: Float = 0.3f,
    val sustainPunch: Float = 0.0f,
    val decayTime: Float = 0.4f,
    val arpMod: Float = 0.0f,
    val arpSpeed: Float = 0.0f,
)

interface SfxrGenerator {
    fun playSfx(sfx: SfxType)
    fun playCustom(params: SfxParams)
}

interface ChiptuneSynthesizer {
    fun configure(scale: String, leadInstrument: String, bpm: Int, seed: Long)
    fun start()
    fun transitionState(state: AudioState, targetBpm: Int) // applied at the next bar boundary
    fun setDuck(active: Boolean)                           // −6 dB on the BGM bus
    fun stop()
}
```

Presets:
- `HIT`: `SfxParams(waveType = NOISE, baseFreq = 0.4f, freqRamp = -0.4f, sustainTime = 0.1f, decayTime = 0.2f, sustainPunch = 0.4f)`
- `POWERUP`: `SfxParams(waveType = SQUARE, baseFreq = 0.2f, freqRamp = 0.5f, arpMod = 0.4f, arpSpeed = 0.1f, sustainTime = 0.3f, decayTime = 0.3f)`
- `DANGER`: `SfxParams(waveType = SQUARE, baseFreq = 0.15f, vibDepth = 0.5f, vibSpeed = 0.4f, attackTime = 0.05f, sustainTime = 0.4f, decayTime = 0.3f)`
- `MAGIC`: `SfxParams(waveType = SQUARE, baseFreq = 0.5f, freqRamp = 0.2f, dutyCycle = 0.25f, dutyRamp = -0.3f, vibDepth = 0.4f, vibSpeed = 0.6f, decayTime = 0.5f)`
- `COIN`: `SfxParams(waveType = SQUARE, baseFreq = 0.6f, sustainTime = 0.15f, decayTime = 0.25f, arpMod = 0.5f, arpSpeed = 0.06f)`
- `VICTORY`: `SfxParams(waveType = SQUARE, baseFreq = 0.35f, freqRamp = 0.3f, arpMod = 0.6f, arpSpeed = 0.12f, sustainTime = 0.5f, decayTime = 0.5f)`
- `DEFEAT`: `SfxParams(waveType = TRIANGLE, baseFreq = 0.4f, freqRamp = -0.5f, vibDepth = 0.3f, sustainTime = 0.3f, decayTime = 0.6f)`
- `BLIP`: `SfxParams(waveType = SQUARE, baseFreq = 0.7f + jitter(0..0.1), sustainTime = 0.015f, decayTime = 0.02f)` — jitter drawn from the session RNG, not `Math.random()`.

### 7.6 Mixer
- Channel gains: lead 0.30, harmony 0.18, bass 0.28, drums 0.20, SFX 0.45, blip 0.15.
- **Ducking:** while any SFX voice is active, the BGM bus is attenuated by −6 dB (×0.5) with 20 ms attack / 150 ms release.
- **Soft clip:** `y = tanh(1.2 x)` on the master bus before 16-bit conversion.

### 7.7 AudioDirector

```kotlin
package com.pixelgenesis.core.audio

import com.pixelgenesis.core.model.AudioTheme
import com.pixelgenesis.core.model.EngineStatus
import com.pixelgenesis.core.model.StatState

enum class AudioState { EXPLORATION, HIGH_TENSION, TRIUMPH, DEFEAT }

class AudioDirector(
    private val synthesizer: ChiptuneSynthesizer,
    private val sfxr: SfxrGenerator,
) {
    private var baseBpm = 120
    var currentState: AudioState = AudioState.EXPLORATION
        private set

    fun initializeWorld(theme: AudioTheme, rngSeed: Long) {
        baseBpm = theme.bpm
        currentState = AudioState.EXPLORATION
        synthesizer.configure(theme.scale, theme.leadInstrument, theme.bpm, rngSeed)
        synthesizer.start()
    }

    fun onTurnResolved(
        stats: List<StatState>,
        status: EngineStatus,
        crisis: Boolean,
        modelSfx: SfxType,
        tension: Float?,
        tempoDelta: Int?,
    ) {
        // Engine overrides sfx on terminal states; the model can never trigger victory/defeat sounds.
        val sfx = when (status) {
            EngineStatus.VICTORY -> SfxType.VICTORY
            EngineStatus.DEFEAT -> SfxType.DEFEAT
            else -> if (modelSfx == SfxType.VICTORY || modelSfx == SfxType.DEFEAT) SfxType.NONE else modelSfx
        }
        if (sfx != SfxType.NONE) sfxr.playSfx(sfx)

        currentState = when {
            status == EngineStatus.VICTORY -> AudioState.TRIUMPH
            status == EngineStatus.DEFEAT -> AudioState.DEFEAT
            crisis || stats.any { it.inDanger } || (tension ?: 0f) >= 0.7f -> AudioState.HIGH_TENSION
            else -> AudioState.EXPLORATION
        }
        val delta = tempoDelta ?: when (currentState) {
            AudioState.HIGH_TENSION -> 18
            AudioState.TRIUMPH -> 8
            AudioState.DEFEAT -> -24
            AudioState.EXPLORATION -> 0
        }
        synthesizer.transitionState(currentState, (baseBpm + delta).coerceIn(60, 160))
    }

    fun playDialogueBlip() = sfxr.playSfx(SfxType.BLIP)

    fun stop() = synthesizer.stop()
}
```

Danger detection now uses `failAt` (`StatState.inDanger`), replacing the v1 `dangerThreshold > 50` heuristic.

---

## 8. Data Models & Room Persistence (`:core:model`, `:core:database`)

### 8.1 Serialized Model Types

```kotlin
package com.pixelgenesis.core.model

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

@Serializable
data class ActionChip(
    val text: String,
    val approach: Approach = Approach.CREATIVE,
    val statId: String,
    val risk: Risk = Risk.MEDIUM,
)

@Serializable
data class SpriteJson(
    val name: String,
    val archetype: String? = null,
    val palette: Map<String, String> = emptyMap(),
    val half: List<String> = emptyList(),
)

@Serializable
data class AudioTheme(val mood: String, val bpm: Int, val scale: String, val leadInstrument: String)

@Serializable
data class AudioModulation(val tension: Float? = null, val tempoDelta: Int? = null)

@Serializable
data class GenesisStat(
    val id: String,
    val name: String,
    val value: Int,
    val failAt: FailAt,
    val dangerThreshold: Int,
)

@Serializable
data class Hero(val name: String, val title: String, val perk: String, val perkStatId: String)

@Serializable
data class ChapterDef(val title: String, val goal: String)

@Serializable
data class GenesisResponse(
    val worldTitle: String,
    val theme: String,
    val objective: String,
    val failCondition: String,
    val stats: List<GenesisStat>,
    val hero: Hero,
    val chapters: List<ChapterDef>,
    val prologue: String,
    val openingActions: List<ActionChip>,
    val audioTheme: AudioTheme,
    val initialSprite: SpriteJson,
)

@Serializable
data class SideEffect(val id: String, val delta: Int, val reason: String)

@Serializable
data class TurnResponse(
    val narration: String,
    val milestone: String = "",
    val sideEffect: SideEffect? = null,
    val nextActions: List<ActionChip> = emptyList(),
    val sfx: String = "none",
    val audioModulation: AudioModulation? = null,
    val sprite: SpriteJson? = null,
)

@Serializable
data class ChapterTransitionResponse(
    val chapterSummary: String,
    val nextChapterIntro: String,
    val nextActions: List<ActionChip> = emptyList(),
    val sfx: String = "none",
    val sprite: SpriteJson? = null,
)

@Serializable
data class EpilogueResponse(val epilogue: String, val epithet: String)
```

`FailAt` serializes as `"min"`/`"max"` (`@SerialName("min") MIN`, `@SerialName("max") MAX`); `DeltaReason` serializes as lowerCamel codes (`primary`, `secondary`, `secondWind`, `setback`, `sideEffect`) to match the composite archive; the other enums serialize by name. Lenient decoding (`coerceInputValues`) maps unknown enum strings to the declared defaults.

### 8.2 Room Entities

```kotlin
package com.pixelgenesis.core.database.entity

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey

enum class SessionStatus { IN_PROGRESS, VICTORY, DEFEAT }

@Entity(tableName = "world_sessions")
data class WorldSessionEntity(
    @PrimaryKey val id: String,
    val conceptPrompt: String,
    val language: String,            // "ko" | "en", fixed at genesis
    val genesisJson: String,         // full normalized GenesisResponse
    val worldTitle: String,
    val currentChapter: Int,         // 1..3
    val chapterTurn: Int,            // 0..9
    val chapterProgress: Int,        // 0..100
    val globalTurnIndex: Int,
    val secondWindUsed: Boolean,
    val rngSeed: Long,               // random per session; also used by the audio composer
    val statsJson: String,           // current stats cache (recomputable by replaying turn_logs)
    val status: SessionStatus,
    val epilogueJson: String?,       // EpilogueResponse once finished
    val createdAtEpochMs: Long,
    val updatedAtEpochMs: Long,
)

@Entity(
    tableName = "chapter_summaries",
    primaryKeys = ["sessionId", "chapterIndex"],
    foreignKeys = [ForeignKey(WorldSessionEntity::class, ["id"], ["sessionId"], onDelete = ForeignKey.CASCADE)],
)
data class ChapterSummaryEntity(
    val sessionId: String,
    val chapterIndex: Int,
    val summary: String,
)

@Entity(
    tableName = "turn_logs",
    foreignKeys = [ForeignKey(WorldSessionEntity::class, ["id"], ["sessionId"], onDelete = ForeignKey.CASCADE)],
    indices = [Index(value = ["sessionId", "turnIndex"], unique = true)],
)
data class TurnLogEntity(
    @PrimaryKey(autoGenerate = true) val turnId: Long = 0,
    val sessionId: String,
    val turnIndex: Int,              // global, 1-based
    val chapterIndex: Int,
    val actionJson: String,          // ActionChip + isFreeText
    val engineJson: String,          // roll, modifier, dc, outcome, fumble, statDeltas, progressDelta, chapterProgress, crisis, status, showdown?
    val responseJson: String,        // repaired TurnResponse (+ sprite source MODEL/FALLBACK)
    val timestampEpochMs: Long,
)

@Entity(
    tableName = "reports",
    foreignKeys = [ForeignKey(WorldSessionEntity::class, ["id"], ["sessionId"], onDelete = ForeignKey.CASCADE)],
    indices = [Index("sessionId")],
)
data class ReportEntity(
    @PrimaryKey(autoGenerate = true) val reportId: Long = 0,
    val sessionId: String,
    val turnIndex: Int,
    val category: String,            // "offensive" | "sexual" | "violent" | "other"
    val note: String,
    val createdAtEpochMs: Long,
)
```

- **Atomic turn commit:** a `@Transaction` DAO method inserts the `TurnLogEntity` and updates `WorldSessionEntity` (chapter fields, stats, secondWindUsed, status) together, after the response is repaired and the side effect applied.
- **Resume:** load the session + latest turn log → rebuild `CampaignState`, last narration, chips, sprite. A turn in flight at process death is **discarded** (nothing was committed); the player re-chooses.
- **Composite export** (fixtures, World Card metadata): see [PROMPTS_AND_SCHEMAS.md](./PROMPTS_AND_SCHEMAS.md) §7.

---

## 9. MVI State Machine

### 9.1 State Flow

```mermaid
stateDiagram-v2
    [*] --> Onboarding: first run
    Onboarding --> GenesisForm: gate OK, model verified, engine ready
    [*] --> GenesisForm: model ready
    GenesisForm --> Generating: StartGenesis
    Generating --> TurnReady: GenesisResponse normalized
    TurnReady --> TurnRunning: ChooseActionChip / SubmitCustomAction
    TurnRunning --> TurnReady: IN_PROGRESS
    TurnRunning --> ChapterTransition: CHAPTER_CLEAR
    ChapterTransition --> TurnReady: ContinueToNextChapter
    TurnRunning --> Epilogue: VICTORY or DEFEAT
    Epilogue --> Finished: EpilogueResponse
    Finished --> GenesisForm: RestartGame
```

`TurnRunning` has sub-phases: `ADJUDICATED` (engine result shown: dice/tier badge) → `NARRATING` (streaming text) → `DRAWING` (sprite row reveal) → commit.

### 9.2 Contracts

```kotlin
package com.pixelgenesis.feature.adventure

import com.pixelgenesis.core.audio.SfxType
import com.pixelgenesis.core.model.ActionChip
import com.pixelgenesis.core.model.EngineResult
import com.pixelgenesis.core.model.Phase
import com.pixelgenesis.core.model.StatState
import com.pixelgenesis.core.renderer.sprite.Sprite16

enum class TurnPhase { ADJUDICATED, NARRATING, DRAWING }

sealed interface AdventureUiState {
    data object Loading : AdventureUiState

    data class Active(
        val worldTitle: String,
        val chapter: Int,
        val chapterTitle: String,
        val chapterTurn: Int,
        val phase: Phase,
        val chapterProgress: Int,
        val stats: List<StatState>,
        val narration: String,
        val sprite: Sprite16,
        val revealedRows: Int,
        val chips: List<ActionChip>,
        val lastEngineResult: EngineResult?,
        val turnPhase: TurnPhase?,     // null = waiting for input
        val crtEnabled: Boolean = true,
    ) : AdventureUiState

    data class ChapterTransition(
        val completedChapter: Int,
        val summary: String,
        val nextChapterTitle: String,
        val intro: String,             // streams in
        val sprite: Sprite16?,
        val isStreaming: Boolean,
    ) : AdventureUiState

    data class Epilogue(
        val isVictory: Boolean,
        val text: String,              // streams in
        val epithet: String?,
    ) : AdventureUiState

    data class Finished(
        val isVictory: Boolean,
        val worldTitle: String,
        val chaptersCleared: Int,
        val totalTurns: Int,
        val finalStats: List<StatState>,
        val epilogue: String,
        val epithet: String,
        val finalSprite: Sprite16,
    ) : AdventureUiState

    data class Error(val message: String, val canRetry: Boolean) : AdventureUiState
}

sealed interface AdventureIntent {
    data class ChooseActionChip(val chip: ActionChip) : AdventureIntent
    data class SubmitCustomAction(val text: String) : AdventureIntent
    data object ContinueToNextChapter : AdventureIntent
    data class ReportTurn(val turnIndex: Int, val category: String, val note: String) : AdventureIntent
    data object SkipReveal : AdventureIntent
    data object ToggleCrtShader : AdventureIntent
    data object ExportWorldCard : AdventureIntent
    data object ResumeSession : AdventureIntent
    data object RestartGame : AdventureIntent
}

sealed interface AdventureEffect {
    data class ShowToast(val message: String) : AdventureEffect
    data object HapticTick : AdventureEffect
    data object HapticImpact : AdventureEffect
    data class PlaySfx(val sfx: SfxType) : AdventureEffect
    data object PlayDialogueBlip : AdventureEffect
    data class ShareReport(val payload: String) : AdventureEffect // share sheet / email intent
}
```

---

## 10. Performance, Thermal, Battery & Audio Guardrails

1. **Inference isolation:** generation runs in `flowOn(Dispatchers.Default)`, collected in `viewModelScope`; cancellation on background/screen-off stops decoding (the turn is discarded, not committed).
2. **Engine lifecycle:** `Engine` is initialized once per process after onboarding (~10 s, cached kernels via `cacheDir`) and closed on app exit / low-memory trim; conversations are short-lived (`use {}` per call).
3. **Thermal headroom:** before each call, `PowerManager.getThermalHeadroom(10)` (API 30+):
   - `< 0.75` → normal.
   - `0.75..0.95` → **reduced mode**: narration target shortened (KR 80~120 chars / EN 30~45 words) and **sprite skipped** (prompt omits the sprite field; previous sprite reused).
   - `≥ 0.95` → 10 s cool-down notice before the next turn.
   - `NaN` (unsupported) → normal; `PowerManager.addThermalStatusListener` at `THERMAL_STATUS_SEVERE` forces reduced mode.
4. **Recomposition:** sprite colors are pre-parsed; the canvas reads only `Sprite16` and `revealedRows`. Streaming narration is appended to a `StateFlow<String>` throttled to 30 updates/s.
5. **Shader cost:** shader `time` animates only in HIGH_TENSION at 30 fps; otherwise static (no per-frame invalidation while reading).
6. **Audio:** dedicated high-priority coroutine; 2,048-frame buffer; paused with 0% CPU in background; audio focus respected.
7. **Storage:** model in `filesDir/models/` (excluded from backup); turn logs are small JSON (~2 KB/turn).

---

## 11. Roadmap

```mermaid
flowchart LR
    P0["Phase 0 (2 weeks): PoC & Go/No-Go"] --> P1["Phase 1: core loop (engine + text + streaming)"]
    P1 --> P2["Phase 2: sprite pipeline + CRT"]
    P2 --> P3["Phase 3: audio composer"]
    P3 --> P4["Phase 4: persistence, World Card, onboarding, policy"]
```

| Phase | Scope | Exit criteria |
|---|---|---|
| **0 — PoC (2 weeks)** | Desktop eval harness (LiteRT-LM CLI or HF Transformers; 50 concepts × full campaign, reusing `:core:engine`); Android minimal app (download → init → streaming); compare `.litertlm` vs `-gpu.litertlm`; sprite 16x16 vs half vs parametric | JSON parse (after repair) **≥ 97%** · schema **≥ 90%** · stat-id **≥ 98%** · language mirroring **≥ 98%** · sprite PASS rate **≥ 60%** · example-copy **≤ 5%** · KR turn p50 **≤ 10 s** and first char **≤ 1 s** on flagship. Token budget & latency tables (§2.5) replaced with measurements. Fail on JSON → evaluate GGUF + GBNF (§2.2). |
| **1 — Core loop** | Adjudication engine + tests (§4.4), genesis/turn/transition/epilogue prompts, streaming parser, MVI screens (text only) | Full 3-chapter campaign completion ≥ 95% in harness and on device |
| **2 — Sprites + CRT** | Sprite pipeline, silhouette library (72 halves), row reveal, AGSL + API 31–32 fallback | Fallback rate tracked; human rating ≥ 3/5 on ≥ 60% of shown sprites |
| **3 — Audio** | Composer, synthesizer, mixer/ducking, sfxr, focus handling | 7 scales × 4 states listening review |
| **4 — Release prep** | Room resume, World Card PNG, onboarding/download, device gate, Report button, blocklist, licenses screen, IARC | Play policy checklist passed |
