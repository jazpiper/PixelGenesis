#!/usr/bin/env python3
"""
Comprehensive Validation Suite for PixelGenesis Specifications & Schemas.
Tests JSON Schemas, Sprite Matrix Geometries, AGSL Shader Rules, and the Resilient Parser Engine.
"""

import os
import sys
import json
import re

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
        "stats", "hero", "prologue", "openingActions", "initialSprite"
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


def validate_turn_response(data: dict, context_name: str):
    required_keys = ["narration", "statDeltas", "status", "sprite", "nextActions"]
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


def validate_composite_session(data: dict, context_name: str):
    if "genesis" not in data:
        fail(f"[{context_name}] CompositeSession missing 'genesis' block")
    validate_genesis_response(data["genesis"], f"{context_name} -> genesis")

    turn_keys = [k for k in data.keys() if k.startswith("turn")]
    if not turn_keys:
        fail(f"[{context_name}] CompositeSession missing turn entries")

    for tk in turn_keys:
        turn_data = data[tk]
        validate_turn_response(turn_data, f"{context_name} -> {tk}")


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

    pass_log("ResilientJsonParser test suite (4 edge cases + normalization)")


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
# Main Execution
# -----------------------------------------------------------------------------
def main():
    print("=" * 60)
    print(" PixelGenesis Automated Specification Verification")
    print("=" * 60)

    # 1. Validate raw examples
    raw_genesis_path = os.path.join(EXAMPLES_DIR, "raw_genesis_response_sample.json")
    with open(raw_genesis_path) as f:
        data = json.load(f)
    validate_genesis_response(data, "raw_genesis_response_sample.json")
    pass_log("raw_genesis_response_sample.json matches GenesisResponse schema")

    raw_turn_path = os.path.join(EXAMPLES_DIR, "raw_turn_response_sample.json")
    with open(raw_turn_path) as f:
        data = json.load(f)
    validate_turn_response(data, "raw_turn_response_sample.json")
    pass_log("raw_turn_response_sample.json matches TurnResponse schema")

    # 2. Validate composite session examples
    composite_files = ["genesis_red_devils_2002.json", "genesis_monster_hunter.json"]
    for cf in composite_files:
        path = os.path.join(EXAMPLES_DIR, cf)
        with open(path) as f:
            data = json.load(f)
        validate_composite_session(data, cf)
        pass_log(f"{cf} composite session structure & 16x16 matrices verified")

    # 3. Test resilient parser algorithms
    test_parser_resilience()

    # 4. Test AGSL shader rules
    test_agsl_shader_compliance()

    print("=" * 60)
    print("\033[92mALL SPECIFICATION AND SCHEMA CHECKS PASSED SUCCESSFULLY!\033[0m")
    print("=" * 60)


if __name__ == "__main__":
    main()
