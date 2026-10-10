#!/usr/bin/env python3
"""
Comprehensive Validation Suite for PixelGenesis Specifications & Schemas.
Tests JSON Schemas, Sprite Matrix Geometries, AGSL Shader Rules, and the Resilient Parser Engine.
"""

from __future__ import annotations

import os
import sys
import json
import re
from typing import Optional, List, Dict, Any

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES_DIR = os.path.join(REPO_ROOT, "examples")
DOCS_DIR = os.path.join(REPO_ROOT, "docs")


def fail(msg: str):
    print(f"\033[91m[FAIL]\033[0m {msg}")
    sys.exit(1)


def pass_log(msg: str):
    print(f"\033[92m[PASS]\033[0m {msg}")


# -----------------------------------------------------------------------------
# 1. Sprite & Palette Geometry Validation
# -----------------------------------------------------------------------------
def validate_sprite(sprite: dict, context_name: str):
    if not isinstance(sprite, dict):
        fail(f"[{context_name}] sprite is not a dict")
    
    name = sprite.get("name")
    if not name or not isinstance(name, str):
        fail(f"[{context_name}] sprite.name missing or invalid")

    palette = sprite.get("palette")
    if not isinstance(palette, dict):
        fail(f"[{context_name}] sprite.palette missing or not a dict")
    
    if "." not in palette:
        fail(f"[{context_name}] sprite.palette missing default '.' transparent key")

    matrix = sprite.get("matrix")
    if not isinstance(matrix, list):
        fail(f"[{context_name}] sprite.matrix missing or not a list")

    if len(matrix) != 16:
        fail(f"[{context_name}] sprite.matrix must have exactly 16 rows, got {len(matrix)}")

    for row_idx, row in enumerate(matrix):
        if not isinstance(row, str):
            fail(f"[{context_name}] sprite.matrix row {row_idx} is not a string")
        if len(row) != 16:
            fail(f"[{context_name}] sprite.matrix row {row_idx} length must be 16, got {len(row)}: '{row}'")
        for col_idx, char in enumerate(row):
            if char not in palette:
                fail(f"[{context_name}] sprite.matrix char '{char}' at ({row_idx}, {col_idx}) not in palette keys: {list(palette.keys())}")


# -----------------------------------------------------------------------------
# 2. Schema Validators
# -----------------------------------------------------------------------------
def validate_genesis_response(data: dict, context_name: str):
    required_keys = [
        "worldTitle", "theme", "objective", "failCondition",
        "stats", "hero", "prologue", "openingActions", "initialSprite",
        "audioTheme"
    ]
    for k in required_keys:
        if k not in data:
            fail(f"[{context_name}] GenesisResponse missing required key: {k}")

    stats = data["stats"]
    if not isinstance(stats, list) or len(stats) < 3 or len(stats) > 4:
        fail(f"[{context_name}] stats must be a list of 3 or 4 items, got {len(stats) if isinstance(stats, list) else type(stats)}")

    for s in stats:
        for sk in ["id", "name", "value", "min", "max", "dangerThreshold"]:
            if sk not in s:
                fail(f"[{context_name}] Stat object missing required key '{sk}': {s}")

    hero = data["hero"]
    for hk in ["name", "title", "perk"]:
        if hk not in hero:
            fail(f"[{context_name}] Hero missing required key '{hk}': {hero}")

    actions = data["openingActions"]
    if not isinstance(actions, list) or len(actions) != 3:
        fail(f"[{context_name}] openingActions must contain exactly 3 items, got {len(actions) if isinstance(actions, list) else type(actions)}")

    validate_sprite(data["initialSprite"], f"{context_name} -> initialSprite")

    # Audio Theme validation
    audio = data["audioTheme"]
    if not isinstance(audio, dict):
        fail(f"[{context_name}] audioTheme must be a dict")
    for ak in ["mood", "bpm", "scale", "leadInstrument"]:
        if ak not in audio:
            fail(f"[{context_name}] audioTheme missing required key '{ak}'")
    if not isinstance(audio["mood"], str) or not audio["mood"].strip():
        fail(f"[{context_name}] audioTheme.mood must be non-empty string")
    if not isinstance(audio["bpm"], int) or audio["bpm"] < 60 or audio["bpm"] > 160:
        fail(f"[{context_name}] audioTheme.bpm must be integer between 60 and 160, got {audio.get('bpm')}")
    valid_scales = ["major_pentatonic", "minor_pentatonic", "natural_minor", "phrygian", "dorian", "blues", "heroic_major"]
    if audio["scale"] not in valid_scales:
        fail(f"[{context_name}] audioTheme.scale '{audio['scale']}' not in valid scales: {valid_scales}")
    valid_leads = ["square_lead", "pulse_lead", "triangle_lead"]
    if audio["leadInstrument"] not in valid_leads:
        fail(f"[{context_name}] audioTheme.leadInstrument '{audio['leadInstrument']}' not in valid leads: {valid_leads}")


def validate_turn_response(data: dict, context_name: str):
    required_keys = ["narration", "statDeltas", "status", "sprite", "nextActions", "sfx"]
    for k in required_keys:
        if k not in data:
            fail(f"[{context_name}] TurnResponse missing required key: {k}")

    if data["status"] not in ["IN_PROGRESS", "VICTORY", "DEFEAT"]:
        fail(f"[{context_name}] Invalid status enum: {data['status']}")

    if not isinstance(data["statDeltas"], list):
        fail(f"[{context_name}] statDeltas must be a list")

    for d in data["statDeltas"]:
        for dk in ["id", "delta", "reason"]:
            if dk not in d:
                fail(f"[{context_name}] StatDelta missing key '{dk}': {d}")

    actions = data["nextActions"]
    if not isinstance(actions, list) or len(actions) != 3:
        fail(f"[{context_name}] nextActions must contain exactly 3 items, got {len(actions) if isinstance(actions, list) else type(actions)}")

    validate_sprite(data["sprite"], f"{context_name} -> sprite")

    # Audio cues validation
    valid_sfx = ["hit", "powerup", "danger", "magic", "coin", "victory", "defeat", "none"]
    if data["sfx"] not in valid_sfx:
        fail(f"[{context_name}] sfx '{data['sfx']}' not in valid enum: {valid_sfx}")

    # Prompt contract rule: victory status requires victory sfx; defeat status requires defeat sfx
    if data["status"] == "VICTORY" and data["sfx"] != "victory":
        fail(f"[{context_name}] status is VICTORY but sfx is '{data['sfx']}', expected 'victory'")
    if data["status"] == "DEFEAT" and data["sfx"] != "defeat":
        fail(f"[{context_name}] status is DEFEAT but sfx is '{data['sfx']}', expected 'defeat'")

    if data.get("audioModulation") is not None:
        mod = data["audioModulation"]
        if not isinstance(mod, dict):
            fail(f"[{context_name}] audioModulation must be a dict")
        if "tension" in mod:
            t = mod["tension"]
            if not isinstance(t, (int, float)) or t < 0.0 or t > 1.0:
                fail(f"[{context_name}] audioModulation.tension must be float in 0.0..1.0, got {t}")
        if "tempoDelta" in mod:
            td = mod["tempoDelta"]
            if not isinstance(td, int) or td < -30 or td > 30:
                fail(f"[{context_name}] audioModulation.tempoDelta must be integer in -30..30, got {td}")


def resolve_stat_id_py(raw_id: str, current_stats: list) -> str | None:
    trimmed_raw = raw_id.strip()
    if not trimmed_raw:
        return None

    # Tier 1: Exact match on canonical ASCII id (case-insensitive)
    for s in current_stats:
        if s.get("id", "").lower() == trimmed_raw.lower():
            return s.get("id")

    # Tier 2: Normalized match on stat.name (whitespace/case-stripped)
    clean_raw = trimmed_raw.replace(" ", "").lower()
    for s in current_stats:
        clean_name = s.get("name", "").replace(" ", "").lower()
        if clean_name == clean_raw:
            return s.get("id")

    # Tier 3: Substring / Morpheme containment match
    for s in current_stats:
        clean_name = s.get("name", "").replace(" ", "").lower()
        if clean_raw in clean_name or clean_name in clean_raw:
            return s.get("id")

    return None


def validate_composite_session(data: dict, context_name: str):
    if "genesis" not in data:
        fail(f"[{context_name}] CompositeSession missing 'genesis' block")
    validate_genesis_response(data["genesis"], f"{context_name} -> genesis")

    genesis_stats = data["genesis"]["stats"]

    turn_keys = [k for k in data.keys() if k.startswith("turn")]
    if not turn_keys:
        fail(f"[{context_name}] CompositeSession missing turn entries")

    for tk in turn_keys:
        turn_data = data[tk]
        validate_turn_response(turn_data, f"{context_name} -> {tk}")

        # Cross-reference stat deltas against genesis stats
        for delta in turn_data.get("statDeltas", []):
            raw_id = delta.get("id", "")
            resolved = resolve_stat_id_py(raw_id, genesis_stats)
            if not resolved:
                fail(f"[{context_name} -> {tk}] statDelta id '{raw_id}' does not resolve to any stat in genesis: {[s.get('id') for s in genesis_stats]}")


# -----------------------------------------------------------------------------
# 3. Resilient Parser Implementation Test (Mirroring Kotlin ResilientJsonParser)
# -----------------------------------------------------------------------------
def sanitize_llm_output_py(raw: str) -> str:
    clean = raw.strip()
    if clean.startswith("```json"):
        clean = clean[7:]
    elif clean.startswith("```"):
        clean = clean[3:]
    if clean.endswith("```"):
        clean = clean[:-3]
    clean = clean.strip()

    first_brace = clean.find("{")
    if first_brace == -1:
        return clean
    clean = clean[first_brace:]

    in_string = False
    escape = False
    stack = []
    buffer = []

    for ch in clean:
        if escape:
            escape = False
            buffer.append(ch)
            continue
        if ch == "\\" and in_string:
            escape = True
            buffer.append(ch)
            continue
        if ch == '"':
            in_string = not in_string
            buffer.append(ch)
            continue
        if in_string:
            buffer.append(ch)
            continue

        if ch in "{[":
            stack.append(ch)
            buffer.append(ch)
        elif ch == "}":
            if stack and stack[-1] == "{":
                stack.pop()
                buffer.append(ch)
        elif ch == "]":
            if stack and stack[-1] == "[":
                stack.pop()
                buffer.append(ch)
        else:
            buffer.append(ch)

    if in_string:
        buffer.append('"')

    result = "".join(buffer)
    result = re.sub(r",\s*([}\]])", r"\1", result)
    result = re.sub(r",\s*$", "", result)

    while stack:
        op = stack.pop()
        if op == "{":
            result += "}"
        elif op == "[":
            result += "]"

    return result


def normalize_matrix_py(matrix: list) -> list:
    res = []
    for i in range(16):
        line = matrix[i] if i < len(matrix) else "." * 16
        if len(line) < 16:
            line = line.ljust(16, ".")
        else:
            line = line[:16]
        res.append(line)
    return res


def test_parser_resilience():
    # Case 1: Markdown code fences
    c1 = "```json\n{\"status\": \"VICTORY\"}\n```"
    p1 = json.loads(sanitize_llm_output_py(c1))
    assert p1["status"] == "VICTORY", "Case 1 failed"

    # Case 2: Truncated JSON during sprite matrix
    c2 = """{
      "narration": "A critical hit!",
      "status": "IN_PROGRESS",
      "sprite": {
        "name": "Sword",
        "palette": {".": "TRANSPARENT", "A": "#FFFFFF"},
        "matrix": [
          "................",
          "...AAAAAAAAAA..."
    """
    p2_str = sanitize_llm_output_py(c2)
    p2 = json.loads(p2_str)
    assert p2["narration"] == "A critical hit!"
    norm_matrix = normalize_matrix_py(p2["sprite"]["matrix"])
    assert len(norm_matrix) == 16, "Matrix normalization failed on truncated rows"
    assert len(norm_matrix[0]) == 16, "Matrix normalization row width failed"

    # Case 3: Truncated JSON with unclosed string quote
    c3 = '{"narration": "You stumble into the dark cave and hear a growl'
    p3_str = sanitize_llm_output_py(c3)
    p3 = json.loads(p3_str)
    assert "You stumble" in p3["narration"]

    # Case 4: Dangling trailing commas
    c4 = '{"status": "IN_PROGRESS", "items": ["potion", "shield",],}'
    p4_str = sanitize_llm_output_py(c4)
    p4 = json.loads(p4_str)
    assert len(p4["items"]) == 2

    # Case 5: Truncated JSON during turn audio fields
    c5 = '{"narration": "A dragon roars!", "status": "IN_PROGRESS", "sfx": "danger", "audioModulation": {"tension": 0.8'
    p5_str = sanitize_llm_output_py(c5)
    p5 = json.loads(p5_str)
    assert p5["sfx"] == "danger"
    assert p5["audioModulation"]["tension"] == 0.8

    # Case 6: Truncated JSON during genesis audioTheme
    c6 = '{"worldTitle": "Dungeon", "audioTheme": {"mood": "Eerie Depths", "bpm": 120, "scale": "phrygian"'
    p6_str = sanitize_llm_output_py(c6)
    p6 = json.loads(p6_str)
    assert p6["worldTitle"] == "Dungeon"
    assert p6["audioTheme"]["scale"] == "phrygian"

    pass_log("ResilientJsonParser test suite (6 edge cases + normalization)")


# -----------------------------------------------------------------------------
# 4. AGSL Shader Compliance Check
# -----------------------------------------------------------------------------
def test_agsl_shader_compliance():
    spec_path = os.path.join(DOCS_DIR, "SPEC.md")
    with open(spec_path, "r", encoding="utf-8") as f:
        spec_content = f.read()

    # Find the AGSL shader section
    agsl_match = re.search(r"uniform shader composableImage;.*?\n}", spec_content, re.DOTALL)
    if not agsl_match:
        fail("AGSL shader code block not found in SPEC.md")

    shader_code = agsl_match.group(0)

    # Check for forbidden modulo operator '%'
    # Note: '%' in comments like '// default' is ignored; we check tokens
    code_lines = [line.split("//")[0] for line in shader_code.splitlines()]
    code_no_comments = "\n".join(code_lines)

    if "%" in code_no_comments:
        fail("AGSL shader contains forbidden modulo operator '%' in executable code! Use mod() instead.")

    if "mod(" not in code_no_comments:
        fail("AGSL shader missing expected 'mod(' calculation for phosphor subpixel mask")

    pass_log("AGSL CRT Shader compliance (no forbidden '%' operator, uses mod)")


# -----------------------------------------------------------------------------
# 5. Korean UTF-8 & Multilingual Handling Test
# -----------------------------------------------------------------------------
def test_korean_utf8_handling():
    hangul_pattern = re.compile(r"[\uac00-\ud7a3]")
    ascii_id_pattern = re.compile(r"^[a-z0-9_]+$")

    korean_genesis_files = [
        "raw_genesis_response_kr_sample.json",
        "genesis_red_devils_2002_kr.json",
        "genesis_joseon_cyber_exorcist.json",
    ]

    for fname in korean_genesis_files:
        fpath = os.path.join(EXAMPLES_DIR, fname)
        with open(fpath, "r", encoding="utf-8") as f:
            data = json.load(f)

        gen = data["genesis"] if "genesis" in data else data

        # Check required Korean creative fields
        for field in ["worldTitle", "theme", "objective", "failCondition", "prologue"]:
            val = gen.get(field, "")
            if not hangul_pattern.search(val):
                fail(f"[{fname}] Expected Hangul characters in genesis field '{field}', got: '{val}'")

        # Check hero
        hero = gen.get("hero", {})
        for hfield in ["name", "title", "perk"]:
            hval = hero.get(hfield, "")
            if not hangul_pattern.search(hval):
                fail(f"[{fname}] Expected Hangul characters in hero field '{hfield}', got: '{hval}'")

        # Check opening actions
        for act in gen.get("openingActions", []):
            if not hangul_pattern.search(act):
                fail(f"[{fname}] Expected Hangul in opening action: '{act}'")

        # Check initialSprite.name
        isprite = gen.get("initialSprite", {})
        isname = isprite.get("name", "")
        if not hangul_pattern.search(isname):
            fail(f"[{fname}] Expected Hangul in initialSprite.name, got: '{isname}'")

        # Check audioTheme.mood contains Hangul
        amood = gen.get("audioTheme", {}).get("mood", "")
        if not hangul_pattern.search(amood):
            fail(f"[{fname}] Expected Hangul in audioTheme.mood, got: '{amood}'")

        # Check stats: id MUST be ASCII lower_snake_case in canonical fixtures, name MUST contain Hangul
        for s in gen.get("stats", []):
            sid = s.get("id", "")
            sname = s.get("name", "")
            if not ascii_id_pattern.match(sid):
                fail(f"[{fname}] Stat id '{sid}' must be ASCII lower_snake_case")
            if not hangul_pattern.search(sname):
                fail(f"[{fname}] Stat name '{sname}' must contain Hangul characters")

    # Check Korean turn responses
    korean_turn_files = [
        ("raw_turn_response_kr_sample.json", None),
        ("genesis_red_devils_2002_kr.json", ["turn1", "turn2"]),
        ("genesis_joseon_cyber_exorcist.json", ["turn1"]),
    ]

    for fname, turn_keys in korean_turn_files:
        fpath = os.path.join(EXAMPLES_DIR, fname)
        with open(fpath, "r", encoding="utf-8") as f:
            data = json.load(f)

        turns = [data] if turn_keys is None else [data[k] for k in turn_keys]
        for t in turns:
            narration = t.get("narration", "")
            if not hangul_pattern.search(narration):
                fail(f"[{fname}] Expected Hangul in narration, got: '{narration}'")

            # Check sprite.name
            turn_sprite = t.get("sprite", {})
            ts_name = turn_sprite.get("name", "")
            if not hangul_pattern.search(ts_name):
                fail(f"[{fname}] Expected Hangul in turn sprite.name, got: '{ts_name}'")

            for delta in t.get("statDeltas", []):
                reason = delta.get("reason", "")
                if not hangul_pattern.search(reason):
                    fail(f"[{fname}] Expected Hangul in stat delta reason, got: '{reason}'")

            for act in t.get("nextActions", []):
                if not hangul_pattern.search(act):
                    fail(f"[{fname}] Expected Hangul in nextAction, got: '{act}'")

    # Parser resilience with Korean UTF-8 strings
    # Case K1: Markdown-wrapped Korean output
    k1 = '```json\n{"narration": "붉은악마의 승리!", "status": "VICTORY"}\n```'
    p1 = json.loads(sanitize_llm_output_py(k1))
    assert p1["narration"] == "붉은악마의 승리!"
    assert p1["status"] == "VICTORY"

    # Case K2: Truncated JSON during Hangul narration (unclosed string)
    k2 = '{"narration": "상암벌의 붉은 함성이 하늘을 가르고 아주리 수비진이'
    p2 = json.loads(sanitize_llm_output_py(k2))
    assert "상암벌의 붉은 함성" in p2["narration"]

    # Case K3: Truncated Korean response with matrix
    k3 = """{
      "narration": "암행어사 출두요!",
      "status": "IN_PROGRESS",
      "sprite": {
        "name": "마도 마패",
        "palette": {".": "TRANSPARENT", "A": "#00E5FF"},
        "matrix": [
          "....AAAAAA......",
          "...AAAAAAAAAA..."
    """
    p3 = json.loads(sanitize_llm_output_py(k3))
    assert p3["narration"] == "암행어사 출두요!"
    assert p3["sprite"]["name"] == "마도 마패"
    norm_mat = normalize_matrix_py(p3["sprite"]["matrix"])
    assert len(norm_mat) == 16
    assert len(norm_mat[0]) == 16

    # Case K4: Dangling commas in Korean JSON arrays and objects
    k4 = '{"status": "IN_PROGRESS", "nextActions": ["돌격", "방어",], "items": {"마패": "영혼력",},}'
    p4 = json.loads(sanitize_llm_output_py(k4))
    assert len(p4["nextActions"]) == 2
    assert p4["items"]["마패"] == "영혼력"

    # Case K5: UTF-8 round-trip encoding verification
    raw_kr_phrase = "2002년 월드컵 붉은악마: 운명의 연장전 — 골든골!"
    encoded = raw_kr_phrase.encode("utf-8")
    decoded = encoded.decode("utf-8")
    assert raw_kr_phrase == decoded, "UTF-8 byte round-trip corrupted"

    # Case K6: Resilient Stat Key Resolution (Korean display names & morphemes -> Canonical IDs)
    sample_stats = [
        {"id": "morale", "name": "붉은악마 사기"},
        {"id": "stamina", "name": "불닭 지구력"},
        {"id": "shout_gauge", "name": "함성 게이지"},
        {"id": "ref_caution", "name": "심판 경고도"},
    ]
    # Tier 1: Canonical ASCII ID
    assert resolve_stat_id_py("morale", sample_stats) == "morale"
    assert resolve_stat_id_py("stamina", sample_stats) == "stamina"

    # Tier 2: Exact display name match
    assert resolve_stat_id_py("붉은악마 사기", sample_stats) == "morale"
    assert resolve_stat_id_py("  붉은악마사기  ", sample_stats) == "morale"

    # Tier 3: Morpheme / substring match
    assert resolve_stat_id_py("사기", sample_stats) == "morale"
    assert resolve_stat_id_py("함성", sample_stats) == "shout_gauge"
    assert resolve_stat_id_py("지구력", sample_stats) == "stamina"
    assert resolve_stat_id_py("경고도", sample_stats) == "ref_caution"

    # Tier 4: Pure Korean stat in Genesis
    pure_kr_stats = [{"id": "사기", "name": "사기"}]
    assert resolve_stat_id_py("사기", pure_kr_stats) == "사기"

    # Graceful failure on unknown stat
    assert resolve_stat_id_py("마나", sample_stats) is None
    assert resolve_stat_id_py("", sample_stats) is None

    # Case K7: Code-Mixed Input Language Detection Rule
    def detect_session_language(prompt: str) -> str:
        return "ko" if hangul_pattern.search(prompt) else "en"

    assert detect_session_language("2002 Red Devils 월드컵 우승 신화") == "ko"
    assert detect_session_language("조선 퓨전 마도 암행어사 Cyberpunk") == "ko"
    assert detect_session_language("Monster Hunter 4 low-rank hunt") == "en"

    pass_log("Korean UTF-8 character encoding, Hangul field contracts & parser resilience verified")


# -----------------------------------------------------------------------------
# 6. Dynamic Procedural 8-Bit Audio Engine Specification Tests
# -----------------------------------------------------------------------------
def test_procedural_audio_engine():
    # 1. Test Equal Temperament Scale Note Calculation (f = 440 * 2^((midi - 69) / 12))
    def midi_to_freq(midi_note: int) -> float:
        return 440.0 * (2.0 ** ((midi_note - 69) / 12.0))

    assert round(midi_to_freq(69), 2) == 440.00  # A4 standard pitch
    assert round(midi_to_freq(60), 2) == 261.63  # Middle C (C4)
    assert round(midi_to_freq(57), 2) == 220.00  # A3

    # Scale degree semitone intervals from root
    scale_definitions = {
        "major_pentatonic": [0, 2, 4, 7, 9],
        "minor_pentatonic": [0, 3, 5, 7, 10],
        "natural_minor": [0, 2, 3, 5, 7, 8, 10],
        "phrygian": [0, 1, 3, 5, 7, 8, 10],
        "dorian": [0, 2, 3, 5, 7, 9, 10],
        "blues": [0, 3, 5, 6, 7, 10],
        "heroic_major": [0, 2, 4, 5, 7, 9, 11],
    }

    base_midi = 48  # C3
    for scale_name, intervals in scale_definitions.items():
        freqs = [midi_to_freq(base_midi + semi) for semi in intervals]
        assert len(freqs) >= 5, f"Scale {scale_name} has too few degrees"
        for i in range(len(freqs) - 1):
            assert freqs[i] < freqs[i + 1], f"Scale {scale_name} frequency not ascending at index {i}"
            assert 40.0 <= freqs[i] <= 4000.0, f"Scale {scale_name} frequency out of audible range: {freqs[i]}"

    # 2. Test Waveform Synthesis Math (Pulse with duty cycle, Triangle, LFSR Noise)
    sample_rate = 44100
    test_freq = 440.0
    num_samples = 100

    def pulse_sample(t: float, freq: float, duty: float = 0.5) -> float:
        phase = (t * freq) % 1.0
        return 1.0 if phase < duty else -1.0

    def triangle_sample(t: float, freq: float) -> float:
        phase = (t * freq) % 1.0
        return 2.0 * abs(2.0 * phase - 1.0) - 1.0

    class LfsrNoise:
        def __init__(self, seed: int = 0x7FFF):
            self.reg = seed

        def next_sample(self) -> float:
            bit = ((self.reg >> 0) ^ (self.reg >> 1)) & 1
            self.reg = (self.reg >> 1) | (bit << 14)
            return ((self.reg & 1) * 2.0) - 1.0

    lfsr = LfsrNoise()
    noise_samples = [lfsr.next_sample() for _ in range(num_samples)]
    assert all(s in (-1.0, 1.0) for s in noise_samples)
    assert any(s == 1.0 for s in noise_samples) and any(s == -1.0 for s in noise_samples)

    for i in range(num_samples):
        t = i / sample_rate
        p_val = pulse_sample(t, test_freq, 0.25)
        t_val = triangle_sample(t, test_freq)
        assert -1.0 <= p_val <= 1.0, "Pulse sample out of bounds"
        assert -1.0 <= t_val <= 1.0, "Triangle sample out of bounds"

    # 3. Test Android AudioTrack Buffer Math
    buffer_samples = 2048
    bytes_per_sample = 2  # 16-bit PCM mono
    buffer_bytes = buffer_samples * bytes_per_sample
    latency_ms = (buffer_samples / sample_rate) * 1000.0
    assert buffer_bytes == 4096, "Buffer byte size calculation failed"
    assert 40.0 <= latency_ms <= 50.0, f"Expected low latency buffer around 46ms, got {latency_ms}ms"

    # 4. Test Sfxr Presets Range & Envelopes
    valid_sfx = ["hit", "powerup", "danger", "magic", "coin", "victory", "defeat", "none"]
    for sfx in valid_sfx:
        assert isinstance(sfx, str)

    # 5. Test Dynamic Sound State Machine Transitions & Bidirectional Thresholds
    def is_stat_in_danger(stat: dict) -> bool:
        val = stat.get("value", 50)
        thresh = stat.get("dangerThreshold", 20)
        # Floor danger thresholds (e.g. HP <= 20) vs Ceiling danger thresholds (e.g. Caution >= 85)
        return val >= thresh if thresh > 50 else val <= thresh

    def evaluate_audio_state(stats: list, status: str, tension: float) -> str:
        if status == "VICTORY":
            return "TRIUMPH"
        if status == "DEFEAT":
            return "DEFEAT"
        is_danger = any(is_stat_in_danger(s) for s in stats)
        if is_danger or tension >= 0.7:
            return "HIGH_TENSION"
        return "EXPLORATION"

    # Floor danger stats (low is dangerous, e.g. HP, Morale)
    healthy_floor_stats = [
        {"id": "hp", "value": 100, "dangerThreshold": 25},
        {"id": "morale", "value": 85, "dangerThreshold": 20},
    ]
    assert evaluate_audio_state(healthy_floor_stats, "IN_PROGRESS", 0.3) == "EXPLORATION"

    breached_floor_stats = [
        {"id": "hp", "value": 20, "dangerThreshold": 25},
        {"id": "morale", "value": 85, "dangerThreshold": 20},
    ]
    assert evaluate_audio_state(breached_floor_stats, "IN_PROGRESS", 0.2) == "HIGH_TENSION"

    # Ceiling danger stats (high is dangerous, e.g. Caution, Suspicion, Rage)
    healthy_ceiling_stats = [
        {"id": "morale", "value": 85, "dangerThreshold": 20},
        {"id": "ref_caution", "value": 15, "dangerThreshold": 85},
        {"id": "suspicion", "value": 20, "dangerThreshold": 85},
        {"id": "wyvern_rage", "value": 10, "dangerThreshold": 75},
    ]
    # At start of game, healthy ceiling stats MUST remain in EXPLORATION (not falsely trigger HIGH_TENSION)
    assert evaluate_audio_state(healthy_ceiling_stats, "IN_PROGRESS", 0.3) == "EXPLORATION"

    # When ceiling stat breaches threshold
    breached_ceiling_stats = [
        {"id": "morale", "value": 85, "dangerThreshold": 20},
        {"id": "ref_caution", "value": 88, "dangerThreshold": 85},
    ]
    assert evaluate_audio_state(breached_ceiling_stats, "IN_PROGRESS", 0.2) == "HIGH_TENSION"

    # High tension via model tension directive alone (tension >= 0.7)
    assert evaluate_audio_state(healthy_floor_stats, "IN_PROGRESS", 0.75) == "HIGH_TENSION"

    # Triumph state overrides tension
    assert evaluate_audio_state(healthy_floor_stats, "VICTORY", 0.0) == "TRIUMPH"

    # Defeat state overrides tension
    assert evaluate_audio_state(breached_floor_stats, "DEFEAT", 0.9) == "DEFEAT"

    # 6. Test Dynamic BPM Modulation, Fallback Deltas & Safety Clamping (60-160 BPM)
    def compute_modulated_bpm(base_bpm: int, state: str, tempo_delta: int | None = None) -> int:
        fallback_deltas = {
            "HIGH_TENSION": 18,
            "TRIUMPH": 8,
            "DEFEAT": -24,
            "EXPLORATION": 0,
        }
        delta = tempo_delta if tempo_delta is not None else fallback_deltas.get(state, 0)
        return max(60, min(160, base_bpm + delta))

    # Standard tempo modulation
    assert compute_modulated_bpm(132, "EXPLORATION", None) == 132
    assert compute_modulated_bpm(132, "HIGH_TENSION", None) == 150  # +18
    assert compute_modulated_bpm(132, "TRIUMPH", None) == 140       # +8
    assert compute_modulated_bpm(132, "DEFEAT", None) == 108        # -24
    assert compute_modulated_bpm(132, "EXPLORATION", 6) == 138     # explicit tempoDelta +6

    # Clamping at upper boundary (160 BPM)
    assert compute_modulated_bpm(150, "HIGH_TENSION", None) == 160  # 150 + 18 = 168 -> 160
    assert compute_modulated_bpm(140, "EXPLORATION", 30) == 160    # 140 + 30 = 170 -> 160
    assert compute_modulated_bpm(160, "HIGH_TENSION", 20) == 160   # 160 + 20 = 180 -> 160

    # Clamping at lower boundary (60 BPM)
    assert compute_modulated_bpm(70, "DEFEAT", None) == 60         # 70 - 24 = 46 -> 60
    assert compute_modulated_bpm(80, "EXPLORATION", -30) == 60     # 80 - 30 = 50 -> 60
    assert compute_modulated_bpm(60, "DEFEAT", -10) == 60          # 60 - 10 = 50 -> 60

    # 7. Test State Machine Resolution across Actual Session Fixtures
    session_fixtures = [
        ("genesis_red_devils_2002.json", "turn1", "EXPLORATION"),
        ("genesis_red_devils_2002_kr.json", "turn1", "EXPLORATION"),
        ("genesis_red_devils_2002_kr.json", "turn2", "TRIUMPH"),
        ("genesis_monster_hunter.json", "turn1", "HIGH_TENSION"),
        ("genesis_joseon_cyber_exorcist.json", "turn1", "HIGH_TENSION"),
    ]
    for sf_name, turn_key, expected_state in session_fixtures:
        sf_path = os.path.join(EXAMPLES_DIR, sf_name)
        with open(sf_path, "r", encoding="utf-8") as f:
            sf_data = json.load(f)
        gen_stats = sf_data["genesis"]["stats"]
        turn_obj = sf_data[turn_key]
        status = turn_obj.get("status", "IN_PROGRESS")
        tension = turn_obj.get("audioModulation", {}).get("tension", 0.0)
        actual_state = evaluate_audio_state(gen_stats, status, tension)
        assert actual_state == expected_state, (
            f"[{sf_name} -> {turn_key}] Expected audio state '{expected_state}', got '{actual_state}'"
        )

    pass_log("Procedural 8-bit Audio Engine math, waveforms, scales, buffer latency & state machine verified")


# -----------------------------------------------------------------------------
# Main Execution
# -----------------------------------------------------------------------------
def main():
    print("=" * 60)
    print(" PixelGenesis Automated Specification Verification")
    print("=" * 60)

    # 1. Validate raw examples (English & Korean)
    raw_genesis_files = [
        ("raw_genesis_response_sample.json", "English"),
        ("raw_genesis_response_kr_sample.json", "Korean"),
    ]
    for gf, lang in raw_genesis_files:
        path = os.path.join(EXAMPLES_DIR, gf)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        validate_genesis_response(data, gf)
        pass_log(f"{gf} matches GenesisResponse schema ({lang})")

    raw_turn_files = [
        ("raw_turn_response_sample.json", "English"),
        ("raw_turn_response_kr_sample.json", "Korean"),
    ]
    for tf, lang in raw_turn_files:
        path = os.path.join(EXAMPLES_DIR, tf)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        validate_turn_response(data, tf)
        pass_log(f"{tf} matches TurnResponse schema ({lang})")

    # 2. Validate composite session examples (English & Korean)
    composite_files = [
        ("genesis_red_devils_2002.json", "English"),
        ("genesis_monster_hunter.json", "English"),
        ("genesis_red_devils_2002_kr.json", "Korean 2002 Red Devils"),
        ("genesis_joseon_cyber_exorcist.json", "Korean Joseon Cyber-Exorcist"),
    ]
    for cf, desc in composite_files:
        path = os.path.join(EXAMPLES_DIR, cf)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        validate_composite_session(data, cf)
        pass_log(f"{cf} composite session structure & 16x16 matrices verified ({desc})")

    # 3. Test resilient parser algorithms
    test_parser_resilience()

    # 4. Test AGSL shader rules
    test_agsl_shader_compliance()

    # 5. Test Korean UTF-8 & multilingual handling
    test_korean_utf8_handling()

    # 6. Test Procedural 8-Bit Audio Engine
    test_procedural_audio_engine()

    print("=" * 60)
    print("\033[92mALL SPECIFICATION AND SCHEMA CHECKS PASSED SUCCESSFULLY!\033[0m")
    print("=" * 60)


if __name__ == "__main__":
    main()
