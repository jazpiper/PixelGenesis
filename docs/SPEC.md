# Technical Architecture & Specification (SPEC) — PixelGenesis

**Project Name:** PixelGenesis  
**Target Platform:** Android (Native Kotlin, Jetpack Compose, Material 3)  
**Min SDK:** 26 (Android 8.0) | **Target SDK:** 35 (Android 15) | **Full AGSL Shaders:** API 33+ (Android 13+)  
**AI Runtime:** Google MediaPipe GenAI Tasks (`LlmInference`) / Google LiteRT  
**Target Model:** Google Gemma 4 E2B INT4 Quantized (`gemma-4-e2b-it-gpu-int4.task`)  
**Language:** Kotlin 2.1+  
**Architecture:** MVI (Model-View-Intent) + Clean Architecture + Unidirectional Data Flow  

---

## 1. System Architecture Overview

PixelGenesis is engineered to operate in a fully self-contained offline environment. The architecture is decomposed into cleanly decoupled modules:

```
┌────────────────────────────────────────────────────────────────────────┐
│                              :app                                      │
│               Navigation, DI (Hilt), App Lifecycle                     │
└──────────────────────────────────┬─────────────────────────────────────┘
                                   │
         ┌─────────────────────────┴────────────────────────┐
         ▼                                                  ▼
┌─────────────────────────────────┐        ┌──────────────────────────────────┐
│      :feature:genesis           │        │      :feature:adventure          │
│  - Concept Input Screen         │        │  - Turn-based Chat & Canvas      │
│  - Genesis Progress State       │        │  - Stat Bar & Action Chips       │
│  - Opening Presentation         │        │  - World Card Summary & Export   │
└────────────────┬────────────────┘        └────────────────┬─────────────────┘
                 │                                          │
                 └──────────────────┬───────────────────────┘
                                    ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                                         :core                                          │
│  ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐ ┌──────────────────┐   │
│  │     :core:ai     │ │  :core:renderer  │ │   :core:audio    │ │  :core:database  │   │
│  │ - LlmInference   │ │ - Compose Canvas │ │ - AudioTrack PCM │ │ - Room SQLite    │   │
│  │ - Prompt Engine  │ │ - AGSL CRT Shader│ │ - 4-Ch Synthesizer│ │ - Session & Turns│   │
│  │ - ResilientParser│ │ - PNG Exporter   │ │ - Sfxr Generator │ │ - World Card Store│  │
│  └──────────────────┘ └──────────────────┘ └──────────────────┘ └──────────────────┘   │
│  ┌──────────────────────────────────────────────────────────────────────────────────┐  │
│  │                                   :core:model                                    │  │
│  │      WorldConfig, Stat, AudioTheme, TurnResult, Sprite16, ActionChip, AudioCue   │  │
│  └──────────────────────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. On-Device AI Engine (`:core:ai`)

### 2.1 Target Model: Google Gemma 4 E2B INT4
- **Parameters:** ~2 Billion parameters.
- **Quantization:** INT4 weight-only / dynamic activation quantization packaged as a MediaPipe `.task` binary.
- **File Footprint:** ~1.15 GB on internal storage (`/data/user/0/.../files/models/`).
- **Memory (RAM) Footprint:**
  - Base APK & App: ~120 MB
  - Model In-Memory Weights & KV-Cache: ~1.6 GB to 1.9 GB
  - Total Memory: Well within standard 8GB/12GB modern Android RAM limits.
- **Inference Acceleration:** GPU Delegate via OpenCL/Vulkan (`LlmInference.Backend.GPU`).

### 2.2 Dual AI Runtime Architecture (MediaPipe GenAI & Google LiteRT-LM)
Google's on-device SLM execution strategy on Android is transitioning: MediaPipe GenAI Tasks is in maintenance mode, while **LiteRT-LM** (Lite Runtime for Large Models) serves as the primary production-grade runtime for mobile Gemma deployment with optimized NPU/GPU acceleration. PixelGenesis abstracts the inference layer behind `AiInferenceEngine` to support both runtimes seamlessly.

#### 1. Common AI Engine Interface
```kotlin
package com.pixelgenesis.core.ai

interface AiInferenceEngine {
    suspend fun initialize()
    suspend fun generateResponse(prompt: String): String
    fun close()
}
```

#### 2. MediaPipe GenAI Implementation (`MediaPipeLlmEngine`)
```kotlin
package com.pixelgenesis.core.ai

import android.content.Context
import com.google.mediapipe.tasks.genai.llminference.LlmInference
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

class MediaPipeLlmEngine(
    private val context: Context,
    private val modelFile: File
) : AiInferenceEngine {
    private var llmInference: LlmInference? = null

    override suspend fun initialize() = withContext(Dispatchers.IO) {
        val options = LlmInference.LlmInferenceOptions.builder()
            .setModelPath(modelFile.absolutePath)
            .setMaxTokens(512)                     // Accommodates Korean BPE expansion (~320-450 tokens) and English (~250 tokens)
            .setMaxTopK(40)                        // Balances creative variety and schema adherence
            .setTemperature(0.6f)                  // Lower temperature prevents JSON syntax breakage
            .setRandomSeed(42)
            .setPreferredBackend(LlmInference.Backend.GPU)
            .build()

        llmInference = LlmInference.createFromOptions(context, options)
    }

    override suspend fun generateResponse(prompt: String): String = withContext(Dispatchers.Default) {
        val engine = checkNotNull(llmInference) { "LlmInference is not initialized" }
        engine.generateResponse(prompt)
    }

    override fun close() {
        llmInference?.close()
        llmInference = null
    }
}
```

#### 3. LiteRT-LM Implementation (`LiteRtLlmEngine`)
For production devices leveraging hardware NPU/GPU via Google LiteRT (Lite Runtime for Large Models):
```kotlin
package com.pixelgenesis.core.ai

import android.content.Context
import com.google.ai.edge.litert.CompiledModel
import com.google.ai.edge.litert.LiteRt
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

class LiteRtLlmEngine(
    private val context: Context,
    private val modelFile: File
) : AiInferenceEngine {
    private var compiledModel: CompiledModel? = null

    override suspend fun initialize() = withContext(Dispatchers.IO) {
        // LiteRT-LM allocates dedicated NPU/GPU delegates with zero-copy tensor buffers
        val environment = LiteRt.createEnvironment()
        compiledModel = environment.loadModel(
            modelPath = modelFile.absolutePath,
            options = LiteRt.ModelOptions(
                preferredBackend = LiteRt.Backend.NPU_OR_GPU,
                maxContextTokens = 2048,
                maxOutputTokens = 512,
                temperature = 0.6f,
                topK = 40
            )
        )
    }

    override suspend fun generateResponse(prompt: String): String = withContext(Dispatchers.Default) {
        val model = checkNotNull(compiledModel) { "LiteRT model is not initialized" }
        model.generate(prompt)
    }

    override fun close() {
        compiledModel?.close()
        compiledModel = null
    }
}
```

### 2.3 Context Window Budgeting & Rolling Buffer Strategy
Gemma 4 E2B operates best within a 2,048-token context window on mobile to avoid KV-cache bloat and thermal throttling.

#### Multilingual Token Budgeting & Gemma 4 PLE Tokenizer
Gemma 4 incorporates an expanded **256,000-token vocabulary** with Parameter-efficient Language Embeddings (PLE). Unlike legacy models where Korean Hangul characters suffered a 3.5x~4.5x token inflation penalty, Gemma 4 features direct byte-level BPE encodings for common Hangul syllables and Korean morphemes. The practical BPE token expansion ratio for Korean text is **1.3x to 1.8x** compared to Latin English text.

To ensure deterministic performance in both languages, PixelGenesis allocates context buffers dynamically:

| Component | English Session | Korean Session (1.3x~1.8x BPE) | Role & Lifetime |
|---|---|---|---|
| **System Prompt & Schema** | ~120 tokens | ~150 tokens | Static / KV-cache reused |
| **World Rules & Stat Contracts** | ~150 tokens | ~220 tokens | Immutable session baseline |
| **Historical Context (Rolling 2 Turns)**| ~200 tokens | ~320 tokens | Turns $N-1$ and $N-2$ |
| **Milestone Memory Summary** | ~80 tokens | ~130 tokens | Aggregated prior turn bullets |
| **Latest Player Action** | ~30 tokens | ~45 tokens | Current turn input |
| **Output Generation Buffer** | ~300 tokens | ~450 tokens (Max 512 reserved) | Single-pass unified turn JSON |
| **Total Active Context** | **~880 tokens** | **~1,315 tokens** | Single inference pass footprint |
| **Headroom / Safety Margin** | **~1,168 tokens** | **~733 tokens** | Buffer against prompt variance & spikes |

#### Rolling Context Compression & Pruning Algorithm:
1. **Turn 1 to 3:** Retain full prompt and response turns.
2. **Turn 4+ (English Sessions):**
   - Turns older than $N-2$ are compressed into a single bulleted sentence:  
     `"Prior milestones: Slain Wyvern scout (T2), poisoned by tail (T3)."`
   - Prompt layout: System Prompt + Immutable World Genesis + Compressed Milestones + Turn $N-1$ + Turn $N$ Input.
3. **Turn 3+ Dynamic Compaction (Korean Sessions):**
   - Because Korean descriptive turns have a higher token density (~160 tokens/turn vs ~100 tokens/turn in English), the client checks prompt token length before each turn.
   - If rolling history exceeds **450 tokens**, turns older than $N-1$ are immediately compressed into an ultra-condensed milestone string:  
     `"이전 주요 사건: T1 상암벌 함성으로 아주리 수비벽 붕괴, T2 골든골 작렬로 결승 진출."` (only ~35 tokens).
   - This ensures the entire prompt stays strictly below **1,350 tokens**, preserving at least **698 tokens** for output generation and preventing any risk of mid-generation JSON cut-off.

#### Prompt Interpolation Specifications:
To guarantee that the on-device 2B model emits valid ASCII `stat.id` references matching `GenesisResponse`, the client formats `{CURRENT_STATS_FORMATTED}` explicitly pairing the canonical ASCII `id` with its display name:

- **English Session Format:**
  ```text
  - Red Devil Morale [id: morale]: 85/100 (Danger threshold: <= 20)
  - Spicy Stamina [id: stamina]: 75/100 (Danger threshold: <= 15)
  - Tactical Hype [id: hype]: 60/100 (Danger threshold: <= 10)
  - Ref Caution [id: caution]: 15/100 (Danger threshold: >= 85)
  ```
- **Korean Session Format:**
  ```text
  - 붉은악마 사기 [id: morale]: 85/100 (위험 임계치: <= 20)
  - 불닭 지구력 [id: stamina]: 75/100 (위험 임계치: <= 15)
  - 함성 게이지 [id: shout_gauge]: 60/100 (위험 임계치: <= 10)
  - 심판 경고도 [id: ref_caution]: 15/100 (위험 임계치: >= 85)
  ```

Similarly, `{CONDENSED_MILESTONES}` provides a condensed chronological anchor:
- **English:** `"Prior milestones: T1 Reached outer ridge (paintball applied), T2 Dodged fire breath."`
- **Korean:** `"이전 주요 사건: T1 상암벌 함성으로 아주리 수비벽 붕괴, T2 골든골 작렬로 결승 진출."`

---

## 3. Strict Schema Enforcement & Resilient Parsing

### 3.1 Unified JSON Contracts

#### 1. World Genesis Response Schema
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "GenesisResponse",
  "type": "object",
  "required": ["worldTitle", "theme", "objective", "failCondition", "stats", "hero", "prologue", "openingActions", "initialSprite", "audioTheme"],
  "properties": {
    "worldTitle": { "type": "string" },
    "theme": { "type": "string" },
    "objective": { "type": "string" },
    "failCondition": { "type": "string" },
    "stats": {
      "type": "array",
      "minItems": 3,
      "maxItems": 4,
      "items": {
        "type": "object",
        "required": ["id", "name", "value", "min", "max", "dangerThreshold"],
        "properties": {
          "id": { "type": "string" },
          "name": { "type": "string" },
          "value": { "type": "integer" },
          "min": { "type": "integer", "default": 0 },
          "max": { "type": "integer", "default": 100 },
          "dangerThreshold": { "type": "integer" }
        }
      }
    },
    "hero": {
      "type": "object",
      "required": ["name", "title", "perk"],
      "properties": {
        "name": { "type": "string" },
        "title": { "type": "string" },
        "perk": { "type": "string" }
      }
    },
    "prologue": { "type": "string" },
    "openingActions": {
      "type": "array",
      "minItems": 3,
      "maxItems": 3,
      "items": { "type": "string" }
    },
    "initialSprite": { "$ref": "#/definitions/Sprite16" },
    "audioTheme": {
      "type": "object",
      "required": ["mood", "bpm", "scale", "leadInstrument"],
      "properties": {
        "mood": { "type": "string", "description": "Atmospheric descriptor matching world genre" },
        "bpm": { "type": "integer", "minimum": 60, "maximum": 160 },
        "scale": {
          "type": "string",
          "enum": ["major_pentatonic", "minor_pentatonic", "natural_minor", "phrygian", "dorian", "blues", "heroic_major"]
        },
        "leadInstrument": {
          "type": "string",
          "enum": ["square_lead", "pulse_lead", "triangle_lead"]
        }
      }
    }
  },
  "definitions": {
    "Sprite16": {
      "type": "object",
      "required": ["name", "palette", "matrix"],
      "properties": {
        "name": { "type": "string" },
        "palette": {
          "type": "object",
          "additionalProperties": { "type": "string" }
        },
        "matrix": {
          "type": "array",
          "minItems": 16,
          "maxItems": 16,
          "items": { "type": "string", "minLength": 16, "maxLength": 16 }
        }
      }
    }
  }
}
```

#### 2. Turn Execution Response Schema
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "TurnResponse",
  "type": "object",
  "required": ["narration", "statDeltas", "status", "sprite", "nextActions", "sfx"],
  "properties": {
    "narration": { "type": "string", "description": "50-80 words vivid story resolution" },
    "statDeltas": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["id", "delta", "reason"],
        "properties": {
          "id": { "type": "string" },
          "delta": { "type": "integer" },
          "reason": { "type": "string" }
        }
      }
    },
    "status": {
      "type": "string",
      "enum": ["IN_PROGRESS", "VICTORY", "DEFEAT"]
    },
    "sprite": { "$ref": "#/definitions/Sprite16" },
    "nextActions": {
      "type": "array",
      "minItems": 3,
      "maxItems": 3,
      "items": { "type": "string" }
    },
    "sfx": {
      "type": "string",
      "enum": ["hit", "powerup", "danger", "magic", "coin", "victory", "defeat", "none"]
    },
    "audioModulation": {
      "type": "object",
      "properties": {
        "tension": { "type": "number", "minimum": 0.0, "maximum": 1.0 },
        "tempoDelta": { "type": "integer", "minimum": -30, "maximum": 30 }
      }
    }
  }
}
```

#### 3. Multilingual UTF-8 Character Encoding & Contract Rules
To ensure seamless dynamic language switching between Korean and English:
- **Creative / Player-Facing Text Fields (UTF-8 Unicode):**
  - `worldTitle`, `theme`, `objective`, `failCondition`, `hero.name`, `hero.title`, `hero.perk`, `prologue`, `openingActions`, `narration`, `statDeltas[].reason`, `nextActions`, `sprite.name`, `audioTheme.mood`
  - Fully support full UTF-8 Unicode including Hangul syllables (`U+AC00..U+D7A3`), punctuation, and Latin scripts.
- **Engine / System Identifiers & Resilient Stat Key Binding:**
  - `stat.id`: The system prompt instructs Gemma 4 to emit canonical ASCII `lower_snake_case` (e.g. `morale`, `stamina`, `shout_gauge`, `sync_rate`, `ref_caution`). However, to guard against 2B SLM temperature variance where the model might emit a Korean stat display name or keyword in `statDeltas[].id`, the client-side `ResilientJsonParser.resolveStatId` provides deterministic multi-tier resolution (direct ID match -> exact display name match -> morpheme/substring match).
  - `status`: Fixed ASCII enum (`"IN_PROGRESS"`, `"VICTORY"`, `"DEFEAT"`).
  - `sprite.palette`: Keys are single ASCII chars (`"."` for transparent, `"A"`..`"H"`).
  - `sprite.matrix`: List of 16 strings, each exactly 16 ASCII palette characters.
  - `audioTheme`: `scale` (`"major_pentatonic"`, `"minor_pentatonic"`, `"natural_minor"`, `"phrygian"`, `"dorian"`, `"blues"`, `"heroic_major"`), `leadInstrument` (`"square_lead"`, `"pulse_lead"`, `"triangle_lead"`), `bpm` (integer 60-160).
  - `sfx`: Fixed ASCII enum (`"hit"`, `"powerup"`, `"danger"`, `"magic"`, `"coin"`, `"victory"`, `"defeat"`, `"none"`).
  - `audioModulation`: `tension` (float 0.0-1.0), `tempoDelta` (integer -30 to +30).

### 3.2 Resilient JSON Stream & Fallback Sanitizer
On-device SLMs can occasionally produce trailing markdown fences, missing closing braces on token cut-off, or unescaped characters. The client implements a robust 4-tier recovery parser utilizing stack-based delimiter balancing to handle incomplete or truncated JSON streams:

```kotlin
package com.pixelgenesis.core.ai.parser

import com.pixelgenesis.core.model.Stat
import kotlinx.serialization.json.Json
import java.util.ArrayDeque

object ResilientJsonParser {
    val json = Json {
        ignoreUnknownKeys = true
        isLenient = true
        coerceInputValues = true
    }

    /**
     * Sanitizes raw output from on-device SLM.
     * Recovers from markdown fences, conversational noise, dangling commas,
     * and sudden token truncation using stack-based bracket/brace balancing.
     */
    fun sanitizeLlmOutput(raw: String): String {
        var clean = raw.trim()

        // Tier 1: Strip markdown code block fences (```json ... ```)
        if (clean.startsWith("```json")) clean = clean.removePrefix("```json")
        if (clean.startsWith("```")) clean = clean.removePrefix("```")
        if (clean.endsWith("```")) clean = clean.removeSuffix("```")
        clean = clean.trim()

        // Tier 2: Extract substring from first '{'
        val firstBrace = clean.indexOf('{')
        if (firstBrace == -1) return clean
        clean = clean.substring(firstBrace)

        // Tier 3: Stack-based balanced recovery for truncated JSON
        var inString = false
        var escape = false
        val stack = ArrayDeque<Char>()
        val buffer = StringBuilder()

        for (ch in clean) {
            if (escape) {
                escape = false
                buffer.append(ch)
                continue
            }
            if (ch == '\\' && inString) {
                escape = true
                buffer.append(ch)
                continue
            }
            if (ch == '"') {
                inString = !inString
                buffer.append(ch)
                continue
            }
            if (inString) {
                buffer.append(ch)
                continue
            }

            when (ch) {
                '{', '[' -> {
                    stack.push(ch)
                    buffer.append(ch)
                }
                '}' -> {
                    if (stack.isNotEmpty() && stack.peek() == '{') {
                        stack.pop()
                        buffer.append(ch)
                    }
                }
                ']' -> {
                    if (stack.isNotEmpty() && stack.peek() == '[') {
                        stack.pop()
                        buffer.append(ch)
                    }
                }
                else -> buffer.append(ch)
            }
        }

        // Close dangling string if cut off midway
        if (inString) {
            buffer.append('"')
        }

        var result = buffer.toString()

        // Tier 4: Repair dangling commas before closing braces/brackets and at string end
        result = result.replace(Regex(",\\s*([}\\]])"), "$1")
        result = result.replace(Regex(",\\s*$"), "")

        // Close all unclosed brackets/braces in reverse order
        while (stack.isNotEmpty()) {
            when (stack.pop()) {
                '{' -> result += "}"
                '[' -> result += "]"
            }
        }

        return result
    }

    /**
     * Resolves a raw stat ID from TurnResponse statDeltas against the active session's stats.
     * Guards against 2B SLMs emitting Korean display names or morphemes instead of canonical ASCII IDs.
     * Tier 1: Case-insensitive match on canonical stat.id
     * Tier 2: Exact normalized match on stat.name (whitespace/case-stripped)
     * Tier 3: Substring / morpheme containment match
     */
    fun resolveStatId(rawId: String, currentStats: List<Stat>): String? {
        val trimmedRaw = rawId.trim()
        if (trimmedRaw.isEmpty()) return null

        // Tier 1: Exact match on canonical ASCII id
        currentStats.firstOrNull { it.id.equals(trimmedRaw, ignoreCase = true) }?.let { return it.id }

        // Tier 2: Normalized match on stat.name
        val cleanRaw = trimmedRaw.replace(" ", "").lowercase()
        currentStats.firstOrNull { it.name.replace(" ", "").lowercase() == cleanRaw }?.let { return it.id }

        // Tier 3: Substring / Morpheme containment match (e.g. "사기" in "붉은악마 사기")
        currentStats.firstOrNull {
            val cleanName = it.name.replace(" ", "").lowercase()
            cleanName.contains(cleanRaw) || cleanRaw.contains(cleanName)
        }?.let { return it.id }

        return null
    }

    fun normalizeMatrix(matrix: List<String>): List<String> {
        // Ensure strictly 16 lines of 16 characters each
        val result = mutableListOf<String>()
        for (i in 0 until 16) {
            val line = matrix.getOrNull(i) ?: "................"
            val padded = if (line.length < 16) line.padEnd(16, '.') else line.take(16)
            result.add(padded)
        }
        return result
    }
}
```

---

## 4. Real-Time 16x16 Pixel Art & CRT AGSL Shader Engine

### 4.1 Jetpack Compose Canvas Point Renderer & Shader Binding
The sprite renderer avoids bitmap scaling interpolation by computing integer grid units directly onto the Compose `DrawScope`. On Android 13+ (API 33+), when `enableScanlines` is active, it attaches hardware-accelerated AGSL `RuntimeShader` via `Modifier.graphicsLayer`:

```kotlin
package com.pixelgenesis.core.renderer

import android.graphics.RenderEffect
import android.graphics.RuntimeShader
import android.os.Build
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asComposeRenderEffect
import androidx.compose.ui.graphics.graphicsLayer
import androidx.core.graphics.toColorInt
import com.pixelgenesis.core.model.Sprite16

private const val CRT_SHADER_SRC = """
    uniform shader composableImage;
    uniform float2 resolution;
    uniform float time;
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
        float2 curvedUv = curveCoordinates(uv);

        // Screen boundary blackout for CRT curve
        if (curvedUv.x < 0.0 || curvedUv.x > 1.0 || curvedUv.y < 0.0 || curvedUv.y > 1.0) {
            return half4(0.0, 0.0, 0.0, 1.0);
        }

        half4 color = composableImage.eval(curvedUv * resolution);

        // Horizontal scanline modulation
        float scanline = (sin(curvedUv.y * resolution.y * 3.14159265) + 1.0) * 0.5;
        color.rgb *= mix(1.0, scanline, scanlineIntensity);

        // Phosphor triad subpixel simulation (Note: AGSL forbids '%', uses mod())
        float subpixel = mod(fragCoord.x, 3.0);
        if (subpixel < 1.0) {
            color.rgb *= half3(1.05, 0.95, 0.95);
        } else if (subpixel < 2.0) {
            color.rgb *= half3(0.95, 1.05, 0.95);
        } else {
            color.rgb *= half3(0.95, 0.95, 1.05);
        }

        // Screen edge vignette
        float vignette = curvedUv.x * curvedUv.y * (1.0 - curvedUv.x) * (1.0 - curvedUv.y);
        vignette = clamp(pow(16.0 * vignette, 0.25), 0.0, 1.0);
        color.rgb *= vignette;

        return color;
    }
"""

@Composable
fun PixelSpriteView(
    sprite: Sprite16,
    modifier: Modifier = Modifier,
    enableScanlines: Boolean = true
) {
    val crtShader = remember {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            RuntimeShader(CRT_SHADER_SRC)
        } else null
    }

    val shaderModifier = if (enableScanlines && crtShader != null && Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
        Modifier.graphicsLayer {
            crtShader.setFloatUniform("resolution", size.width, size.height)
            crtShader.setFloatUniform("time", 0f)
            crtShader.setFloatUniform("scanlineIntensity", 0.25f)
            crtShader.setFloatUniform("curvature", 0.06f)
            renderEffect = RenderEffect
                .createRuntimeShaderEffect(crtShader, "composableImage")
                .asComposeRenderEffect()
        }
    } else Modifier

    Canvas(
        modifier = modifier
            .fillMaxWidth()
            .aspectRatio(1f)
            .then(shaderModifier)
    ) {
        val pixelSize = size.minDimension / 16f
        val xOffset = (size.width - (pixelSize * 16)) / 2f
        val yOffset = (size.height - (pixelSize * 16)) / 2f

        for (row in 0 until 16) {
            val line = sprite.matrix.getOrNull(row) ?: continue
            for (col in 0 until 16) {
                val char = line.getOrNull(col) ?: '.'
                val colorHex = sprite.palette[char.toString()]
                if (colorHex != null && colorHex != "TRANSPARENT" && colorHex != "#00000000") {
                    val color = parseHexColor(colorHex)
                    drawRect(
                        color = color,
                        topLeft = Offset(xOffset + col * pixelSize, yOffset + row * pixelSize),
                        size = Size(pixelSize, pixelSize)
                    )
                }
            }
        }
    }
}

fun parseHexColor(hex: String): Color {
    return try {
        Color(hex.toColorInt())
    } catch (_: Exception) {
        Color.Magenta // Fallback for invalid hex
    }
}
```

### 4.2 Hardware AGSL CRT Scanline & Bloom Shader Specification
The AGSL shader code runs directly on the GPU pipeline via Skia RenderEffect:
- **Curvature:** Warps normalized UV coordinates outwards, simulating spherical glass bulb reflections.
- **Scanlines:** Sine wave modulation synchronized with render resolution height.
- **Phosphor Triad Mask:** Simulates RGB physical phosphor bars using `mod(fragCoord.x, 3.0)` without unsupported modulo `%` operations.
- **Vignette:** Smooth polynomial falloff toward canvas boundaries.

---

## 5. Real-Time Dynamic Procedural Audio Engine (`:core:audio`)

### 5.1 Architecture & Android `AudioTrack` Streaming Pipeline
PixelGenesis operates under a strict 0MB audio asset footprint: zero sound files (`.mp3`, `.ogg`, `.wav`) are bundled into the APK. The entire audio experience—4-channel adaptive retro chiptune BGM and procedural retro SFX—is synthesized mathematically in software and streamed directly into Android's native `AudioTrack`:

```
┌────────────────────────────────────────────────────────────────────────┐
│                              :core:audio                               │
│                                                                        │
│   ┌──────────────────────────────────────────────────────────────┐     │
│   │                        AudioDirector                         │     │
│   │  - Evaluates Stat Thresholds (Danger Check)                  │     │
│   │  - Dynamic State Machine: EXPLORATION, TENSION, TRIUMPH, ... │     │
│   │  - BPM & Musical Key Scaling (60 ~ 160 BPM)                  │     │
│   │  - Narrative Audio Cue Dispatcher                            │     │
│   └───────────────┬──────────────────────────────┬───────────────┘     │
│                   │                              │                     │
│                   ▼                              ▼                     │
│   ┌──────────────────────────────┐ ┌──────────────────────────────┐    │
│   │     ChiptuneSynthesizer      │ │        SfxrGenerator         │    │
│   │  - Ch1: Pulse 1 Lead (12-50%)│ │  - Mathematical Envelopes    │    │
│   │  - Ch2: Pulse 2 Arpeggiator  │ │  - Hit, Powerup, Danger      │    │
│   │  - Ch3: Triangle Bass        │ │  - Magic, Coin, Fanfare      │    │
│   │  - Ch4: LFSR Noise Drums     │ │  - Typewriter Speech Blips   │    │
│   └───────────────┬──────────────┘ └──────────────┬───────────────┘    │
│                   │                              │                     │
│                   └──────────────┬───────────────┘                     │
│                                  ▼                                     │
│   ┌──────────────────────────────────────────────────────────────┐     │
│   │                 Polyphonic PCM Mixer (44.1kHz)               │     │
│   │  - 16-Bit Mono Streaming Ring Buffer (2048 samples / ~46ms)  │     │
│   │  - Soft-Clipping Saturation (-32768 to 32767)                │     │
│   └──────────────────────────────┬───────────────────────────────┘     │
│                                  │                                     │
│                                  ▼                                     │
│   ┌──────────────────────────────────────────────────────────────┐     │
│   │             android.media.AudioTrack (MODE_STREAM)           │     │
│   │  - Low Latency Hardware Direct Output Buffer                 │     │
│   └──────────────────────────────────────────────────────────────┘     │
└────────────────────────────────────────────────────────────────────────┘
```

#### Android `AudioTrack` Configuration
The synthesizer writes raw PCM byte streams continuously to `AudioTrack` on a dedicated audio coroutine dispatcher:
- **Encoding:** `AudioFormat.ENCODING_PCM_16BIT`
- **Sample Rate:** `44,100 Hz` (Standard CD-quality 44.1 kHz)
- **Channel Configuration:** `AudioFormat.CHANNEL_OUT_MONO` (authentic retro mono output)
- **Transfer Mode:** `AudioTrack.MODE_STREAM`
- **Usage & Content Type:** `AudioAttributes.USAGE_GAME`, `AudioAttributes.CONTENT_TYPE_MUSIC`
- **Buffer Size:** Calculated via `AudioTrack.getMinBufferSize(44100, AudioFormat.CHANNEL_OUT_MONO, AudioFormat.ENCODING_PCM_16BIT)`. Configured to 2048 16-bit samples (~46.4ms buffer), guaranteeing zero underruns while avoiding perceivable audio lag.

### 5.2 4-Channel Polyphonic Chiptune Synthesizer (`ChiptuneSynthesizer`)
The BGM sequencer emulates vintage programmable sound generators (PSG):

1. **Pulse Channel 1 (Lead Melody):**
   - Waveform: Square wave with dynamic pulse width modulation (PWM: 12.5%, 25%, 50% duty cycle).
   - Features: Smooth pitch portamento, frequency vibrato (`vibDepth`, `vibRate`), and lead instrument timbres (`square_lead`, `pulse_lead`, `triangle_lead`).
   - Formula:
     $$S_{\text{pulse}}(t) = \begin{cases} +1.0 & \text{if } (t \cdot f \pmod 1) < D \\ -1.0 & \text{otherwise} \end{cases}$$
     where $D \in \{0.125, 0.25, 0.50\}$ is the duty cycle.

2. **Pulse Channel 2 (Harmony & Arpeggio):**
   - Waveform: 12.5% pulse wave creating signature retro buzzing harmony.
   - Features: Rapid 16th-note/32nd-note chord arpeggiation (root, third, fifth, octave) cycling dynamically with tension levels.

3. **Triangle Channel 3 (Bassline):**
   - Waveform: Pure anti-aliased triangle wave providing a solid, warm low-end foundation.
   - Formula:
     $$S_{\text{triangle}}(t) = 2 \cdot |2 \cdot (t \cdot f \pmod 1) - 1| - 1$$

4. **Noise Channel 4 (Percussion & Drums):**
   - Waveform: Linear Feedback Shift Register (LFSR) 15-bit pseudo-random noise generator.
   - Modes:
     - *Snare / Hi-Hat:* White noise bursts with rapid exponential decay (30ms - 80ms).
     - *Kick:* Low-frequency pitch-swept triangle-sine thump combined with initial noise click.

#### Musical Scales & Frequency Tables
Frequencies are mathematically calculated based on standard Equal Temperament ($f = 440 \cdot 2^{(n - 69)/12}$):
- `major_pentatonic`: Root, M2, M3, P5, M6 (bright, adventurous)
- `minor_pentatonic`: Root, m3, P4, P5, m7 (folk, gritty, samurai/martial)
- `natural_minor`: Root, M2, m3, P4, P5, m6, m7 (peril, somber exploration)
- `phrygian`: Root, m2, m3, P4, P5, m6, m7 (exotic, dark mystical, cyber-exorcism)
- `dorian`: Root, M2, m3, P4, P5, M6, m7 (neo-noir, cyberpunk retro-future)
- `blues`: Root, m3, P4, d5, P5, m7 (gritty urban, cunning rogue)
- `heroic_major`: Root, M2, M3, P4, P5, M6, M7 (triumphant, sports fanfare, epic)

### 5.3 Procedural Retro Sound Effects Engine (`SfxrGenerator`)
Direct algorithmic implementation of Tomas Pettersson's sfxr algorithm running on-the-fly:

```kotlin
package com.pixelgenesis.core.audio

enum class WaveType {
    SQUARE, TRIANGLE, NOISE
}

enum class SfxType {
    HIT, POWERUP, DANGER, MAGIC, COIN, VICTORY, DEFEAT, BLIP, NONE
}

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
    val arpSpeed: Float = 0.0f
)

interface SfxrGenerator {
    fun playSfx(sfx: SfxType)
    fun playCustom(params: SfxParams)
}

interface ChiptuneSynthesizer {
    fun configure(scale: String, leadInstrument: String, bpm: Int)
    fun start()
    fun transitionState(state: AudioState, targetBpm: Int)
    fun stop()
}
```

**Pre-Engineered Algorithmic Presets:**
- `HIT`: `SfxParams(waveType = WaveType.NOISE, baseFreq = 0.4f, freqRamp = -0.4f, attackTime = 0.0f, sustainTime = 0.1f, decayTime = 0.2f, sustainPunch = 0.4f)`
- `POWERUP`: `SfxParams(waveType = WaveType.SQUARE, baseFreq = 0.2f, freqRamp = 0.5f, arpMod = 0.4f, arpSpeed = 0.1f, attackTime = 0.0f, sustainTime = 0.3f, decayTime = 0.3f)`
- `DANGER`: `SfxParams(waveType = WaveType.SQUARE, baseFreq = 0.15f, vibDepth = 0.5f, vibSpeed = 0.4f, attackTime = 0.05f, sustainTime = 0.4f, decayTime = 0.3f)`
- `MAGIC`: `SfxParams(waveType = WaveType.SQUARE, baseFreq = 0.5f, freqRamp = 0.2f, dutyCycle = 0.25f, dutyRamp = -0.3f, vibDepth = 0.4f, vibSpeed = 0.6f, decayTime = 0.5f)`
- `COIN`: `SfxParams(waveType = WaveType.SQUARE, baseFreq = 0.6f, attackTime = 0.0f, sustainTime = 0.15f, decayTime = 0.25f, arpMod = 0.5f, arpSpeed = 0.06f)`
- `VICTORY`: `SfxParams(waveType = WaveType.SQUARE, baseFreq = 0.35f, freqRamp = 0.3f, arpMod = 0.6f, arpSpeed = 0.12f, sustainTime = 0.5f, decayTime = 0.5f)`
- `DEFEAT`: `SfxParams(waveType = WaveType.TRIANGLE, baseFreq = 0.4f, freqRamp = -0.5f, vibDepth = 0.3f, sustainTime = 0.3f, decayTime = 0.6f)`
- `BLIP` (Dialogue Typewriter): `SfxParams(waveType = WaveType.SQUARE, baseFreq = 0.7f + (Math.random().toFloat() * 0.1f), attackTime = 0.0f, sustainTime = 0.015f, decayTime = 0.02f)`

### 5.4 Dynamic Sound State Machine (`AudioDirector`)
The `AudioDirector` acts as the coordinator between the game's narrative engine and the synthesizer:

```kotlin
package com.pixelgenesis.core.audio

import com.pixelgenesis.core.model.AudioTheme
import com.pixelgenesis.core.model.Stat

enum class AudioState {
    EXPLORATION,
    HIGH_TENSION,
    TRIUMPH,
    DEFEAT
}

class AudioDirector(
    private val synthesizer: ChiptuneSynthesizer,
    private val sfxr: SfxrGenerator
) {
    private var currentState: AudioState = AudioState.EXPLORATION
    private var baseBpm: Int = 120
    private var currentBpm: Int = 120
    private var activeTheme: AudioTheme? = null

    fun initializeWorld(theme: AudioTheme) {
        this.activeTheme = theme
        this.baseBpm = theme.bpm
        this.currentBpm = theme.bpm
        this.currentState = AudioState.EXPLORATION
        synthesizer.configure(
            scale = theme.scale,
            leadInstrument = theme.leadInstrument,
            bpm = currentBpm
        )
        synthesizer.start()
    }

    fun onTurnResolved(
        stats: List<Stat>,
        status: String,
        sfx: SfxType,
        tensionModulation: Float? = null,
        tempoDelta: Int? = null
    ) {
        // 1. Trigger narrative retro sound effect
        if (sfx != SfxType.NONE) {
            sfxr.playSfx(sfx)
        }

        // 2. Evaluate state transitions with bidirectional danger threshold support
        // Handles both floor danger thresholds (HP/Morale: value <= dangerThreshold)
        // and ceiling danger thresholds (Caution/Suspicion/Rage: value >= dangerThreshold)
        val isDanger = stats.any { stat ->
            if (stat.dangerThreshold > 50) {
                stat.value >= stat.dangerThreshold
            } else {
                stat.value <= stat.dangerThreshold
            }
        }
        val tension = tensionModulation ?: 0.0f

        currentState = when {
            status == "VICTORY" -> AudioState.TRIUMPH
            status == "DEFEAT" -> AudioState.DEFEAT
            isDanger || tension >= 0.7f -> AudioState.HIGH_TENSION
            else -> AudioState.EXPLORATION
        }

        // 3. Dynamically modulate tempo
        val delta = tempoDelta ?: when (currentState) {
            AudioState.HIGH_TENSION -> +18
            AudioState.TRIUMPH -> +8
            AudioState.DEFEAT -> -24
            AudioState.EXPLORATION -> 0
        }
        currentBpm = (baseBpm + delta).coerceIn(60, 160)

        // 4. Dispatch state and tempo to synthesizer on next bar boundary
        synthesizer.transitionState(currentState, currentBpm)
    }

    fun playDialogueBlip() {
        sfxr.playSfx(SfxType.BLIP)
    }

    fun stop() {
        synthesizer.stop()
    }
}
```

## 6. Data Models & Room Persistence (`:core:model`, `:core:database`)

### 6.1 Core Domain Models (`:core:model`)

```kotlin
package com.pixelgenesis.core.model

import com.pixelgenesis.core.audio.SfxType

data class AudioTheme(
    val mood: String,
    val bpm: Int,
    val scale: String,
    val leadInstrument: String
)

data class AudioModulation(
    val tension: Float? = null,
    val tempoDelta: Int? = null
)

data class AudioCue(
    val sfx: SfxType,
    val modulation: AudioModulation? = null
)

data class Stat(
    val id: String,
    val name: String,
    val value: Int,
    val min: Int = 0,
    val max: Int = 100,
    val dangerThreshold: Int
)

data class Sprite16(
    val name: String,
    val palette: Map<String, String>,
    val matrix: List<String>
)

data class StatDelta(
    val id: String,
    val delta: Int,
    val reason: String
)

data class TurnResult(
    val narration: String,
    val statDeltas: List<StatDelta>,
    val status: String,
    val sprite: Sprite16,
    val nextActions: List<String>,
    val sfx: SfxType,
    val audioModulation: AudioModulation? = null
)
```

### 6.2 Room Database Entities (`:core:database`)

```kotlin
package com.pixelgenesis.core.database.entity

import androidx.room.Entity
import androidx.room.ForeignKey
import androidx.room.Index
import androidx.room.PrimaryKey

@Entity(tableName = "world_sessions")
data class WorldSessionEntity(
    @PrimaryKey val id: String,
    val conceptPrompt: String,
    val worldTitle: String,
    val theme: String,
    val objective: String,
    val failCondition: String,
    val heroName: String,
    val heroTitle: String,
    val audioThemeJson: String,
    val currentTurnIndex: Int,
    val status: String, // "ACTIVE", "VICTORY", "DEFEAT"
    val createdAtEpochMs: Long
)

@Entity(
    tableName = "turn_logs",
    foreignKeys = [
        ForeignKey(
            entity = WorldSessionEntity::class,
            parentColumns = ["id"],
            childColumns = ["sessionId"],
            onDelete = ForeignKey.CASCADE
        )
    ],
    indices = [Index("sessionId")]
)
data class TurnLogEntity(
    @PrimaryKey(autoGenerate = true) val turnId: Long = 0,
    val sessionId: String,
    val turnIndex: Int,
    val playerActionText: String,
    val narrationText: String,
    val statsSnapshotJson: String,
    val statDeltasJson: String,
    val spriteJson: String,
    val actionChipsJson: String,
    val audioCueJson: String,
    val timestampEpochMs: Long
)
```

---

## 7. MVI State Machine Architecture

### 7.1 State Flow Diagram
```
            ┌──────────────┐
            │   Idle /     │
            │ Genesis Form │
            └──────┬───────┘
                   │ Intent: StartGenesis(concept)
                   ▼
            ┌──────────────┐
            │ Initializing │ (Model Loading / GPU Warmup)
            └──────┬───────┘
                   │
                   ▼
            ┌──────────────┐
            │  Generating  │ (Genesis Pass ~1.8s)
            └──────┬───────┘
                   │
                   ▼
            ┌──────────────┐
     ┌─────►│  Turn Ready  │◄────────────────────┐
     │      └──────┬───────┘                     │
     │             │ Intent: ExecuteAction(text) │
     │             ▼                             │
     │      ┌──────────────┐                     │
     │      │ Turn Running │ (Unified Pass ~1.5s)│
     │      └──────┬───────┘                     │
     │             │                             │
     │      [Status Check]                       │
     │      ├── IN_PROGRESS ─────────────────────┘
     │      ├── VICTORY
     │      └── DEFEAT
     ▼             ▼
┌──────────┐ ┌───────────┐
│ Victory  │ │  Defeat   │
│ Summary  │ │  Summary  │
└──────────┘ └───────────┘
```

### 7.2 MVI Contracts for Adventure Screen
```kotlin
package com.pixelgenesis.feature.adventure

import com.pixelgenesis.core.audio.SfxType
import com.pixelgenesis.core.model.Stat
import com.pixelgenesis.core.model.Sprite16

sealed interface AdventureUiState {
    data object Loading : AdventureUiState
    data class Active(
        val turnIndex: Int,
        val worldTitle: String,
        val currentNarration: String,
        val stats: List<Stat>,
        val currentSprite: Sprite16,
        val actionChips: List<String>,
        val isGenerating: Boolean = false,
        val crtShaderEnabled: Boolean = true
    ) : AdventureUiState
    data class Finished(
        val isVictory: Boolean,
        val worldTitle: String,
        val turnsSurvived: Int,
        val finalStats: List<Stat>,
        val epilogue: String,
        val finalSprite: Sprite16
    ) : AdventureUiState
    data class Error(val message: String) : AdventureUiState
}

sealed interface AdventureIntent {
    data class ChooseActionChip(val text: String) : AdventureIntent
    data class SubmitCustomAction(val text: String) : AdventureIntent
    data object ToggleCrtShader : AdventureIntent
    data object ExportWorldCard : AdventureIntent
    data object RestartGame : AdventureIntent
}

sealed interface AdventureEffect {
    data class ShowToast(val message: String) : AdventureEffect
    data object TriggerHapticFeedback : AdventureEffect
    data class PlayProceduralSfx(val sfx: SfxType) : AdventureEffect
    data class ModulateAudio(val tension: Float, val tempoDelta: Int) : AdventureEffect
    data object PlayDialogueBlip : AdventureEffect
}
```

---

## 8. Performance, Thermal, Battery & Audio Guardrails

1. **Inference Thread Isolation:**
   - LLM generation runs strictly on `Dispatchers.Default` wrapped with coroutine cancellation handlers.
   - Screen off / background event immediately halts any ongoing generation to eliminate thermal accumulation.
2. **GPU Delegate Lifecycle:**
   - `LlmInference` is lazily created during genesis and closed during game exit or activity destruction.
3. **Canvas Recomposition Optimization:**
   - Sprite matrix parsing is decoupled from Canvas rendering. The Canvas only draws pre-computed `Color` objects cached inside a `State<Sprite16>`.
4. **Shader Refresh Throttling:**
   - Time-based AGSL uniform updates are locked to 30 FPS for scanline flicker/jitter rather than 120 FPS, reducing GPU power consumption by 75% during idle reading states.
5. **Audio Threading & Power Management:**
   - The mathematical synthesis loop runs on a high-priority dedicated coroutine context.
   - When the user leaves the app or turns off the screen, `AudioTrack` is paused and the synthesis coroutine yields, consuming 0% CPU in the background.
   - Buffer size of 2048 shorts (~46ms) avoids underruns without taxing mobile battery.

---

## 9. Implementation Milestones

| Phase | Milestone | Deliverables |
|---|---|---|
| **Phase 1** | Foundation & AI Integration | LiteRT/MediaPipe `.task` model loading, GPU delegate, baseline inference verification |
| **Phase 2** | Prompts & Resilient Parser | Genesis prompt contract, Turn prompt contract, error-tolerant JSON repair suite |
| **Phase 3** | Canvas & AGSL CRT Engine | 16x16 point renderer, color palette extractor, CRT scanline & bloom shader |
| **Phase 4** | Procedural 8-Bit Audio Engine | AudioTrack 44.1kHz PCM stream, 4-Ch chiptune synthesizer, sfxr generator, AudioDirector |
| **Phase 5** | Game Loop & MVI UI | Jetpack Compose adventure screen, typewriter speech blips, stat delta animations, chips |
| **Phase 6** | Persistence & World Cards | Room session logging, commemorative card composition, PNG export |

