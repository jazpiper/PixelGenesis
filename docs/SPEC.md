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
┌────────────────────────────────────────────────────────────────────────┐
│                                :core                                   │
│  ┌───────────────────┐  ┌───────────────────┐  ┌────────────────────┐  │
│  │     :core:ai      │  │  :core:renderer   │  │   :core:database   │  │
│  │ - LlmInference    │  │ - Compose Canvas  │  │ - Room SQLite      │  │
│  │ - Prompt Engine   │  │ - AGSL CRT Shader │  │ - Session & Turns  │  │
│  │ - Resilient Parser│  │ - PNG Exporter    │  │ - World Card Store │  │
│  └───────────────────┘  └───────────────────┘  └────────────────────┘  │
│  ┌──────────────────────────────────────────────────────────────────┐  │
│  │                          :core:model                             │  │
│  │         WorldConfig, Stat, TurnResult, Sprite16, ActionChip      │  │
│  └──────────────────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────────────────┘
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
  "required": ["worldTitle", "theme", "objective", "failCondition", "stats", "hero", "prologue", "openingActions", "initialSprite"],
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
    "initialSprite": { "$ref": "#/definitions/Sprite16" }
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
  "required": ["narration", "statDeltas", "status", "sprite", "nextActions"],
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
    }
  }
}
```

#### 3. Multilingual UTF-8 Character Encoding & Contract Rules
To ensure seamless dynamic language switching between Korean and English:
- **Creative / Player-Facing Text Fields (UTF-8 Unicode):**
  - `worldTitle`, `theme`, `objective`, `failCondition`, `hero.name`, `hero.title`, `hero.perk`, `prologue`, `openingActions`, `narration`, `statDeltas[].reason`, `nextActions`, `sprite.name`
  - Fully support full UTF-8 Unicode including Hangul syllables (`U+AC00..U+D7A3`), punctuation, and Latin scripts.
- **Engine / System Identifiers & Resilient Stat Key Binding:**
  - `stat.id`: The system prompt instructs Gemma 4 to emit canonical ASCII `lower_snake_case` (e.g. `morale`, `stamina`, `shout_gauge`, `sync_rate`, `ref_caution`). However, to guard against 2B SLM temperature variance where the model might emit a Korean stat display name or keyword in `statDeltas[].id`, the client-side `ResilientJsonParser.resolveStatId` provides deterministic multi-tier resolution (direct ID match -> exact display name match -> morpheme/substring match).
  - `status`: Fixed ASCII enum (`"IN_PROGRESS"`, `"VICTORY"`, `"DEFEAT"`).
  - `sprite.palette`: Keys are single ASCII chars (`"."` for transparent, `"A"`..`"H"`).
  - `sprite.matrix`: List of 16 strings, each exactly 16 ASCII palette characters.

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

## 5. Data Models & Room Persistence (`:core:database`)

### 5.1 Room Database Entities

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
    val timestampEpochMs: Long
)
```

---

## 6. MVI State Machine Architecture

### 6.1 State Flow Diagram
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

### 6.2 MVI Contracts for Adventure Screen
```kotlin
package com.pixelgenesis.feature.adventure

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
    data object PlayStatChime : AdventureEffect
}
```

---

## 7. Performance, Thermal & Battery Guardrails

1. **Inference Thread Isolation:**
   - LLM generation runs strictly on `Dispatchers.Default` wrapped with coroutine cancellation handlers.
   - Screen off / background event immediately halts any ongoing generation to eliminate thermal accumulation.
2. **GPU Delegate Lifecycle:**
   - `LlmInference` is lazily created during genesis and closed during game exit or activity destruction.
3. **Canvas Recomposition Optimization:**
   - Sprite matrix parsing is decoupled from Canvas rendering. The Canvas only draws pre-computed `Color` objects cached inside a `State<Sprite16>`.
4. **Shader Refresh Throttling:**
   - Time-based AGSL uniform updates are locked to 30 FPS for scanline flicker/jitter rather than 120 FPS, reducing GPU power consumption by 75% during idle reading states.

---

## 8. Implementation Milestones

| Phase | Milestone | Deliverables |
|---|---|---|
| **Phase 1** | Foundation & AI Integration | LiteRT/MediaPipe `.task` model loading, GPU delegate, baseline inference verification |
| **Phase 2** | Prompts & Resilient Parser | Genesis prompt contract, Turn prompt contract, error-tolerant JSON repair suite |
| **Phase 3** | Canvas & AGSL CRT Engine | 16x16 point renderer, color palette extractor, CRT scanline & bloom shader |
| **Phase 4** | Game Loop & MVI UI | Jetpack Compose adventure screen, typewriter effect, stat delta animations, chips |
| **Phase 5** | Persistence & World Cards | Room session logging, commemorative card composition, PNG export |
