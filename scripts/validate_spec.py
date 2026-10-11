#!/usr/bin/env python3
"""
PixelGenesis v2 specification validator.

Covers (v2 design brief):
  - Model output schemas: GenesisResponse, TurnResponse, ChapterTransitionResponse,
    EpilogueResponse, ActionChip, Sprite v2 (left half 16x8) incl. fixed field order.
  - Reference Adjudication Engine (pure functions, deterministic) + unit tests and a
    composite-replay check that recomputes every recorded engine block.
  - Sprite pipeline: normalize -> mirror -> quality scorer -> SilhouetteLibrary fallback.
  - Resilient parser: string-aware sanitizer with truncation rewind, streaming narration
    prefix extraction, resolveStatId with ambiguity -> None.
  - AGSL '%' compliance (tolerant), Korean UTF-8 contracts, audio math + chord tables.
"""

from __future__ import annotations

import glob
import json
import math
import os
import re
import sys
from fractions import Fraction
from typing import Any, Optional

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLES_DIR = os.path.join(REPO_ROOT, "examples")
DOCS_DIR = os.path.join(REPO_ROOT, "docs")


def fail(msg: str):
    print(f"\033[91m[FAIL]\033[0m {msg}")
    sys.exit(1)


def pass_log(msg: str):
    print(f"\033[92m[PASS]\033[0m {msg}")


def warn_log(msg: str):
    print(f"\033[93m[WARN]\033[0m {msg}")


def check(cond: bool, msg: str):
    # Explicit check instead of `assert` so `python -O` cannot disable validation.
    if not cond:
        fail(msg)


# -----------------------------------------------------------------------------
# 0. Constants (brief §C, §D)
# -----------------------------------------------------------------------------
ARCHETYPES = [
    "hero", "warrior", "mage", "rogue", "beast", "dragon", "slime", "undead",
    "robot", "spirit", "monster", "crowd", "building", "castle", "tower", "nature",
    "weapon", "potion", "treasure", "ball", "emblem", "vehicle", "effect_fire", "effect_magic",
]
SCALES = ["major_pentatonic", "minor_pentatonic", "natural_minor", "phrygian", "dorian", "blues", "heroic_major"]
LEADS = ["square_lead", "pulse_lead", "triangle_lead"]
MODEL_SFX = ["hit", "powerup", "danger", "magic", "coin", "none"]
ENGINE_ONLY_SFX = ["victory", "defeat"]
APPROACHES = ["BOLD", "TACTICAL", "CREATIVE"]
RISKS = ["LOW", "MEDIUM", "HIGH"]
OUTCOMES = ["CRITICAL", "SUCCESS", "PARTIAL", "FAIL"]
STATUSES = ["IN_PROGRESS", "CHAPTER_CLEAR", "VICTORY", "DEFEAT"]
PALETTE_KEYS = "ABCDEF"

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
STAT_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
HANGUL_RE = re.compile(r"[\uac00-\ud7a3]")

GENESIS_ORDER = ["worldTitle", "theme", "objective", "failCondition", "stats", "hero", "chapters",
                 "prologue", "openingActions", "audioTheme", "initialSprite"]
STAT_ORDER = ["id", "name", "value", "failAt", "dangerThreshold"]
HERO_ORDER = ["name", "title", "perk", "perkStatId"]
CHAPTER_ORDER = ["title", "goal"]
CHIP_ORDER = ["text", "approach", "statId", "risk"]
AUDIO_THEME_ORDER = ["mood", "bpm", "scale", "leadInstrument"]
TURN_ORDER = ["narration", "milestone", "sideEffect", "nextActions", "sfx", "audioModulation", "sprite"]
SIDE_EFFECT_ORDER = ["id", "delta", "reason"]
TRANSITION_ORDER = ["chapterSummary", "nextChapterIntro", "nextActions", "sfx", "sprite"]
EPILOGUE_ORDER = ["epilogue", "epithet"]
SPRITE_ORDER = ["name", "archetype", "palette", "half"]
COMPOSITE_ORDER = ["genesis", "rngSeed", "chapters", "turns", "transitions"]
TURN_RECORD_ORDER = ["turnIndex", "chapterIndex", "chapterTurn", "playerAction", "engine", "response"]
PLAYER_ACTION_ORDER = ["text", "approach", "statId", "risk", "isFreeText"]
ENGINE_ORDER = ["roll", "modifier", "dc", "outcome", "fumble", "statDeltas", "progressDelta",
                "chapterProgress", "crisis", "status"]

# Placeholder sprite used in turn-prompt format examples (brief §E: no complete example art).
PROMPT_EXAMPLE_HALVES = [["........"] * 16]


# -----------------------------------------------------------------------------
# 1. Generic helpers
# -----------------------------------------------------------------------------
def is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_nonempty_str(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def detect_lang(text: str) -> str:
    return "ko" if HANGUL_RE.search(text) else "en"


def word_count(text: str) -> int:
    return len(text.split())


def check_key_order(obj: Any, expected: list, ctx: str, optional: tuple = ()):
    check(isinstance(obj, dict), f"[{ctx}] expected an object, got {type(obj).__name__}")
    keys = list(obj.keys())
    exp = [k for k in expected if k in obj or k not in optional]
    check(keys == exp, f"[{ctx}] key set/order mismatch: got {keys}, expected {exp}")


def check_lang_text(text: Any, lang: str, ctx: str):
    check(is_nonempty_str(text), f"[{ctx}] must be a non-empty string")
    if lang == "ko":
        check(bool(HANGUL_RE.search(text)), f"[{ctx}] Korean session text must contain Hangul: '{text}'")
    else:
        check(not HANGUL_RE.search(text), f"[{ctx}] English session text must not contain Hangul: '{text}'")


def check_length(text: str, lang: str, ctx: str, kr_chars: tuple, en_words: tuple):
    if lang == "ko":
        n = len(text)
        check(kr_chars[0] <= n <= kr_chars[1], f"[{ctx}] KR length {n} chars not in {kr_chars}")
    else:
        n = word_count(text)
        check(en_words[0] <= n <= en_words[1], f"[{ctx}] EN length {n} words not in {en_words}")


# -----------------------------------------------------------------------------
# 2. Sprite v2: schema, normalize, mirror, quality scorer, fallback (brief §C, §I)
# -----------------------------------------------------------------------------
def validate_sprite_v2(sprite: Any, ctx: str):
    check_key_order(sprite, SPRITE_ORDER, f"{ctx}.sprite")
    check(is_nonempty_str(sprite["name"]), f"[{ctx}] sprite.name missing or empty")
    check(sprite["archetype"] in ARCHETYPES, f"[{ctx}] sprite.archetype '{sprite['archetype']}' not in enum")
    palette = sprite["palette"]
    check(isinstance(palette, dict), f"[{ctx}] sprite.palette must be an object")
    check(2 <= len(palette) <= 6, f"[{ctx}] sprite.palette must have 2..6 colors, got {len(palette)}")
    check("." not in palette, f"[{ctx}] '.' is implicit transparent and must NOT be a palette key")
    for k, v in palette.items():
        check(k in PALETTE_KEYS and len(k) == 1, f"[{ctx}] palette key '{k}' must be one of A..F")
        check(isinstance(v, str) and bool(HEX_RE.match(v)), f"[{ctx}] palette['{k}'] must be #rrggbb, got '{v}'")
    half = sprite["half"]
    check(isinstance(half, list) and len(half) == 16, f"[{ctx}] sprite.half must have exactly 16 rows")
    allowed = set(".") | set(palette.keys())
    for r, row in enumerate(half):
        check(isinstance(row, str) and len(row) == 8, f"[{ctx}] half row {r} must be an 8-char string: '{row}'")
        bad = set(row) - allowed
        check(not bad, f"[{ctx}] half row {r} uses chars {sorted(bad)} outside '.'+palette keys")


def normalize_half(half: Any, palette_keys) -> list:
    keys = set(palette_keys)
    rows = half if isinstance(half, list) else []
    out = []
    for r in range(16):
        row = rows[r] if r < len(rows) and isinstance(rows[r], str) else ""
        row = "".join(ch if ch in keys else "." for ch in row[:8])
        out.append(row.ljust(8, "."))
    return out


def mirror_half(half: list) -> list:
    return [row + row[::-1] for row in half]


def largest_component(full: list) -> int:
    seen = set()
    best = 0
    for r in range(len(full)):
        for c in range(len(full[r])):
            if full[r][c] == "." or (r, c) in seen:
                continue
            size = 0
            stack = [(r, c)]
            seen.add((r, c))
            while stack:
                y, x = stack.pop()
                size += 1
                for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
                    if 0 <= ny < len(full) and 0 <= nx < len(full[ny]) and full[ny][nx] != "." and (ny, nx) not in seen:
                        seen.add((ny, nx))
                        stack.append((ny, nx))
            best = max(best, size)
    return best


def score_sprite(full: list, previous: Optional[list] = None, examples: list = ()) -> tuple:
    """Returns (passed, reasons, metrics)."""
    total = sum(len(row) for row in full)
    filled = sum(1 for row in full for ch in row if ch != ".")
    reasons = []
    ratio = filled / total if total else 0.0
    if not (0.12 <= ratio <= 0.65):
        reasons.append("fill_ratio")
    comp = largest_component(full) / filled if filled else 0.0
    if comp < 0.70:
        reasons.append("fragmented")
    colors = {ch for row in full for ch in row if ch != "."}
    if len(colors) < 2:
        reasons.append("too_few_colors")
    if previous is not None and full == previous:
        reasons.append("same_as_previous")
    if any(full == mirror_half(ex) for ex in examples):
        reasons.append("example_copy")
    return (not reasons, reasons, {"fill": round(ratio, 3), "component": round(comp, 3), "colors": len(colors)})


# Tiny stand-in for the bundled SilhouetteLibrary (24 archetypes x 3 variants in the app).
SILHOUETTE_LIBRARY_STUB = {
    "slime": {
        "palette": {"A": "#102010", "B": "#3cb043", "C": "#b6f2a0"},
        "variants": [[
            "........", "........", "........", "........", "........", "......AA",
            "....AABB", "...ABBBB", "..ABBCCB", "..ABBCAB", ".ABBBBBB", ".ABBBBBB",
            ".ABBBBBB", "..ABBBBB", "...AAAAA", "........",
        ]],
    },
    "potion": {
        "palette": {"A": "#101018", "B": "#c0d8ff", "C": "#e0245e"},
        "variants": [[
            "........", "......AA", "......AB", "......AB", ".....AAB", "....ABBB",
            "...ABBBB", "..ACCCCC", "..ACCBCC", "..ACCCCC", "..ACCCCC", "...ACCCC",
            "....AAAA", "........", "........", "........",
        ]],
    },
}
DEFAULT_FALLBACK_ARCHETYPE = "slime"


def sanitize_palette(palette: Any) -> dict:
    if not isinstance(palette, dict):
        return {}
    return {k: v for k, v in palette.items()
            if isinstance(k, str) and len(k) == 1 and k in PALETTE_KEYS and isinstance(v, str) and HEX_RE.match(v)}


def silhouette_fallback(archetype: str, palette: Any, variant_seed: int = 0) -> dict:
    entry = SILHOUETTE_LIBRARY_STUB.get(archetype) or SILHOUETTE_LIBRARY_STUB[DEFAULT_FALLBACK_ARCHETYPE]
    half = entry["variants"][variant_seed % len(entry["variants"])]
    model_pal = sanitize_palette(palette)
    lib_keys = sorted(entry["palette"].keys())
    if len(model_pal) >= 2:
        model_keys = sorted(model_pal.keys())
        colors = {k: model_pal[model_keys[i % len(model_keys)]] for i, k in enumerate(lib_keys)}
    else:
        colors = dict(entry["palette"])
    return {"source": "fallback", "archetype": archetype if archetype in SILHOUETTE_LIBRARY_STUB else DEFAULT_FALLBACK_ARCHETYPE,
            "palette": colors, "pixels": mirror_half(half)}


def resolve_sprite(raw: Any, previous: Optional[list] = None, examples: list = PROMPT_EXAMPLE_HALVES,
                   variant_seed: int = 0) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    palette = sanitize_palette(raw.get("palette"))
    archetype = raw.get("archetype") if raw.get("archetype") in ARCHETYPES else DEFAULT_FALLBACK_ARCHETYPE
    full = mirror_half(normalize_half(raw.get("half"), palette.keys()))
    ok, reasons, metrics = score_sprite(full, previous, examples)
    if ok and len(palette) >= 2:
        return {"source": "model", "archetype": archetype, "palette": palette, "pixels": full, "metrics": metrics}
    fb = silhouette_fallback(archetype, raw.get("palette"), variant_seed)
    fb["reasons"] = reasons or ["invalid_palette"]
    return fb


# -----------------------------------------------------------------------------
# 3. Stat id resolution (brief §D, §J)
# -----------------------------------------------------------------------------
def resolve_stat_id(raw_id: Any, stats: list) -> Optional[str]:
    if not isinstance(raw_id, str):
        return None
    raw = raw_id.strip()
    if not raw:
        return None
    for s in stats:  # tier 1: canonical id
        if s["id"].lower() == raw.lower():
            return s["id"]
    clean = raw.replace(" ", "").lower()
    for s in stats:  # tier 2: normalized display name
        if s["name"].replace(" ", "").lower() == clean:
            return s["id"]
    cands = []
    for s in stats:  # tier 3: containment; ambiguity -> None
        name = s["name"].replace(" ", "").lower()
        if clean in name or name in clean:
            cands.append(s["id"])
    return cands[0] if len(cands) == 1 else None


def resolve_free_text_stat(text: str, stats: list, perk_stat_id: str) -> str:
    """Free-text action -> statId: unique stat whose id / name token (>=2 chars) appears, else perk stat."""
    low = text.lower()
    cands = []
    for s in stats:
        tokens = [s["id"].lower()] + [t.lower() for t in s["name"].split() if len(t) >= 2]
        for t in tokens:
            hit = (t in low) if HANGUL_RE.search(t) else bool(re.search(rf"\b{re.escape(t)}\b", low))
            if hit:
                cands.append(s["id"])
                break
    return cands[0] if len(cands) == 1 else perk_stat_id


# -----------------------------------------------------------------------------
# 4. Reference Adjudication Engine (brief §D) — pure & deterministic
# -----------------------------------------------------------------------------
STAT_MIN, STAT_MAX = 0, 100
GEN_VALUE_MIN, GEN_VALUE_MAX = 20, 80
MAX_CHAPTERS = 3
MAX_CHAPTER_TURNS = 9
FINAL_SHOWDOWN_DC = 12
SETBACK_HARM = 10
SIDE_EFFECT_CLAMP = 5
FREE_TEXT_MAX = 80
PERK_BONUS = 2
DC_BY_RISK = {"LOW": 8, "MEDIUM": 12, "HIGH": 15}
RISK_MULT = {"LOW": Fraction(3, 5), "MEDIUM": Fraction(1), "HIGH": Fraction(3, 2)}
PHASE_MULT = {"BUILDUP": Fraction(1), "ESCALATION": Fraction(6, 5), "CLIMAX": Fraction(7, 5)}
TIER_EFFECTS = {
    "CRITICAL": {"progress": 35, "primary": ("safe", 10), "secondary": None},
    "SUCCESS": {"progress": 25, "primary": ("safe", 5), "secondary": None},
    "PARTIAL": {"progress": 12, "primary": ("harm", 5), "secondary": ("harm", 5)},
    "FAIL": {"progress": 0, "primary": ("harm", 12), "secondary": ("harm", 6)},
}


def round_half_up(x: Fraction) -> int:
    return math.floor(x + Fraction(1, 2))


def clamp(v: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, v))


def danger_range(fail_at: str) -> tuple:
    return (5, 30) if fail_at == "min" else (70, 95)


def stat_modifier(stat: dict, value: int, perk_stat_id: str) -> int:
    base = (value - 50) // 10 if stat["failAt"] == "min" else (50 - value) // 10  # floor division
    return base + (PERK_BONUS if stat["id"] == perk_stat_id else 0)


def adjudicate(roll: int, modifier: int, dc: int) -> tuple:
    """Returns (tier, fumble)."""
    if roll == 1:
        return "FAIL", True
    total = roll + modifier
    if roll == 20 or total >= dc + 6:
        return "CRITICAL", False
    if total >= dc:
        return "SUCCESS", False
    if total >= dc - 4:
        return "PARTIAL", False
    return "FAIL", False


def phase_for(chapter_turn: int, progress: int) -> str:
    if progress >= 70 or chapter_turn >= 7:
        return "CLIMAX"
    if chapter_turn >= 4:
        return "ESCALATION"
    return "BUILDUP"


def directed(stat: dict, magnitude: int, kind: str) -> int:
    """'safe' = toward safety (min: +, max: -); 'harm' = toward danger."""
    toward_up = (stat["failAt"] == "min") == (kind == "safe")
    return magnitude if toward_up else -magnitude


def mix32(seed: int, turn_index: int, salt: int = 0) -> int:
    """Portable 32-bit hash (Kotlin: UInt ops). Seeded selector for the secondary stat."""
    x = (seed * 0x9E3779B1 + turn_index * 0x85EBCA77 + salt * 0xC2B2AE3D) & 0xFFFFFFFF
    x ^= x >> 16
    x = (x * 0x7FEB352D) & 0xFFFFFFFF
    x ^= x >> 15
    x = (x * 0x846CA68B) & 0xFFFFFFFF
    x ^= x >> 16
    return x


def secondary_stat_id(stats: list, primary_id: str, rng_seed: int, turn_index: int) -> str:
    others = [s["id"] for s in stats if s["id"] != primary_id]
    return others[mix32(rng_seed, turn_index) % len(others)]


def compute_effects(tier: str, risk: str, phase: str, stats: list, primary_id: str,
                    rng_seed: int, turn_index: int) -> tuple:
    meta = {s["id"]: s for s in stats}
    eff = TIER_EFFECTS[tier]
    progress = round_half_up(eff["progress"] * RISK_MULT[risk])
    deltas = []

    def magnitude(kind: str, base: int) -> int:
        if kind == "harm":
            return round_half_up(base * RISK_MULT[risk] * PHASE_MULT[phase])
        return base

    kind, base = eff["primary"]
    deltas.append({"id": primary_id, "delta": directed(meta[primary_id], magnitude(kind, base), kind),
                   "reason": "primary"})
    if eff["secondary"]:
        kind, base = eff["secondary"]
        sid = secondary_stat_id(stats, primary_id, rng_seed, turn_index)
        deltas.append({"id": sid, "delta": directed(meta[sid], magnitude(kind, base), kind),
                       "reason": "secondary"})
    return progress, deltas


def new_session_state(genesis: dict) -> dict:
    return {
        "values": {s["id"]: clamp(s["value"], GEN_VALUE_MIN, GEN_VALUE_MAX) for s in genesis["stats"]},
        "chapter": 1, "chapterTurn": 0, "progress": 0, "secondWindUsed": False, "status": "IN_PROGRESS",
    }


def begin_next_chapter(state: dict) -> dict:
    if state["status"] != "CHAPTER_CLEAR" or state["chapter"] >= MAX_CHAPTERS:
        raise ValueError("begin_next_chapter requires CHAPTER_CLEAR in chapter 1..2")
    return dict(state, values=dict(state["values"]), chapter=state["chapter"] + 1, chapterTurn=0,
                progress=0, status="IN_PROGRESS")


def at_fail_bound(stat: dict, value: int) -> bool:
    return value <= STAT_MIN if stat["failAt"] == "min" else value >= STAT_MAX


def apply_side_effect(genesis: dict, values: dict, status: str, side_effect: Any) -> dict:
    """SPEC §4.1: model flavor applied AFTER the engine block; resolved, clamped to ±5, and never
    allowed to move a stat onto its failAt bound (min stats >= 1, max stats <= 99). Never changes status."""
    if status in ("VICTORY", "DEFEAT") or not isinstance(side_effect, dict) or not is_int(side_effect.get("delta")):
        return values
    stats = genesis["stats"]
    sid = resolve_stat_id(side_effect.get("id"), stats)
    if not sid:
        return values
    stat = next(s for s in stats if s["id"] == sid)
    bounded = clamp(side_effect["delta"], -SIDE_EFFECT_CLAMP, SIDE_EFFECT_CLAMP)
    lo, hi = (1, STAT_MAX) if stat["failAt"] == "min" else (STAT_MIN, 99)
    return dict(values, **{sid: clamp(values[sid] + bounded, lo, hi)})


def resolve_turn(genesis: dict, state: dict, rng_seed: int, turn_index: int, action: dict,
                 roll: int, side_effect: Any) -> tuple:
    """One full turn (SPEC §4.2 order). Returns (engine_block, new_state).
    Order: effects -> clamp -> Second Wind/DEFEAT -> chapter clear -> turn-9 setback (+ bound check again).
    The engine block is computed BEFORE the model call; the model's sideEffect is applied to the new state afterwards."""
    if state["status"] != "IN_PROGRESS":
        raise ValueError(f"cannot play a turn in status {state['status']}")
    stats = genesis["stats"]
    meta = {s["id"]: s for s in stats}
    perk = genesis["hero"]["perkStatId"]
    values = dict(state["values"])
    chapter = state["chapter"]
    chapter_turn = state["chapterTurn"] + 1
    if chapter_turn > MAX_CHAPTER_TURNS:
        raise ValueError("chapter turn limit exceeded")

    stat = meta[action["statId"]]
    mod = stat_modifier(stat, values[stat["id"]], perk)
    dc = DC_BY_RISK[action["risk"]]
    tier, fumble = adjudicate(roll, mod, dc)
    phase = phase_for(chapter_turn, state["progress"])
    progress_delta, deltas = compute_effects(tier, action["risk"], phase, stats, stat["id"], rng_seed, turn_index)
    for d in deltas:
        values[d["id"]] = clamp(values[d["id"]] + d["delta"], STAT_MIN, STAT_MAX)
    progress = min(100, state["progress"] + progress_delta)

    flags = {"secondWind": state["secondWindUsed"], "crisis": False, "defeated": False}

    def bound_check():
        breached = [s for s in stats if at_fail_bound(s, values[s["id"]])]
        if not breached:
            return
        if flags["secondWind"]:
            flags["defeated"] = True
            return
        for s in breached:
            deltas.append({"id": s["id"], "delta": s["dangerThreshold"] - values[s["id"]], "reason": "secondWind"})
            values[s["id"]] = s["dangerThreshold"]
        flags["secondWind"], flags["crisis"] = True, True

    bound_check()
    status = "IN_PROGRESS"
    if flags["defeated"]:
        status = "DEFEAT"
    elif progress >= 100:
        status = "VICTORY" if chapter == MAX_CHAPTERS else "CHAPTER_CLEAR"
    elif chapter_turn == MAX_CHAPTER_TURNS and chapter < MAX_CHAPTERS:
        for s in stats:
            d = directed(s, SETBACK_HARM, "harm")
            values[s["id"]] = clamp(values[s["id"]] + d, STAT_MIN, STAT_MAX)
            deltas.append({"id": s["id"], "delta": d, "reason": "setback"})
        bound_check()
        status = "DEFEAT" if flags["defeated"] else "CHAPTER_CLEAR"
    # chapter 3 turn 9 without clear stays IN_PROGRESS -> caller runs final_showdown()

    engine = {"roll": roll, "modifier": mod, "dc": dc, "outcome": tier, "fumble": fumble,
              "statDeltas": deltas, "progressDelta": progress_delta, "chapterProgress": progress,
              "crisis": flags["crisis"], "status": status}
    values = apply_side_effect(genesis, values, status, side_effect)
    new_state = {"values": values, "chapter": chapter, "chapterTurn": chapter_turn, "progress": progress,
                 "secondWindUsed": flags["secondWind"], "status": status}
    return engine, new_state


def needs_final_showdown(state: dict) -> bool:
    return state["chapter"] == MAX_CHAPTERS and state["chapterTurn"] == MAX_CHAPTER_TURNS \
        and state["status"] == "IN_PROGRESS"


def final_showdown(genesis: dict, values: dict, roll: int) -> str:
    perk = genesis["hero"]["perkStatId"]
    stat = next(s for s in genesis["stats"] if s["id"] == perk)
    tier, _ = adjudicate(roll, stat_modifier(stat, values[perk], perk), FINAL_SHOWDOWN_DC)
    return "VICTORY" if tier in ("SUCCESS", "CRITICAL") else "DEFEAT"


def test_adjudication_engine():
    stats = [
        {"id": "hp", "name": "Hunter HP", "value": 80, "failAt": "min", "dangerThreshold": 30},
        {"id": "sharp", "name": "Blade Sharpness", "value": 55, "failAt": "min", "dangerThreshold": 20},
        {"id": "rage", "name": "Wyvern Rage", "value": 20, "failAt": "max", "dangerThreshold": 75},
    ]
    gen = {"stats": stats, "hero": {"perkStatId": "hp"}}
    meta = {s["id"]: s for s in stats}

    # Modifier: floor semantics both directions + perk.
    check(stat_modifier(meta["sharp"], 55, "hp") == 0, "mod 55 min")
    check(stat_modifier(meta["sharp"], 49, "hp") == -1, "mod 49 min must floor to -1")
    check(stat_modifier(meta["sharp"], 20, "hp") == -3, "mod 20 min")
    check(stat_modifier(meta["rage"], 20, "hp") == 3, "mod 20 max")
    check(stat_modifier(meta["rage"], 75, "hp") == -3, "mod 75 max")
    check(stat_modifier(meta["hp"], 80, "hp") == 5, "mod 80 min + perk")

    # Tiers incl. nat20 / nat1 overrides.
    check(adjudicate(1, 10, 8) == ("FAIL", True), "nat1 always FAIL+fumble")
    check(adjudicate(20, -5, 15) == ("CRITICAL", False), "nat20 always CRITICAL")
    check(adjudicate(15, 3, 12) == ("CRITICAL", False), "DC+6 -> CRITICAL")
    check(adjudicate(14, 3, 12) == ("SUCCESS", False), "DC+5 -> SUCCESS")
    check(adjudicate(9, 3, 12) == ("SUCCESS", False), "DC -> SUCCESS")
    check(adjudicate(5, 3, 12) == ("PARTIAL", False), "DC-4 -> PARTIAL")
    check(adjudicate(4, 3, 12) == ("FAIL", False), "DC-5 -> FAIL")

    # Phases.
    check([phase_for(t, 0) for t in range(1, 10)] == ["BUILDUP"] * 3 + ["ESCALATION"] * 3 + ["CLIMAX"] * 3, "phase table")
    check(phase_for(2, 70) == "CLIMAX", "progress >= 70 forces CLIMAX")

    # Rounding (half up) and multipliers.
    check(round_half_up(Fraction(5, 2)) == 3 and round_half_up(Fraction(36, 5)) == 7, "round half up")
    p, d = compute_effects("CRITICAL", "HIGH", "BUILDUP", stats, "hp", 7, 1)
    check(p == 53 and d == [{"id": "hp", "delta": 10, "reason": "primary"}], f"CRITICAL HIGH effects {p} {d}")
    p, d = compute_effects("SUCCESS", "LOW", "CLIMAX", stats, "rage", 7, 1)
    check(p == 15 and d[0]["delta"] == -5, "SUCCESS LOW on failAt=max stat lowers it")
    p, d = compute_effects("PARTIAL", "HIGH", "ESCALATION", stats, "sharp", 7, 1)
    check(p == 18 and d[0]["delta"] == -9 and len(d) == 2, f"PARTIAL HIGH ESCALATION 5*1.5*1.2=9: {d}")
    check(d[1]["id"] == secondary_stat_id(stats, "sharp", 7, 1) and d[1]["id"] != "sharp", "secondary is a seeded other stat")
    p, d = compute_effects("FAIL", "HIGH", "CLIMAX", stats, "rage", 7, 2)
    check(p == 0 and d[0]["delta"] == 25, f"FAIL HIGH CLIMAX 12*1.5*1.4=25.2->25 upward on max stat: {d}")
    p, d = compute_effects("FAIL", "LOW", "BUILDUP", stats, "hp", 7, 3)
    check(d[0]["delta"] == -7 and abs(d[1]["delta"]) == 4, f"FAIL LOW 12*0.6=7.2->7, 6*0.6=3.6->4: {d}")
    check(mix32(42, 3) == mix32(42, 3) and mix32(42, 3) != mix32(42, 4), "mix32 deterministic")

    # Full turn with sideEffect clamp + unresolved sideEffect dropped.
    st = new_session_state(gen)
    act = {"text": "x", "approach": "BOLD", "statId": "sharp", "risk": "MEDIUM", "isFreeText": False}
    eng, st2 = resolve_turn(gen, st, 99, 1, act, 12, {"id": "rage", "delta": 9, "reason": "r"})
    check(eng["outcome"] == "SUCCESS" and eng["progressDelta"] == 25 and st2["values"]["sharp"] == 60, f"turn1 {eng}")
    check(st2["values"]["rage"] == 25, "sideEffect +9 clamped to +5")
    _, st3 = resolve_turn(gen, st, 99, 1, act, 12, {"id": "mana", "delta": 3, "reason": "r"})
    check(st3["values"] == st2["values"] | {"rage": 20}, "unresolved sideEffect id dropped")

    # Second wind then defeat.
    low = dict(st, values={"hp": 80, "sharp": 5, "rage": 20})
    eng, s1 = resolve_turn(gen, low, 1, 1, dict(act, risk="HIGH"), 2, None)
    check(eng["outcome"] == "FAIL" and eng["crisis"] and s1["values"]["sharp"] == 20 and s1["secondWindUsed"],
          f"second wind restores dangerThreshold: {eng}")
    s1 = dict(s1, values=dict(s1["values"], sharp=5))
    eng, s2 = resolve_turn(gen, s1, 1, 2, dict(act, risk="HIGH"), 2, None)
    check(eng["status"] == "DEFEAT" and not eng["crisis"], "second breach after second wind -> DEFEAT")
    eng, s1 = resolve_turn(gen, low, 1, 1, dict(act, risk="HIGH"), 2, None)
    check(any(d["reason"] == "secondWind" and d["id"] == "sharp" and d["delta"] == 20 for d in eng["statDeltas"]),
          f"second wind restore is logged as an audit delta: {eng['statDeltas']}")
    # sideEffect never moves a stat onto its failAt bound and never changes status.
    edge = dict(st, values={"hp": 80, "sharp": 50, "rage": 97})
    _, se = resolve_turn(gen, edge, 3, 1, act, 12, {"id": "rage", "delta": 5, "reason": "r"})
    check(se["values"]["rage"] == 99 and se["status"] == "IN_PROGRESS", "sideEffect clamped to 99 on failAt=max stat")
    edge = dict(st, values={"hp": 80, "sharp": 50, "rage": 20})
    eng, se = resolve_turn(gen, dict(edge, values=dict(edge["values"], sharp=50)), 3, 1,
                           dict(act, statId="hp"), 12, {"id": "hp", "delta": -5, "reason": "r"})
    check(se["values"]["hp"] >= 1 and eng["statDeltas"] == [d for d in eng["statDeltas"] if d["reason"] != "sideEffect"],
          "sideEffect is not part of the engine block")

    # Chapter clear, chapter advance, victory in chapter 3.
    near = dict(st, progress=90)
    eng, s = resolve_turn(gen, near, 5, 4, act, 12, None)
    check(eng["chapterProgress"] == 100 and eng["status"] == "CHAPTER_CLEAR", "progress>=100 in ch1 -> CHAPTER_CLEAR")
    s = begin_next_chapter(s)
    check(s["chapter"] == 2 and s["chapterTurn"] == 0 and s["progress"] == 0, "next chapter resets counters")
    eng, _ = resolve_turn(gen, dict(near, chapter=3), 5, 20, act, 12, None)
    check(eng["status"] == "VICTORY", "progress>=100 in ch3 -> VICTORY")

    # Turn 9 forced setback (ch1-2) and final showdown (ch3).
    t8 = dict(st, chapterTurn=8, progress=10)
    eng, s = resolve_turn(gen, t8, 5, 9, act, 12, None)
    setback = [d for d in eng["statDeltas"] if d["reason"] == "setback"]
    check(eng["status"] == "CHAPTER_CLEAR" and len(setback) == 3, "ch1 turn 9 -> forced setback + transition")
    check({d["id"]: d["delta"] for d in setback} == {"hp": -10, "sharp": -10, "rage": 10}, "setback harms every stat by 10")
    eng, s = resolve_turn(gen, dict(t8, chapter=3), 5, 27, act, 12, None)
    check(eng["status"] == "IN_PROGRESS" and needs_final_showdown(s), "ch3 turn 9 without clear -> final showdown")
    check(final_showdown(gen, {"hp": 50, "sharp": 50, "rage": 50}, 10) == "VICTORY", "showdown 10+0+2 >= 12")
    check(final_showdown(gen, {"hp": 50, "sharp": 50, "rage": 50}, 9) == "DEFEAT", "showdown 9+0+2 < 12")
    check(final_showdown(gen, {"hp": 99, "sharp": 50, "rage": 50}, 1) == "DEFEAT", "showdown nat1 -> DEFEAT")

    # Free-text stat resolution.
    check(resolve_free_text_stat("I climb the ridge for a better view", stats, "hp") == "hp", "no token -> perk")
    check(resolve_free_text_stat("I hone my blade on a rock", stats, "hp") == "sharp", "token 'blade' -> sharp")
    check(resolve_free_text_stat("Hunter blade strike", stats, "rage") == "rage", "two candidates -> perk")
    check(resolve_free_text_stat("Taunt the wyvern into a rage", stats, "hp") == "rage", "token 'wyvern'/'rage' -> rage")
    pass_log("Adjudication Engine unit tests (modifier, DC/tier, multipliers, second wind, chapters, showdown)")


# -----------------------------------------------------------------------------
# 5. Schema validators (brief §C)
# -----------------------------------------------------------------------------
def validate_chip(chip: Any, stat_ids: list, lang: str, ctx: str):
    check_key_order(chip, CHIP_ORDER, ctx)
    check_lang_text(chip["text"], lang, f"{ctx}.text")
    check(chip["approach"] in APPROACHES, f"[{ctx}] approach '{chip['approach']}' invalid")
    check(chip["statId"] in stat_ids, f"[{ctx}] statId '{chip['statId']}' is not an existing stat id {stat_ids}")
    check(chip["risk"] in RISKS, f"[{ctx}] risk '{chip['risk']}' invalid")


def validate_chips(chips: Any, stat_ids: list, lang: str, ctx: str):
    check(isinstance(chips, list) and len(chips) == 3, f"[{ctx}] must contain exactly 3 ActionChips")
    for i, c in enumerate(chips):
        validate_chip(c, stat_ids, lang, f"{ctx}[{i}]")


def check_sprite_last(obj: dict, sprite_key: str, ctx: str):
    check(list(obj.keys())[-1] == sprite_key, f"[{ctx}] '{sprite_key}' must be the LAST field")


def check_sprite_quality(sprite: dict, previous: Optional[list], ctx: str) -> list:
    full = mirror_half(normalize_half(sprite["half"], sprite["palette"].keys()))
    ok, reasons, metrics = score_sprite(full, previous, PROMPT_EXAMPLE_HALVES)
    check(ok, f"[{ctx}] sprite '{sprite['name']}' fails quality scorer {reasons} {metrics}")
    return full


def validate_genesis_v2(data: Any, ctx: str) -> str:
    check_key_order(data, GENESIS_ORDER, ctx)
    check_sprite_last(data, "initialSprite", ctx)
    lang = detect_lang(data["worldTitle"])
    for k in ["worldTitle", "theme", "objective", "failCondition", "prologue"]:
        check_lang_text(data[k], lang, f"{ctx}.{k}")
    stats = data["stats"]
    check(isinstance(stats, list) and 3 <= len(stats) <= 4, f"[{ctx}] stats must have 3..4 items")
    ids = []
    for i, s in enumerate(stats):
        sc = f"{ctx}.stats[{i}]"
        check_key_order(s, STAT_ORDER, sc)
        check(isinstance(s["id"], str) and bool(STAT_ID_RE.match(s["id"])), f"[{sc}] id '{s['id']}' must be ascii_snake")
        check(s["id"] not in ids, f"[{sc}] duplicate stat id '{s['id']}'")
        ids.append(s["id"])
        check_lang_text(s["name"], lang, f"{sc}.name")
        check(is_int(s["value"]) and GEN_VALUE_MIN <= s["value"] <= GEN_VALUE_MAX, f"[{sc}] value must be int 20..80")
        check(s["failAt"] in ("min", "max"), f"[{sc}] failAt must be 'min'|'max'")
        lo, hi = danger_range(s["failAt"])
        check(is_int(s["dangerThreshold"]) and lo <= s["dangerThreshold"] <= hi,
              f"[{sc}] dangerThreshold {s['dangerThreshold']} not in {lo}..{hi} for failAt={s['failAt']}")
    hero = data["hero"]
    check_key_order(hero, HERO_ORDER, f"{ctx}.hero")
    for k in ["name", "title", "perk"]:
        check_lang_text(hero[k], lang, f"{ctx}.hero.{k}")
    check(hero["perkStatId"] in ids, f"[{ctx}] hero.perkStatId '{hero['perkStatId']}' not an existing stat id")
    chapters = data["chapters"]
    check(isinstance(chapters, list) and len(chapters) == 3, f"[{ctx}] chapters must have exactly 3 items")
    for i, c in enumerate(chapters):
        check_key_order(c, CHAPTER_ORDER, f"{ctx}.chapters[{i}]")
        check_lang_text(c["title"], lang, f"{ctx}.chapters[{i}].title")
        check_lang_text(c["goal"], lang, f"{ctx}.chapters[{i}].goal")
    validate_chips(data["openingActions"], ids, lang, f"{ctx}.openingActions")
    audio = data["audioTheme"]
    check_key_order(audio, AUDIO_THEME_ORDER, f"{ctx}.audioTheme")
    check_lang_text(audio["mood"], lang, f"{ctx}.audioTheme.mood")
    check(is_int(audio["bpm"]) and 60 <= audio["bpm"] <= 160, f"[{ctx}] audioTheme.bpm must be int 60..160")
    check(audio["scale"] in SCALES, f"[{ctx}] audioTheme.scale '{audio['scale']}' invalid")
    check(audio["leadInstrument"] in LEADS, f"[{ctx}] audioTheme.leadInstrument invalid")
    validate_sprite_v2(data["initialSprite"], f"{ctx}.initialSprite")
    check_lang_text(data["initialSprite"]["name"], lang, f"{ctx}.initialSprite.name")
    check_sprite_quality(data["initialSprite"], None, f"{ctx}.initialSprite")
    return lang


def validate_turn_v2(data: Any, stat_ids: list, lang: str, ctx: str):
    check(isinstance(data, dict), f"[{ctx}] TurnResponse must be an object")
    for banned in ("statDeltas", "status"):
        check(banned not in data, f"[{ctx}] TurnResponse v2 must NOT contain '{banned}' (engine-owned)")
    check_key_order(data, TURN_ORDER, ctx, optional=("audioModulation",))
    check_sprite_last(data, "sprite", ctx)
    check_lang_text(data["narration"], lang, f"{ctx}.narration")
    check_length(data["narration"], lang, f"{ctx}.narration", (120, 200), (45, 70))
    check_lang_text(data["milestone"], lang, f"{ctx}.milestone")
    check_length(data["milestone"], lang, f"{ctx}.milestone", (1, 30), (1, 12))
    se = data["sideEffect"]
    if se is not None:
        check_key_order(se, SIDE_EFFECT_ORDER, f"{ctx}.sideEffect")
        check(se["id"] in stat_ids, f"[{ctx}] sideEffect.id '{se['id']}' not an existing stat id")
        check(is_int(se["delta"]) and -5 <= se["delta"] <= 5, f"[{ctx}] sideEffect.delta must be int -5..5")
        check_lang_text(se["reason"], lang, f"{ctx}.sideEffect.reason")
    validate_chips(data["nextActions"], stat_ids, lang, f"{ctx}.nextActions")
    check(data["sfx"] in MODEL_SFX, f"[{ctx}] sfx '{data['sfx']}' not a model sfx {MODEL_SFX} (victory/defeat are engine-only)")
    if "audioModulation" in data:
        mod = data["audioModulation"]
        check(isinstance(mod, dict), f"[{ctx}] audioModulation must be an object")
        t = mod.get("tension")
        check(isinstance(t, (int, float)) and not isinstance(t, bool) and 0.0 <= t <= 1.0, f"[{ctx}] tension 0..1")
        td = mod.get("tempoDelta")
        check(is_int(td) and -30 <= td <= 30, f"[{ctx}] tempoDelta int -30..30")
    validate_sprite_v2(data["sprite"], ctx)
    check_lang_text(data["sprite"]["name"], lang, f"{ctx}.sprite.name")


def validate_transition(data: Any, stat_ids: list, lang: str, ctx: str):
    check_key_order(data, TRANSITION_ORDER, ctx)
    check_sprite_last(data, "sprite", ctx)
    check_lang_text(data["chapterSummary"], lang, f"{ctx}.chapterSummary")
    check_length(data["chapterSummary"], lang, f"{ctx}.chapterSummary", (1, 60), (1, 25))
    check_lang_text(data["nextChapterIntro"], lang, f"{ctx}.nextChapterIntro")
    validate_chips(data["nextActions"], stat_ids, lang, f"{ctx}.nextActions")
    check(data["sfx"] in MODEL_SFX, f"[{ctx}] sfx '{data['sfx']}' invalid for model output")
    validate_sprite_v2(data["sprite"], ctx)
    check_lang_text(data["sprite"]["name"], lang, f"{ctx}.sprite.name")


def validate_epilogue(data: Any, lang: str, ctx: str):
    check_key_order(data, EPILOGUE_ORDER, ctx)
    check_lang_text(data["epilogue"], lang, f"{ctx}.epilogue")
    check_length(data["epilogue"], lang, f"{ctx}.epilogue", (200, 300), (70, 100))
    check_lang_text(data["epithet"], lang, f"{ctx}.epithet")
    check_length(data["epithet"], lang, f"{ctx}.epithet", (1, 20), (1, 6))


# -----------------------------------------------------------------------------
# 6. Composite session replay
# -----------------------------------------------------------------------------
def replay_composite(data: Any, ctx: str) -> dict:
    check_key_order(data, COMPOSITE_ORDER, ctx, optional=("transitions",))
    gen = data["genesis"]
    lang = validate_genesis_v2(gen, f"{ctx}.genesis")
    seed = data["rngSeed"]
    check(is_int(seed), f"[{ctx}] rngSeed must be an int")
    stats = gen["stats"]
    stat_ids = [s["id"] for s in stats]
    perk = gen["hero"]["perkStatId"]
    transitions = {}
    for i, tr in enumerate(data.get("transitions", [])):
        check_key_order(tr, ["afterChapter", "response"], f"{ctx}.transitions[{i}]")
        validate_transition(tr["response"], stat_ids, lang, f"{ctx}.transitions[{i}].response")
        transitions[tr["afterChapter"]] = tr["response"]

    state = new_session_state(gen)
    available = gen["openingActions"]
    previous = mirror_half(gen["initialSprite"]["half"])
    turns = data["turns"]
    check(isinstance(turns, list) and len(turns) >= 3, f"[{ctx}] composite needs >= 3 turns")
    summary = {"outcomes": [], "freeText": False, "clearedChapters": [], "states": []}
    for i, rec in enumerate(turns, start=1):
        tc = f"{ctx}.turns[{i - 1}]"
        check_key_order(rec, TURN_RECORD_ORDER, tc)
        check(state["status"] in ("IN_PROGRESS", "CHAPTER_CLEAR"), f"[{tc}] turn recorded after terminal status")
        if state["status"] == "CHAPTER_CLEAR":
            tr = transitions.get(state["chapter"])
            check(tr is not None, f"[{tc}] chapter {state['chapter']} cleared but no ChapterTransition recorded")
            available = tr["nextActions"]
            previous = check_sprite_quality(tr["sprite"], previous, f"{ctx}.transition{state['chapter']}")
            state = begin_next_chapter(state)
        check(rec["turnIndex"] == i, f"[{tc}] turnIndex must be {i}")
        check(rec["chapterIndex"] == state["chapter"], f"[{tc}] chapterIndex must be {state['chapter']}")
        check(rec["chapterTurn"] == state["chapterTurn"] + 1, f"[{tc}] chapterTurn must be {state['chapterTurn'] + 1}")

        action = rec["playerAction"]
        check_key_order(action, PLAYER_ACTION_ORDER, f"{tc}.playerAction")
        check(isinstance(action["isFreeText"], bool), f"[{tc}] isFreeText must be bool")
        if action["isFreeText"]:
            summary["freeText"] = True
            check(is_nonempty_str(action["text"]) and len(action["text"]) <= FREE_TEXT_MAX, f"[{tc}] free text 1..80 chars")
            check(action["approach"] == "CREATIVE" and action["risk"] == "HIGH", f"[{tc}] free text must be CREATIVE/HIGH")
            expected_stat = resolve_free_text_stat(action["text"], stats, perk)
            check(action["statId"] == expected_stat, f"[{tc}] free text statId must resolve to '{expected_stat}'")
        else:
            chip = {k: action[k] for k in CHIP_ORDER}
            check(chip in available, f"[{tc}] chip action not among offered chips: {chip}")

        response = rec["response"]
        validate_turn_v2(response, stat_ids, lang, f"{tc}.response")
        engine = rec["engine"]
        check_key_order(engine, ENGINE_ORDER, f"{tc}.engine")
        check(is_int(engine["roll"]) and 1 <= engine["roll"] <= 20, f"[{tc}] roll must be d20")
        expected, state = resolve_turn(gen, state, seed, i, action, engine["roll"], response["sideEffect"])
        check(engine == expected, f"[{tc}] engine block mismatch.\n  recorded: {engine}\n  expected: {expected}")
        previous = check_sprite_quality(response["sprite"], previous, f"{tc}.response")
        available = response["nextActions"]
        summary["outcomes"].append(engine["outcome"])
        summary["states"].append({"values": dict(state["values"]), "status": state["status"],
                                  "tension": response.get("audioModulation", {}).get("tension", 0.0)})
        if state["status"] == "CHAPTER_CLEAR":
            summary["clearedChapters"].append(state["chapter"])

    if state["status"] == "CHAPTER_CLEAR":
        check(state["chapter"] in transitions, f"[{ctx}] final chapter clear lacks its ChapterTransition")
    check(sorted(transitions) == summary["clearedChapters"], f"[{ctx}] transitions {sorted(transitions)} != cleared chapters")
    chapters = data["chapters"]
    check(isinstance(chapters, list) and len(chapters) == len(summary["clearedChapters"]),
          f"[{ctx}] chapters[] must hold one summary per cleared chapter")
    for c in chapters:
        check_key_order(c, ["index", "summary"], f"{ctx}.chapters")
        check(c["summary"] == transitions[c["index"]]["chapterSummary"], f"[{ctx}] chapter {c['index']} summary mismatch")
    check(any(o in ("PARTIAL", "FAIL") for o in summary["outcomes"]), f"[{ctx}] needs at least one PARTIAL or FAIL turn")
    summary["lang"] = lang
    return summary


# -----------------------------------------------------------------------------
# 7. Resilient parser (brief §J)
# -----------------------------------------------------------------------------
LITERAL_RE = re.compile(r"^(true|false|null|-?(0|[1-9]\d*)(\.\d+)?([eE][+-]?\d+)?)$")


def sanitize_llm_output(raw: str) -> str:
    """String-aware repair: strips fences/chatter, repairs commas, rewinds truncation to the last
    complete key:value. A string VALUE cut mid-way is closed and kept (its chars were already streamed);
    a cut inside a key, after a colon, or inside a number/literal rewinds (never a dangling key)."""
    start = raw.find("{")
    if start == -1:
        return "{}"
    text = raw[start:]
    out: list = []
    stack: list = []  # frames: [kind, state]
    safe = {"len": 0, "kinds": []}
    st = {"in_string": False, "role": None, "escape": False, "root_closed": False, "lit_start": -1}
    literal: list = []

    def mark_safe():
        safe["len"] = len(out)
        safe["kinds"] = [f[0] for f in stack]

    def complete_value():
        if stack:
            stack[-1][1] = "after_value"
            mark_safe()

    def strip_trailing_comma():
        j = len(out) - 1
        while j >= 0 and out[j].isspace():
            j -= 1
        if j >= 0 and out[j] == ",":
            del out[j:]

    def close_container():
        out.append("}" if stack[-1][0] == "{" else "]")
        stack.pop()
        if not stack:
            st["root_closed"] = True
        else:
            complete_value()

    def start_value(ch: str):
        if ch == '"':
            st["in_string"], st["role"] = True, "value"
            out.append(ch)
        elif ch in "{[":
            out.append(ch)
            stack.append([ch, "key_or_end" if ch == "{" else "value_or_end"])
            mark_safe()
        elif ch in "-0123456789tfn":
            st["lit_start"] = len(out)
            literal.append(ch)
            out.append(ch)
        # anything else is garbage and skipped

    for ch in text:
        if st["root_closed"]:
            break  # trailing chatter / closing fence
        if st["in_string"]:
            out.append(ch)
            if st["escape"]:
                st["escape"] = False
            elif ch == "\\":
                st["escape"] = True
            elif ch == '"':
                st["in_string"] = False
                if st["role"] == "key":
                    stack[-1][1] = "colon"
                else:
                    complete_value()
            continue
        if literal:
            if ch in ",}] \t\r\n":
                token = "".join(literal)
                literal.clear()
                if not LITERAL_RE.match(token):
                    del out[st["lit_start"]:]
                    out.append("null")
                complete_value()
            else:
                literal.append(ch)
                out.append(ch)
                continue
        if not stack:
            if ch == "{":
                out.append(ch)
                stack.append(["{", "key_or_end"])
                mark_safe()
            continue
        if ch.isspace():
            out.append(ch)
            continue
        kind, state = stack[-1]
        if kind == "{":
            if state in ("key_or_end", "key"):
                if ch == '"':
                    st["in_string"], st["role"] = True, "key"
                    stack[-1][1] = "in_key"
                    out.append(ch)
                elif ch == "}":
                    strip_trailing_comma()
                    close_container()
            elif state == "colon":
                if ch == ":":
                    out.append(ch)
                    stack[-1][1] = "value"
            elif state == "value":
                start_value(ch)
            elif state == "after_value":
                if ch == ",":
                    out.append(ch)
                    stack[-1][1] = "key"
                elif ch == "}":
                    close_container()
                elif ch == '"':  # missing comma between pairs
                    out.append(",")
                    st["in_string"], st["role"] = True, "key"
                    stack[-1][1] = "in_key"
                    out.append(ch)
        else:
            if state in ("value_or_end", "value"):
                if ch == "]":
                    strip_trailing_comma()
                    close_container()
                else:
                    start_value(ch)
            elif state == "after_value":
                if ch == ",":
                    out.append(ch)
                    stack[-1][1] = "value"
                elif ch == "]":
                    close_container()
                elif ch in '"{[-0123456789tfn':  # missing comma between elements
                    out.append(",")
                    stack[-1][1] = "value"
                    start_value(ch)

    if st["root_closed"]:
        return "".join(out)

    rewind = False
    if st["in_string"]:
        if st["role"] == "value":
            if st["escape"]:
                out.pop()
            tail = "".join(out[-6:])
            m = re.search(r"(?<!\\)\\u[0-9a-fA-F]{0,3}$", tail)
            if m:
                del out[len(out) - (len(tail) - m.start()):]
            out.append('"')
            complete_value()
        else:
            rewind = True
    elif literal:
        if LITERAL_RE.match("".join(literal)):
            complete_value()
        else:
            rewind = True
    elif stack and stack[-1][1] not in ("after_value", "key_or_end", "value_or_end"):
        rewind = True

    if rewind:
        del out[safe["len"]:]
        kinds = list(safe["kinds"])
    else:
        kinds = [f[0] for f in stack]
    strip_trailing_comma()
    for k in reversed(kinds):
        out.append("}" if k == "{" else "]")
    return "".join(out)


def stream_narration_prefix(partial: str) -> str:
    """Incremental streaming: decode the narration value available so far (string may be unclosed)."""
    m = re.search(r'"narration"\s*:\s*"', partial)
    if not m:
        return ""
    chars, i = [], m.end()
    escapes = {"n": "\n", "t": "\t", '"': '"', "\\": "\\", "/": "/"}
    while i < len(partial):
        ch = partial[i]
        if ch == '"':
            break
        if ch == "\\":
            if i + 1 >= len(partial):
                break
            nxt = partial[i + 1]
            if nxt == "u":
                if i + 6 > len(partial):
                    break
                chars.append(chr(int(partial[i + 2:i + 6], 16)))
                i += 6
                continue
            chars.append(escapes.get(nxt, nxt))
            i += 2
            continue
        chars.append(ch)
        i += 1
    return "".join(chars)


def test_parser_resilience():
    def parse(s: str) -> dict:
        repaired = sanitize_llm_output(s)
        try:
            return json.loads(repaired)
        except json.JSONDecodeError as e:
            fail(f"sanitizer produced invalid JSON for {s!r}: {repaired!r} ({e})")

    # Markdown fences + leading chatter + trailing chatter.
    p = parse('Sure! Here is your turn:\n```json\n{"narration": "Hi", "sfx": "hit"}\n```\nEnjoy!')
    check(p == {"narration": "Hi", "sfx": "hit"}, f"fences/chatter: {p}")
    # Cut inside a key -> rewind to last complete pair.
    p = parse('{"narration": "The gate opens.", "milest')
    check(p == {"narration": "The gate opens."}, f"cut inside key: {p}")
    # Cut right after colon -> no dangling key.
    p = parse('{"narration": "The gate opens.", "milestone":')
    check(p == {"narration": "The gate opens."}, f"cut after colon: {p}")
    p = parse('{"narration": "The gate opens.", "milestone": ')
    check(p == {"narration": "The gate opens."}, f"cut after colon+space: {p}")
    # Cut inside a string value -> closed & kept.
    p = parse('{"narration": "You stumble into the dark cave and hear a gro')
    check(p == {"narration": "You stumble into the dark cave and hear a gro"}, f"cut inside value: {p}")
    p = parse('{"narration": "A \\"quoted\\" wor')
    check(p["narration"] == 'A "quoted" wor', f"escaped quotes in truncated value: {p}")
    p = parse('{"narration": "ends with escape \\')
    check(p["narration"] == "ends with escape ", f"dangling escape dropped: {p}")
    # Cut inside a number / literal -> rewind.
    p = parse('{"sfx": "danger", "audioModulation": {"tension": 0.')
    check(p == {"sfx": "danger", "audioModulation": {}}, f"cut inside number: {p}")
    p = parse('{"sfx": "danger", "audioModulation": {"tension": 0.8')
    check(p["audioModulation"] == {"tension": 0.8}, f"complete trailing number kept: {p}")
    p = parse('{"sideEffect": nu')
    check(p == {}, f"cut inside literal: {p}")
    # Trailing commas (string-aware: comma inside a string is preserved).
    p = parse('{"milestone": "a, b,]", "items": ["potion", "shield",], "o": {"k": 1,},}')
    check(p == {"milestone": "a, b,]", "items": ["potion", "shield"], "o": {"k": 1}}, f"trailing commas: {p}")
    # Missing comma between pairs.
    p = parse('{"a": "x" "b": 2}')
    check(p == {"a": "x", "b": 2}, f"missing comma: {p}")
    # Truncated sprite half: partial row kept, normalized to 16x8.
    p = parse('{"narration": "Hit!", "sprite": {"name": "Sword", "archetype": "weapon", '
              '"palette": {"A": "#ffffff", "B": "#000000"}, "half": ["......AB", "...AB')
    half = normalize_half(p["sprite"]["half"], p["sprite"]["palette"].keys())
    check(len(half) == 16 and all(len(r) == 8 for r in half) and half[1] == "...AB...", f"half normalization {half[:2]}")
    # Truncated right after '{' of sprite -> empty object, not dangling key.
    p = parse('{"narration": "Hit!", "sprite": {')
    check(p == {"narration": "Hit!", "sprite": {}}, f"cut after open brace: {p}")
    # Streaming narration prefix.
    check(stream_narration_prefix('{"narration": "The dra') == "The dra", "stream prefix")
    check(stream_narration_prefix('{"narration": "Line\\nTwo\\') == "Line\nTwo", "stream prefix escape")
    check(stream_narration_prefix('{"narr') == "", "stream prefix before key")

    # resolveStatId tiers incl. ambiguity -> None.
    stats = [{"id": "sync_rate", "name": "영혼 동조율"}, {"id": "mapae_energy", "name": "마패 마도력"},
             {"id": "seal", "name": "마도 봉인"}]
    check(resolve_stat_id("SYNC_RATE", stats) == "sync_rate", "tier1")
    check(resolve_stat_id("영혼동조율", stats) == "sync_rate", "tier2")
    check(resolve_stat_id("동조", stats) == "sync_rate", "tier3 unique")
    check(resolve_stat_id("마도", stats) is None, "tier3 ambiguous -> None")
    check(resolve_stat_id("", stats) is None and resolve_stat_id(None, stats) is None, "empty -> None")
    pass_log("ResilientJsonParser (fences, chatter, key/colon/value/number cuts, commas, streaming, resolveStatId)")


# -----------------------------------------------------------------------------
# 8. Sprite pipeline tests (brief §I)
# -----------------------------------------------------------------------------
def test_sprite_pipeline():
    good = {"name": "Orb", "archetype": "effect_magic", "palette": {"A": "#101010", "B": "#30a0ff"},
            "half": ["........", "......AA", "....AABB", "...ABBBB", "..ABBBBB", "..ABBBBB", ".ABBBBBB",
                     ".ABBBBBB", ".ABBBBBB", ".ABBBBBB", "..ABBBBB", "..ABBBBB", "...ABBBB", "....AABB",
                     "......AA", "........"]}
    full = mirror_half(good["half"])
    check(all(row == row[::-1] for row in full) and len(full[0]) == 16, "mirror produces symmetric 16x16")
    r = resolve_sprite(good)
    check(r["source"] == "model", f"good sprite should pass: {r.get('reasons')}")
    # Normalization: short rows, chars outside palette, missing rows.
    norm = normalize_half(["AB", "AXZ.....BBB", 7], {"A", "B"})
    check(norm[0] == "AB......" and norm[1] == "A......." and norm[2] == "........" and len(norm) == 16, f"normalize {norm[:3]}")
    # Failing blob (fill 100%).
    blob = dict(good, half=["AAAABBBB"] * 16)
    ok, reasons, _ = score_sprite(mirror_half(blob["half"]))
    check(not ok and "fill_ratio" in reasons, f"blob must fail fill: {reasons}")
    # Fragmented checkerboard.
    checker = [("A.B." * 2) if r % 2 == 0 else (".B.A" * 2) for r in range(16)]
    ok, reasons, _ = score_sprite(mirror_half(checker))
    check(not ok and "fragmented" in reasons, f"checkerboard must fail connectivity: {reasons}")
    # Single color.
    mono = [row.replace("B", "A") for row in good["half"]]
    ok, reasons, _ = score_sprite(mirror_half(mono))
    check(not ok and reasons == ["too_few_colors"], f"mono must fail colors: {reasons}")
    # Same as previous / example copy.
    ok, reasons, _ = score_sprite(full, previous=full)
    check(not ok and "same_as_previous" in reasons, "duplicate previous must fail")
    ok, reasons, _ = score_sprite(mirror_half(["...AB..."] * 16), examples=[["...AB..."] * 16])
    check(not ok and "example_copy" in reasons, "example copy must fail")
    # Fallback path: failing sprite -> silhouette recolored with the model palette.
    fb = resolve_sprite(dict(blob, archetype="potion"))
    check(fb["source"] == "fallback" and fb["archetype"] == "potion", f"fallback archetype {fb}")
    check(set(fb["palette"].values()) <= {"#101010", "#30a0ff"}, "fallback recolored with model palette")
    check(score_sprite(fb["pixels"])[0], "library silhouette itself must pass the scorer")
    # Invalid palette -> archetype default palette; unknown archetype -> default library entry.
    fb2 = resolve_sprite({"name": "x", "archetype": "slime", "palette": {"A": "red"}, "half": blob["half"]})
    check(fb2["palette"] == SILHOUETTE_LIBRARY_STUB["slime"]["palette"], "invalid palette -> default palette")
    fb3 = resolve_sprite({"name": "x", "archetype": "dragon", "palette": {}, "half": []})
    check(fb3["source"] == "fallback" and fb3["archetype"] == DEFAULT_FALLBACK_ARCHETYPE, "unknown-in-stub archetype")
    pass_log("Sprite pipeline (normalize, mirror, scorer: fill/connectivity/colors/dup/example, fallback)")


# -----------------------------------------------------------------------------
# 9. AGSL Shader Compliance (tolerant: docs are edited concurrently)
# -----------------------------------------------------------------------------
def test_agsl_shader_compliance():
    spec_path = os.path.join(DOCS_DIR, "SPEC.md")
    if not os.path.exists(spec_path):
        warn_log("docs/SPEC.md not found; AGSL compliance check skipped")
        return
    with open(spec_path, "r", encoding="utf-8") as f:
        spec = f.read()
    block = None
    for m in re.finditer(r"```(?:agsl|glsl|kotlin)?\s*\n(.*?)```", spec, re.DOTALL):
        if "uniform shader" in m.group(1) and "half4 main" in m.group(1):
            block = m.group(1)
            break
    if block is None:
        m = re.search(r"uniform shader \w+;.*?\n}", spec, re.DOTALL)
        block = m.group(0) if m else None
    if block is None:
        warn_log("AGSL shader block not found in docs/SPEC.md; '%' compliance check skipped")
        return
    code = "\n".join(line.split("//")[0] for line in block.splitlines())
    code = re.sub(r"/\*.*?\*/", "", code, flags=re.DOTALL)
    check("%" not in code, "AGSL shader contains forbidden '%' operator in executable code; use mod()")
    if "mod(" not in code:
        warn_log("AGSL shader block has no mod() call (expected for the RGB triad mask)")
    pass_log("AGSL CRT shader compliance (no forbidden '%' operator)")


# -----------------------------------------------------------------------------
# 10. Korean UTF-8 & multilingual handling
# -----------------------------------------------------------------------------
def load_example(name: str) -> Any:
    with open(os.path.join(EXAMPLES_DIR, name), "r", encoding="utf-8") as f:
        return json.load(f)


def test_korean_utf8_handling():
    for fname in ["raw_genesis_response_kr_sample.json", "genesis_red_devils_2002_kr.json",
                  "genesis_joseon_cyber_exorcist.json"]:
        data = load_example(fname)
        gen = data.get("genesis", data)
        check(detect_lang(gen["worldTitle"]) == "ko", f"[{fname}] must be a Korean session")
        for s in gen["stats"]:
            check(bool(STAT_ID_RE.match(s["id"])), f"[{fname}] stat id '{s['id']}' must be ASCII snake")
            check(bool(HANGUL_RE.search(s["name"])), f"[{fname}] stat name '{s['name']}' must contain Hangul")
        for chip in gen["openingActions"]:
            check(bool(HANGUL_RE.search(chip["text"])) and chip["statId"].isascii(), f"[{fname}] KR chip text / ASCII statId")
        turns = [t["response"] for t in data.get("turns", [])]
        for t in turns:
            check(bool(HANGUL_RE.search(t["milestone"])), f"[{fname}] milestone must be Korean")
            if t["sideEffect"]:
                check(bool(HANGUL_RE.search(t["sideEffect"]["reason"])), f"[{fname}] sideEffect.reason must be Korean")
    for fname in ["raw_turn_response_kr_sample.json", "raw_chapter_transition_kr_sample.json", "raw_epilogue_kr_sample.json"]:
        data = load_example(fname)
        text = data.get("narration") or data.get("nextChapterIntro") or data.get("epilogue")
        check(bool(HANGUL_RE.search(text)), f"[{fname}] main text must be Korean")

    # Parser with Korean UTF-8.
    p = json.loads(sanitize_llm_output('```json\n{"narration": "붉은악마의 함성!", "sfx": "powerup"}\n```'))
    check(p["narration"] == "붉은악마의 함성!", "KR fenced")
    p = json.loads(sanitize_llm_output('{"narration": "상암벌의 붉은 함성이 하늘을 가르고", "milestone": "아주'))
    check(p["milestone"] == "아주" and "상암벌" in p["narration"], f"KR truncated value: {p}")
    p = json.loads(sanitize_llm_output('{"narration": "암행어사 출두요!", "사이드'))
    check(p == {"narration": "암행어사 출두요!"}, f"KR truncated key rewind: {p}")
    p = json.loads(sanitize_llm_output('{"nextActions": [{"text": "돌격", "risk": "HIGH",},], "x": {"마패": "영혼력",},}'))
    check(p["nextActions"][0]["text"] == "돌격" and p["x"]["마패"] == "영혼력", "KR trailing commas")
    check(stream_narration_prefix('{"narration": "\\uc0c1암벌') == "상암벌", "KR unicode escape streaming")
    phrase = "2002년 월드컵 붉은악마: 운명의 연장전 — 골든골!"
    check(phrase.encode("utf-8").decode("utf-8") == phrase, "UTF-8 round-trip")

    kr_stats = [{"id": "morale", "name": "붉은악마 사기"}, {"id": "stamina", "name": "불닭 지구력"},
                {"id": "shout_gauge", "name": "함성 게이지"}, {"id": "ref_caution", "name": "심판 경고도"}]
    check(resolve_stat_id("붉은악마 사기", kr_stats) == "morale", "KR tier2")
    check(resolve_stat_id("  붉은악마사기  ", kr_stats) == "morale", "KR tier2 whitespace")
    check(resolve_stat_id("지구력", kr_stats) == "stamina", "KR tier3")
    check(resolve_stat_id("마나", kr_stats) is None, "KR unknown")
    gen_stats = [dict(s, failAt="min") for s in kr_stats]
    check(resolve_free_text_stat("관중석 앞에서 함성 유도", gen_stats, "stamina") == "shout_gauge", "KR free text token")
    check(resolve_free_text_stat("그냥 달린다", gen_stats, "stamina") == "stamina", "KR free text -> perk")
    check(detect_lang("2002 Red Devils 월드컵 우승 신화") == "ko", "code-mixed -> ko")
    check(detect_lang("Monster Hunter low-rank hunt") == "en", "english -> en")
    pass_log("Korean UTF-8, Hangul field contracts, KR parser repair & stat resolution")


# -----------------------------------------------------------------------------
# 11. Procedural audio engine + composition tables (brief §L)
# -----------------------------------------------------------------------------
SCALE_DEFINITIONS = {
    "major_pentatonic": [0, 2, 4, 7, 9],
    "minor_pentatonic": [0, 3, 5, 7, 10],
    "natural_minor": [0, 2, 3, 5, 7, 8, 10],
    "phrygian": [0, 1, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "blues": [0, 3, 5, 6, 7, 10],
    "heroic_major": [0, 2, 4, 5, 7, 9, 11],
}
CHORD_QUALITY = {"maj": [0, 4, 7], "min": [0, 3, 7], "dom7": [0, 4, 7, 10]}
# (numeral, root semitone, quality)
CHORD_PROGRESSIONS = {
    "heroic_major": [("I", 0, "maj"), ("V", 7, "maj"), ("vi", 9, "min"), ("IV", 5, "maj")],
    "major_pentatonic": [("I", 0, "maj"), ("IV", 5, "maj"), ("I", 0, "maj"), ("V", 7, "maj")],
    "natural_minor": [("i", 0, "min"), ("VI", 8, "maj"), ("III", 3, "maj"), ("VII", 10, "maj")],
    "minor_pentatonic": [("i", 0, "min"), ("iv", 5, "min"), ("i", 0, "min"), ("v", 7, "min")],
    "phrygian": [("i", 0, "min"), ("II", 1, "maj"), ("i", 0, "min"), ("vii", 10, "min")],
    "dorian": [("i", 0, "min"), ("IV", 5, "maj"), ("i", 0, "min"), ("IV", 5, "maj")],
    "blues": [("I7", 0, "dom7"), ("IV7", 5, "dom7"), ("I7", 0, "dom7"), ("V7", 7, "dom7")],
}
BRIEF_PROGRESSIONS = {
    "heroic_major": "I–V–vi–IV", "major_pentatonic": "I–IV–I–V", "natural_minor": "i–VI–III–VII",
    "minor_pentatonic": "i–iv–i–v", "phrygian": "i–II–i–vii", "dorian": "i–IV–i–IV", "blues": "I7–IV7–I7–V7",
}
BLUES_12_BAR = [0, 0, 0, 0, 1, 1, 2, 2, 3, 1, 2, 3]  # indices into the blues chord table
PHRASE_BARS = 8


class Lcg:
    """Portable LCG (Numerical Recipes constants) seeded by rngSeed."""

    def __init__(self, seed: int):
        self.state = seed & 0xFFFFFFFF

    def next(self) -> int:
        self.state = (1664525 * self.state + 1013904223) & 0xFFFFFFFF
        return self.state >> 8


def expand_progression(scale: str) -> list:
    table = CHORD_PROGRESSIONS[scale]
    if scale == "blues":
        return [table[i] for i in BLUES_12_BAR]
    return [table[i % len(table)] for i in range(PHRASE_BARS)]


def compose_phrase(scale: str, seed: int) -> tuple:
    """Seeded weighted random walk on scale degrees: steps 70% / leaps 30%,
    chord tones on strong beats (1 & 3), phrase ends on root. Returns (notes, moves)."""
    degrees = SCALE_DEFINITIONS[scale]
    n = len(degrees)
    rng = Lcg(seed)
    pitch = lambda d: degrees[d % n] + 12 * (d // n)
    d = n  # start on root, one octave up (room to move both ways)
    notes, moves = [], []
    bars = expand_progression(scale)
    for b, (_, root, quality) in enumerate(bars):
        pcs = {(root + iv) % 12 for iv in CHORD_QUALITY[quality]}
        for beat in range(4):
            if b == len(bars) - 1 and beat == 3:
                d = min((x for x in range(0, 3 * n) if x % n == 0), key=lambda x: abs(x - d))
            elif beat in (0, 2):
                cands = [x for x in range(0, 3 * n) if pitch(x) % 12 in pcs]
                d = min(cands, key=lambda x: (abs(x - d), x))
            else:
                r = rng.next()
                size = 1 if r % 100 < 70 else 2 + (r >> 7) % 2
                step = size if (r >> 3) % 2 == 0 else -size
                nd = d + step
                if not (0 <= nd < 3 * n):
                    nd = d - step
                moves.append(abs(nd - d))
                d = nd
            notes.append(pitch(d))
    return notes, moves


def test_procedural_audio_engine(sessions: dict):
    def midi_to_freq(m: int) -> float:
        return 440.0 * (2.0 ** ((m - 69) / 12.0))

    check(round(midi_to_freq(69), 2) == 440.00 and round(midi_to_freq(60), 2) == 261.63, "equal temperament")
    for name, iv in SCALE_DEFINITIONS.items():
        freqs = [midi_to_freq(48 + s) for s in iv]
        check(len(freqs) >= 5 and all(a < b for a, b in zip(freqs, freqs[1:])), f"scale {name} ascending")
    check(sorted(SCALE_DEFINITIONS) == sorted(SCALES), "scale table covers the 7-scale enum")

    def pulse(t, f, duty=0.5):
        return 1.0 if (t * f) % 1.0 < duty else -1.0

    def triangle(t, f):
        return 2.0 * abs(2.0 * ((t * f) % 1.0) - 1.0) - 1.0

    reg = 0x7FFF
    noise = []
    for _ in range(100):
        bit = (reg ^ (reg >> 1)) & 1
        reg = (reg >> 1) | (bit << 14)
        noise.append((reg & 1) * 2.0 - 1.0)
    check(set(noise) == {-1.0, 1.0}, "LFSR noise toggles")
    for i in range(100):
        t = i / 44100
        check(-1.0 <= pulse(t, 440.0, 0.25) <= 1.0 and -1.0 <= triangle(t, 440.0) <= 1.0, "waveform bounds")
    check(2048 * 2 == 4096 and 40.0 <= 2048 / 44100 * 1000 <= 50.0, "AudioTrack buffer math")

    # Mixer: -6 dB duck and soft clip.
    duck = 10 ** (-6 / 20)
    check(abs(duck - 0.501) < 0.001, "BGM ducks -6 dB during SFX")
    soft_clip = lambda x: math.tanh(x)
    check(abs(soft_clip(3.0)) < 1.0 and abs(soft_clip(0.1) - 0.1) < 0.001, "soft clip bounded & transparent near 0")

    # Chord progression tables.
    for scale, table in CHORD_PROGRESSIONS.items():
        check("–".join(c[0] for c in table) == BRIEF_PROGRESSIONS[scale], f"{scale} progression matches brief")
        iv = set(SCALE_DEFINITIONS[scale])
        for numeral, root, quality in table:
            # Major pentatonic has no 4th degree, so the brief's IV chord is borrowed; the melody
            # still lands on shared chord tones (6th / root), which the melody-walk test enforces.
            if scale != "major_pentatonic":
                check(root in iv, f"{scale} chord {numeral} root {root} must be a scale tone")
            if scale in ("heroic_major", "natural_minor", "phrygian", "dorian"):
                tones = {(root + t) % 12 for t in CHORD_QUALITY[quality]}
                check(tones <= iv, f"{scale} chord {numeral} tones {sorted(tones)} must be diatonic")
        bars = expand_progression(scale)
        check(len(bars) == (12 if scale == "blues" else PHRASE_BARS), f"{scale} phrase length")
    # Melody walk.
    step_moves = []
    for scale in SCALES:
        for seed in range(40):
            notes, moves = compose_phrase(scale, seed)
            check(notes == compose_phrase(scale, seed)[0], "melody deterministic per seed")
            check(notes[-1] % 12 == 0, f"{scale} phrase must end on root")
            bars = expand_progression(scale)
            for b, (_, root, quality) in enumerate(bars):
                pcs = {(root + t) % 12 for t in CHORD_QUALITY[quality]}
                for beat in (0, 2):
                    check(notes[b * 4 + beat] % 12 in pcs, f"{scale} strong beat must be a chord tone")
            step_moves.extend(moves)
    ratio = sum(1 for m in step_moves if m == 1) / len(step_moves)
    check(0.62 <= ratio <= 0.78, f"melody step ratio {ratio:.2f} should be ~0.70")

    # Audio state machine with failAt-aware danger.
    def in_danger(stat: dict, value: int) -> bool:
        return value <= stat["dangerThreshold"] if stat["failAt"] == "min" else value >= stat["dangerThreshold"]

    def audio_state(stats: list, values: dict, status: str, tension: float) -> str:
        if status == "VICTORY":
            return "TRIUMPH"
        if status == "DEFEAT":
            return "DEFEAT"
        if any(in_danger(s, values[s["id"]]) for s in stats) or tension >= 0.7:
            return "HIGH_TENSION"
        return "EXPLORATION"

    st = [{"id": "hp", "failAt": "min", "dangerThreshold": 25}, {"id": "caution", "failAt": "max", "dangerThreshold": 85}]
    check(audio_state(st, {"hp": 80, "caution": 20}, "IN_PROGRESS", 0.3) == "EXPLORATION", "healthy")
    check(audio_state(st, {"hp": 25, "caution": 20}, "IN_PROGRESS", 0.3) == "HIGH_TENSION", "min breach")
    check(audio_state(st, {"hp": 80, "caution": 85}, "IN_PROGRESS", 0.3) == "HIGH_TENSION", "max breach")
    check(audio_state(st, {"hp": 80, "caution": 20}, "IN_PROGRESS", 0.75) == "HIGH_TENSION", "tension")
    check(audio_state(st, {"hp": 1, "caution": 99}, "VICTORY", 0.9) == "TRIUMPH", "victory overrides")
    check(audio_state(st, {"hp": 80, "caution": 20}, "DEFEAT", 0.0) == "DEFEAT", "defeat overrides")

    def bpm(base: int, state: str, delta: Optional[int] = None) -> int:
        fallback = {"HIGH_TENSION": 18, "TRIUMPH": 8, "DEFEAT": -24, "EXPLORATION": 0}
        return clamp(base + (delta if delta is not None else fallback[state]), 60, 160)

    check(bpm(132, "HIGH_TENSION") == 150 and bpm(150, "HIGH_TENSION") == 160 and bpm(70, "DEFEAT") == 60, "bpm clamp")

    # Replayed fixture sessions -> audio state per turn.
    expected = {
        "genesis_red_devils_2002.json": ["EXPLORATION", "EXPLORATION", "EXPLORATION"],
        "genesis_red_devils_2002_kr.json": ["EXPLORATION", "EXPLORATION", "EXPLORATION", "EXPLORATION"],
        "genesis_monster_hunter.json": ["HIGH_TENSION", "HIGH_TENSION", "EXPLORATION"],
        "genesis_joseon_cyber_exorcist.json": ["HIGH_TENSION", "HIGH_TENSION", "HIGH_TENSION"],
    }
    for fname, states in expected.items():
        gen = load_example(fname)["genesis"]
        actual = [audio_state(gen["stats"], s["values"], s["status"], s["tension"]) for s in sessions[fname]["states"]]
        check(actual == states, f"[{fname}] audio states {actual} != {states}")
    pass_log("Procedural audio (waveforms, mixer, 7 chord tables, seeded melody walk, failAt-aware state machine)")


# -----------------------------------------------------------------------------
# 12. Fixture discovery & validation
# -----------------------------------------------------------------------------
RAW_CONTEXT = {
    "raw_turn_response_sample.json": "raw_genesis_response_sample.json",
    "raw_turn_response_kr_sample.json": "raw_genesis_response_kr_sample.json",
    "raw_chapter_transition_kr_sample.json": "raw_genesis_response_kr_sample.json",
}


def validate_all_fixtures() -> dict:
    sessions = {}
    files = sorted(os.path.basename(p) for p in glob.glob(os.path.join(EXAMPLES_DIR, "*.json")))
    check(bool(files), "no fixtures found in examples/")
    found_transition, found_free_text = False, False
    for fname in files:
        data = load_example(fname)
        check(isinstance(data, dict), f"[{fname}] fixture root must be an object")
        if "genesis" in data:
            s = replay_composite(data, fname)
            sessions[fname] = s
            found_transition |= bool(s["clearedChapters"])
            found_free_text |= s["freeText"]
            pass_log(f"{fname}: composite replay OK ({len(s['outcomes'])} turns {s['outcomes']}, "
                     f"cleared={s['clearedChapters']}, freeText={s['freeText']}, {s['lang']})")
        elif "worldTitle" in data:
            lang = validate_genesis_v2(data, fname)
            pass_log(f"{fname}: GenesisResponse v2 ({lang})")
        elif "narration" in data or "statDeltas" in data:
            gen = load_example(RAW_CONTEXT[fname])
            lang = detect_lang(gen["worldTitle"])
            validate_turn_v2(data, [s["id"] for s in gen["stats"]], lang, fname)
            check_sprite_quality(data["sprite"], None, fname)
            pass_log(f"{fname}: TurnResponse v2 ({lang})")
        elif "chapterSummary" in data:
            gen = load_example(RAW_CONTEXT[fname])
            lang = detect_lang(gen["worldTitle"])
            validate_transition(data, [s["id"] for s in gen["stats"]], lang, fname)
            check_sprite_quality(data["sprite"], None, fname)
            pass_log(f"{fname}: ChapterTransitionResponse ({lang})")
        elif "epilogue" in data:
            lang = detect_lang(data["epilogue"])
            validate_epilogue(data, lang, fname)
            pass_log(f"{fname}: EpilogueResponse ({lang})")
        else:
            fail(f"[{fname}] unrecognized fixture shape: keys {list(data)}")
    check(found_transition, "at least one composite must include a chapter clear + ChapterTransition")
    check(found_free_text, "at least one composite must include a free-text action")
    for required in ["raw_chapter_transition_kr_sample.json", "raw_epilogue_kr_sample.json", "raw_epilogue_sample.json"]:
        check(required in files, f"missing required fixture {required}")
    return sessions


def test_schema_negative_cases():
    gen = load_example("raw_genesis_response_sample.json")
    ids = [s["id"] for s in gen["stats"]]
    turn = load_example("raw_turn_response_sample.json")

    def rejects(fn) -> bool:
        try:
            fn()
        except SystemExit:
            return True
        return False

    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        bad = dict(turn, status="IN_PROGRESS")
        check(rejects(lambda: validate_turn_v2(bad, ids, "en", "neg")), "TurnResponse with status must be rejected")
        reordered = {k: turn[k] for k in ["sprite"] + [k for k in turn if k != "sprite"]}
        check(rejects(lambda: validate_turn_v2(reordered, ids, "en", "neg")), "sprite not last must be rejected")
        bad_sprite = json.loads(json.dumps(turn))
        bad_sprite["sprite"]["palette"]["."] = "#000000"
        check(rejects(lambda: validate_turn_v2(bad_sprite, ids, "en", "neg")), "'.' palette key must be rejected")
        bad_arch = json.loads(json.dumps(turn))
        bad_arch["sprite"]["archetype"] = "spaceship"
        check(rejects(lambda: validate_turn_v2(bad_arch, ids, "en", "neg")), "unknown archetype must be rejected")
        bad_chip = json.loads(json.dumps(turn))
        bad_chip["nextActions"][0]["statId"] = "mana"
        check(rejects(lambda: validate_turn_v2(bad_chip, ids, "en", "neg")), "chip with unknown statId must be rejected")
        bad_sfx = dict(turn, sfx="victory")
        check(rejects(lambda: validate_turn_v2(bad_sfx, ids, "en", "neg")), "model-emitted victory sfx must be rejected")
        bad_gen = json.loads(json.dumps(gen))
        bad_gen["stats"][0]["dangerThreshold"] = 50
        check(rejects(lambda: validate_genesis_v2(bad_gen, "neg")), "dangerThreshold out of range must be rejected")
        bad_gen2 = json.loads(json.dumps(gen))
        bad_gen2["chapters"] = bad_gen2["chapters"][:2]
        check(rejects(lambda: validate_genesis_v2(bad_gen2, "neg")), "2 chapters must be rejected")
        comp = load_example("genesis_red_devils_2002.json")
        comp["turns"][0]["engine"]["progressDelta"] += 1
        check(rejects(lambda: replay_composite(comp, "neg")), "tampered engine block must be rejected")
    pass_log("Schema negative cases (status/statDeltas, field order, palette '.', archetype, chip statId, sfx, ranges, tamper)")


# -----------------------------------------------------------------------------
# Main Execution
# -----------------------------------------------------------------------------
def main():
    print("=" * 60)
    print(" PixelGenesis v2 Automated Specification Verification")
    print("=" * 60)
    test_adjudication_engine()
    test_sprite_pipeline()
    test_parser_resilience()
    sessions = validate_all_fixtures()
    test_schema_negative_cases()
    test_agsl_shader_compliance()
    test_korean_utf8_handling()
    test_procedural_audio_engine(sessions)
    print("=" * 60)
    print("\033[92mALL SPECIFICATION AND SCHEMA CHECKS PASSED SUCCESSFULLY!\033[0m")
    print("=" * 60)


if __name__ == "__main__":
    main()
