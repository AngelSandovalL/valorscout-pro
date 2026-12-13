"""Import QuinnAD's Quinn Top matchup guide (.xlsx multi-tab workbook or .csv) into gold_matchup_guides.

Supports:
  1. QuinnAD's multi-row multi-tab Excel workbook ('Top Lane' + Keystone tabs),
     automatically handling doubled champion names ('AatroxAatrox'), multi-row
     item/rune blocks, and cross-referencing the Keystone philosophy tabs.
  2. Standard 1-row-per-champion CSV/XLSX matchup sheets for any champion.

Usage:
    python -m src.scripts.import_quinnad_guide --csv data/quinnad_guide.xlsx --dry-run
    python -m src.scripts.import_quinnad_guide --csv data/quinnad_guide.xlsx
    python -m src.scripts.import_quinnad_guide --csv data/quinnad_guide.xlsx --overwrite
"""

from __future__ import annotations

import argparse
import csv
import io
from pathlib import Path
import re
import sqlite3
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

import requests

from src.config import DEFAULT_DB_PATH
from src.db.init_db import get_connection, init_database
from src.db.repository import upsert_matchup_guide


QUINNAD_SHEET_ID = "16toE_aWFB3Mk_lOBQ3xTSrr87VUb8OlgABGmOSjlC3E"
QUINNAD_XLSX_URL = (
    f"https://docs.google.com/spreadsheets/d/{QUINNAD_SHEET_ID}/export?format=xlsx"
)
QUINNAD_CSV_FALLBACK_URLS = (
    f"https://docs.google.com/spreadsheets/d/{QUINNAD_SHEET_ID}/export?format=csv",
    f"https://docs.google.com/spreadsheets/d/{QUINNAD_SHEET_ID}/gviz/tq?tqx=out:csv",
)

CHAMPION_ALIASES: dict[str, str] = {
    "gp": "gangplank",
    "morde": "mordekaiser",
    "tk": "tahmkench",
    "tahm": "tahmkench",
    "mundo": "drmundo",
    "drmundo": "drmundo",
    "cho": "chogath",
    "voli": "volibear",
    "malph": "malphite",
    "renek": "renekton",
    "vlad": "vladimir",
    "cass": "cassiopeia",
    "cassio": "cassiopeia",
    "heimer": "heimerdinger",
    "donger": "heimerdinger",
    "ww": "warwick",
    "j4": "jarvaniv",
    "jarvan": "jarvaniv",
    "tf": "twistedfate",
    "asol": "aurelionsol",
    "mf": "missfortune",
    "yi": "masteryi",
    "panth": "pantheon",
    "naut": "nautilus",
    "kass": "kassadin",
    "kat": "katarina",
    "lb": "leblanc",
    "sej": "sejuani",
    "trynd": "tryndamere",
    "tryn": "tryndamere",
    "wu": "wukong",
    "monkeyking": "wukong",
    "nunu": "nunuwillump",
    "renata": "renataglasc",
    "ksante": "ksante",
    "belveth": "belveth",
    "kaisa": "kaisa",
    "khazix": "khazix",
    "kogmaw": "kogmaw",
    "reksai": "reksai",
    "velkoz": "velkoz",
}

KEYSTONE_ALIASES: dict[str, str] = {
    "pta": "press the attack",
    "press the attack": "press the attack",
    "fleet": "fleet footwork",
    "ff": "fleet footwork",
    "fleet footwork": "fleet footwork",
    "phase": "phase rush",
    "pr": "phase rush",
    "phase rush": "phase rush",
    "elec": "electrocute",
    "electrocute": "electrocute",
    "lt": "lethal tempo",
    "lethal": "lethal tempo",
    "lethal tempo": "lethal tempo",
    "hob": "hail of blades",
    "hail of blades": "hail of blades",
    "fs": "first strike",
    "first strike": "first strike",
    "glacial": "glacial augment",
    "glacial augment": "glacial augment",
    "grasp": "grasp of the undying",
    "grasp of the undying": "grasp of the undying",
    "conq": "conqueror",
    "conqueror": "conqueror",
    "aery": "summon aery",
    "comet": "arcane comet",
    "dh": "dark harvest",
    "dark harvest": "dark harvest",
    "aftershock": "aftershock",
}


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _dedupe_doubled_text(text: str) -> str:
    """Fix Google Sheets image+label artifacts like 'AatroxAatrox' or 'Dr. MundoDr. Mundo'."""
    s = (text or "").strip()
    if len(s) >= 4 and len(s) % 2 == 0:
        half = len(s) // 2
        if s[:half].lower() == s[half:].lower():
            return s[:half].strip()
    # Also handle whitespace-separated duplicates like 'Aatrox Aatrox'
    parts = s.split()
    if len(parts) >= 2 and len(parts) % 2 == 0:
        half_p = len(parts) // 2
        if [p.lower() for p in parts[:half_p]] == [p.lower() for p in parts[half_p:]]:
            return " ".join(parts[:half_p])
    return s


def _normalize_difficulty(raw: str) -> str:
    val = (raw or "").strip().lower()
    if not val:
        return "Medium"

    num_match = re.search(r"\b(\d+(?:\.\d+)?)\b", val)
    if num_match and not any(
        w in val for w in ("easy", "medium", "hard", "extreme", "free", "dodge", "even", "skill")
    ):
        num = float(num_match.group(1))
        if num <= 3.5:
            return "Easy"
        if num <= 6.5:
            return "Medium"
        return "Hard"

    if any(
        w in val
        for w in ("extreme", "impossible", "dodge", "nightmare", "very hard", "hard", "unplayable", "ban", "major", "severe")
    ):
        return "Hard"
    if any(w in val for w in ("free", "very easy", "easy", "favored", "minor", "trivial")):
        return "Easy"
    return "Medium"


def _build_champion_lookup(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT champion_id, champion_key, name FROM dim_champions;").fetchall()
    lookup: dict[str, int] = {}
    for r in rows:
        cid = int(r["champion_id"])
        lookup[_norm(r["name"])] = cid
        lookup[_norm(r["champion_key"])] = cid
    for alias, target in CHAMPION_ALIASES.items():
        if target in lookup:
            lookup[alias] = lookup[target]
    return lookup


def _build_keystone_lookup(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT rune_id, name FROM dim_runes WHERE is_keystone = 1;").fetchall()
    return {r["name"].lower(): int(r["rune_id"]) for r in rows}


def _match_keystone(raw_text: str, keystone_lookup: dict[str, int]) -> int | None:
    txt = (raw_text or "").lower()
    if not txt:
        return None
    for name, rid in sorted(keystone_lookup.items(), key=lambda x: len(x[0]), reverse=True):
        if name in txt:
            return rid
    for alias, canonical in sorted(KEYSTONE_ALIASES.items(), key=lambda x: len(x[0]), reverse=True):
        if re.search(rf"\b{re.escape(alias)}\b", txt) and canonical in keystone_lookup:
            return keystone_lookup[canonical]
    return None


def _match_champion(raw_name: str, champ_lookup: dict[str, int]) -> int | None:
    cleaned = _dedupe_doubled_text(raw_name)
    if not cleaned:
        return None
    cleaned = re.sub(r"\s*\([^)]*\)", "", cleaned).strip()
    key = _norm(cleaned)
    if key in champ_lookup:
        return champ_lookup[key]
    # Also check doubled normalized key (e.g. 'drmundodrmundo')
    if len(key) >= 4 and len(key) % 2 == 0 and key[: len(key) // 2] == key[len(key) // 2 :]:
        half_key = key[: len(key) // 2]
        if half_key in champ_lookup:
            return champ_lookup[half_key]
    return None


def _extract_danger_cooldowns(notes_text: str) -> str:
    """Pull key Vault (E), level-6, and enemy cooldown warnings for the red loading-screen box."""
    if not notes_text:
        return ""
    keywords = (
        "vault",
        "cancel",
        "cooldown",
        "cd",
        "lvl 6",
        "level 6",
        "post 6",
        "post-6",
        "ult",
        "ghost",
        "flash",
        "don't e",
        "dont e",
        "never e",
        "hold e",
        "save e",
        "use e",
        "your e",
        "respect",
        "blind",
        "q him",
        "q her",
        "one shot",
        "all-in",
        "all in",
    )
    sentences = re.split(r"(?<=[.!?])\s+|\n+", notes_text)
    picked: list[str] = []
    for sent in sentences:
        s = sent.strip()
        if len(s) < 12:
            continue
        if any(kw in s.lower() for kw in keywords):
            picked.append(f"• {s}")
            if len(picked) >= 3:
                break
    return "\n".join(picked)


def _extract_keystone_tab_notes(all_sheets: dict[str, list[list[str]]]) -> dict[str, str]:
    """Extract concise 'when to take this keystone' summaries from QuinnAD's keystone tabs."""
    notes_by_keystone: dict[str, str] = {}
    for tab_name, rows in all_sheets.items():
        low = tab_name.strip().lower()
        canonical = None
        for alias, target in KEYSTONE_ALIASES.items():
            if alias in low:
                canonical = target
                break
        if not canonical:
            continue

        # Collect meaningful text lines (skip pure URLs and title line)
        lines: list[str] = []
        for row in rows[1:]:
            joined = " ".join(c.strip() for c in row if c and c.strip())
            if not joined or joined.lower().startswith("http"):
                continue
            if len(joined) >= 12:
                lines.append(joined)
        if lines:
            # Keep the concise bullet highlights (up to 4 lines / ~420 chars)
            summary = " ".join(lines[:4])
            if len(summary) > 420:
                summary = summary[:417].rstrip() + "..."
            notes_by_keystone[canonical] = summary
    return notes_by_keystone


def _is_quinnad_multirow_format(header_row: list[str]) -> bool:
    joined = " | ".join((c or "").strip().lower() for c in header_row)
    return "champion" in joined and "matchup" in joined and "keystone" in joined and "what to do" in joined


def _parse_quinnad_multirow_sheet(
    rows: list[list[str]],
    header_idx: int,
    champ_lookup: dict[str, int],
    keystone_lookup: dict[str, int],
    keystone_tab_notes: dict[str, str],
    my_champion_id: int = 133,
    my_role: str = "TOP",
) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse QuinnAD's multi-row-per-champion 'Top Lane' sheet cleanly."""
    header = [c.strip().lower() for c in rows[header_idx]]

    def _find_col(*keywords: str, default: int) -> int:
        for i, h in enumerate(header):
            if any(kw in h for kw in keywords):
                return i
        return default

    c_champ = _find_col("champion", default=0)
    c_diff = _find_col("matchup", "difficulty", default=1)
    c_ks = _find_col("keystone", default=2)
    c_build = _find_col("build", default=3)
    c_notes = _find_col("what to do", "notes", default=4)

    def _get(row: list[str], idx: int) -> str:
        return row[idx].strip() if idx < len(row) and row[idx] else ""

    # Group contiguous rows belonging to each champion
    blocks: list[dict[str, Any]] = []
    skipped: list[str] = []
    seen_enemies: set[int] = set()
    current: dict[str, Any] | None = None

    for row in rows[header_idx + 1 :]:
        raw_champ = _get(row, c_champ)
        if raw_champ:
            enemy_id = _match_champion(raw_champ, champ_lookup)
            if enemy_id is not None and enemy_id != my_champion_id and enemy_id not in seen_enemies:
                seen_enemies.add(enemy_id)
                current = {
                    "enemy_id": enemy_id,
                    "enemy_name": _dedupe_doubled_text(raw_champ),
                    "difficulty": _get(row, c_diff),
                    "keystone": _get(row, c_ks),
                    "build_lines": [],
                    "note_lines": [],
                }
                blocks.append(current)
            else:
                current = None
                if enemy_id is None and len(raw_champ) < 35:
                    skipped.append(_dedupe_doubled_text(raw_champ))
                continue

        if current is None:
            continue

        # Continuation row (or first row) data
        if not current["difficulty"]:
            current["difficulty"] = _get(row, c_diff)
        ks_cell = _get(row, c_ks)
        if ks_cell and ks_cell not in current["keystone"]:
            current["keystone"] = (
                f"{current['keystone']} / {ks_cell}".strip(" /")
                if current["keystone"]
                else ks_cell
            )

        b_line = _get(row, c_build)
        if b_line:
            current["build_lines"].append(b_line)

        n_line = _get(row, c_notes)
        if n_line:
            current["note_lines"].append(n_line)

    guides: list[dict[str, Any]] = []
    for blk in blocks:
        core_items: list[str] = []
        situational_lines: list[str] = []
        rune_lines: list[str] = []
        summoner_text = ""
        starter_text = ""

        for line in blk["build_lines"]:
            low = line.lower()
            if "primary rune" in low or "secondary rune" in low or "rune" in low or "shard" in low:
                rune_lines.append(line)
            elif "summoner" in low or any(
                s in low for s in ("ignite", "teleport", "exhaust", "cleanse", "ghost", "barrier")
            ) and len(line) < 50:
                summoner_text = line
            elif "start" in low or any(s in low for s in ("doran", "cull", "long sword")) and len(line) < 45:
                starter_text = line
            elif "situational" in low or line.startswith("5)") or line.startswith("6)"):
                situational_lines.append(re.sub(r"^\d+\)\s*", "", line))
            elif re.match(r"^[1-4]\)\s*", line):
                core_items.append(re.sub(r"^\d+\)\s*", "", line))
            else:
                situational_lines.append(line)

        # If items weren't numbered 1)-4) (e.g. Cho'Gath), promote non-situational lines into core_items
        if not core_items and situational_lines:
            promoted = [l for l in situational_lines if "situational" not in l.lower()]
            if promoted:
                core_items = promoted[:4]
                situational_lines = [l for l in situational_lines if l not in core_items]

        what_to_do = "\n\n".join(blk["note_lines"]).strip()
        ks_id = _match_keystone(blk["keystone"], keystone_lookup)

        # Look up matching keystone philosophy from QuinnAD's Keystone tabs
        ks_philosophy = ""
        low_ks = (blk["keystone"] or "").lower()
        for alias, canonical in KEYSTONE_ALIASES.items():
            if alias in low_ks and canonical in keystone_tab_notes:
                ks_philosophy = f"Why {canonical.title()} (QuinnAD): {keystone_tab_notes[canonical]}"
                break

        secondary_summary = " | ".join(rune_lines) if rune_lines else ""
        raw_diff_label = blk["difficulty"] or "Medium"

        mid_plan_parts = []
        if ks_philosophy:
            mid_plan_parts.append(ks_philosophy)
        mid_plan_parts.append(
            "Lv 6–13 Tempo: Shove cannon waves and use Behind Enemy Lines (R) to impact mid lane, "
            "enemy jungle camps, and Grubs/Herald skirmishes."
        )

        guides.append(
            {
                "my_champion_id": my_champion_id,
                "my_role": my_role,
                "enemy_champion_id": blk["enemy_id"],
                "enemy_raw_name": blk["enemy_name"],
                "difficulty_tier": _normalize_difficulty(raw_diff_label),
                "enemy_key_cooldowns": _extract_danger_cooldowns(what_to_do),
                "recommended_keystone_id": ks_id,
                "recommended_secondary_tree": secondary_summary,
                "recommended_summoners": summoner_text or "Flash / Ignite",
                "recommended_starting_item": starter_text or "Doran's Blade",
                "early_game_plan": (
                    f"[QuinnAD Guide · {raw_diff_label}]\n{what_to_do}"
                    if what_to_do
                    else f"[QuinnAD Guide · {raw_diff_label}] Keystone: {blk['keystone'] or 'Flexible'}"
                ),
                "mid_game_plan": "\n\n".join(mid_plan_parts),
                "late_game_plan": (
                    "Apply side-lane pressure opposite the active objective, pull your lane opponent to match, "
                    "then rotate first with R to force a 5v4."
                ),
                "core_build_notes": " -> ".join(core_items) if core_items else "",
                "situational_items_notes": " | ".join(situational_lines),
            }
        )

    return guides, skipped


def _detect_columns(rows: list[list[str]], champ_lookup: dict[str, int]) -> tuple[int, dict[str, int]]:
    """Auto-detect header row and column indices for generic 1-row-per-champion CSV sheets."""
    header_keywords = {
        "champion": ("champion", "enemy", "opponent", "champ"),
        "difficulty": ("difficulty", "matchup", "threat", "rating", "tier"),
        "keystone": ("keystone", "primary rune", "rune", "runes"),
        "secondary": ("secondary", "sub rune", "shards", "minor"),
        "summoners": ("summoner", "spells", "summs", "summ"),
        "starter": ("start", "starting", "starter"),
        "items": ("item", "build", "core", "rush"),
        "cooldowns": ("cooldown", "ability", "danger", "respect", "watch out", "vault"),
        "notes": ("what to do", "note", "tip", "playstyle", "strategy", "guide", "how to", "lane", "gameplay"),
    }

    best_header_idx = 0
    best_score = -1
    best_map: dict[str, int] = {}

    for row_idx, row in enumerate(rows[:15]):
        col_map: dict[str, int] = {}
        score = 0
        for col_idx, cell in enumerate(row):
            c = (cell or "").strip().lower()
            if not c:
                continue
            for field, kws in header_keywords.items():
                if field in col_map:
                    continue
                if any(kw in c for kw in kws):
                    col_map[field] = col_idx
                    score += 1
                    break
        if score > best_score:
            best_score = score
            best_header_idx = row_idx
            best_map = col_map

    if "champion" not in best_map and rows:
        max_cols = max(len(r) for r in rows[:50])
        best_c_col = 0
        best_hits = -1
        for col_idx in range(max_cols):
            hits = sum(
                1
                for r in rows[:60]
                if col_idx < len(r) and _match_champion(r[col_idx], champ_lookup) is not None
            )
            if hits > best_hits:
                best_hits = hits
                best_c_col = col_idx
        best_map["champion"] = best_c_col

    return best_header_idx, best_map


def parse_sheet_rows(
    rows: list[list[str]],
    champ_lookup: dict[str, int],
    keystone_lookup: dict[str, int],
    keystone_tab_notes: dict[str, str] | None = None,
    my_champion_id: int = 133,
    my_role: str = "TOP",
    source_tag: str = "QuinnAD Guide",
) -> tuple[list[dict[str, Any]], list[str]]:
    """Convert CSV or XLSX rows into gold_matchup_guides payloads."""
    header_idx, col_map = _detect_columns(rows, champ_lookup)
    header_row = rows[header_idx] if header_idx < len(rows) else []

    if _is_quinnad_multirow_format(header_row):
        return _parse_quinnad_multirow_sheet(
            rows=rows,
            header_idx=header_idx,
            champ_lookup=champ_lookup,
            keystone_lookup=keystone_lookup,
            keystone_tab_notes=keystone_tab_notes or {},
            my_champion_id=my_champion_id,
            my_role=my_role,
        )

    def _cell(row: list[str], field: str) -> str:
        idx = col_map.get(field)
        if idx is None or idx >= len(row):
            return ""
        return (row[idx] or "").strip()

    mapped_indices = set(col_map.values())
    guides: list[dict[str, Any]] = []
    skipped: list[str] = []
    seen_enemies: set[int] = set()

    for row in rows[header_idx + 1 :]:
        raw_champ = _cell(row, "champion")
        if not raw_champ:
            continue
        enemy_id = _match_champion(raw_champ, champ_lookup)
        if enemy_id is None or enemy_id == my_champion_id or enemy_id in seen_enemies:
            if enemy_id is None and len(raw_champ) < 28:
                skipped.append(_dedupe_doubled_text(raw_champ))
            continue
        seen_enemies.add(enemy_id)

        raw_diff = _cell(row, "difficulty")
        raw_keystone = _cell(row, "keystone")
        raw_secondary = _cell(row, "secondary")
        raw_summs = _cell(row, "summoners")
        raw_starter = _cell(row, "starter")
        raw_items = _cell(row, "items")
        raw_cooldowns = _cell(row, "cooldowns")
        raw_notes = _cell(row, "notes")

        extra_notes: list[str] = []
        for idx, val in enumerate(row):
            if idx in mapped_indices:
                continue
            txt = (val or "").strip()
            if len(txt) >= 18:
                col_title = header_row[idx].strip() if idx < len(header_row) and header_row[idx].strip() else ""
                extra_notes.append(f"{col_title}: {txt}" if col_title else txt)

        early_parts = [p for p in [raw_notes, *extra_notes] if p]
        early_text = "\n\n".join(early_parts).strip()

        secondary_text = raw_secondary
        if not secondary_text and raw_keystone and len(raw_keystone) > 22:
            secondary_text = raw_keystone

        cooldowns_text = raw_cooldowns or _extract_danger_cooldowns(early_text)

        guides.append(
            {
                "my_champion_id": my_champion_id,
                "my_role": my_role,
                "enemy_champion_id": enemy_id,
                "enemy_raw_name": _dedupe_doubled_text(raw_champ),
                "difficulty_tier": _normalize_difficulty(raw_diff),
                "enemy_key_cooldowns": cooldowns_text,
                "recommended_keystone_id": _match_keystone(raw_keystone, keystone_lookup),
                "recommended_secondary_tree": secondary_text,
                "recommended_summoners": raw_summs or "Flash / Ignite",
                "recommended_starting_item": raw_starter or "Doran's Blade",
                "early_game_plan": (
                    f"[{source_tag}]\n{early_text}" if early_text else f"[{source_tag}] Difficulty: {raw_diff or 'Medium'}"
                ),
                "mid_game_plan": (
                    "Push cannon waves past Lv 6 and use Behind Enemy Lines (R) to impact mid lane, "
                    "enemy jungle camps, and Grubs/Herald skirmishes."
                ),
                "late_game_plan": (
                    "Apply side-lane pressure opposite the active objective, pull your lane opponent to match, "
                    "then rotate first with R to force a 5v4."
                ),
                "core_build_notes": raw_items,
                "situational_items_notes": "",
            }
        )

    return guides, skipped


def _col_letters_to_index(cell_ref: str) -> int:
    letters = re.match(r"^([A-Za-z]+)", cell_ref or "")
    if not letters:
        return 0
    idx = 0
    for ch in letters.group(1).upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _parse_xlsx_sheets(content: bytes) -> dict[str, list[list[str]]]:
    """Read all tabs of an .xlsx workbook using Python stdlib only."""
    ns_main = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    ns_rel = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

    sheets: dict[str, list[list[str]]] = {}
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f"{ns_main}si"):
                parts = [t.text or "" for t in si.iter(f"{ns_main}t")]
                shared_strings.append("".join(parts))

        rel_map: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in zf.namelist():
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rels_root:
                rid = rel.attrib.get("Id", "")
                target = rel.attrib.get("Target", "").lstrip("/")
                if not target.startswith("xl/"):
                    target = f"xl/{target}"
                rel_map[rid] = target

        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        for sheet_el in wb_root.findall(f".//{ns_main}sheet"):
            name = sheet_el.attrib.get("name", "Sheet")
            rid = sheet_el.attrib.get(f"{ns_rel}id", "")
            path = rel_map.get(rid)
            if not path or path not in zf.namelist():
                continue

            ws_root = ET.fromstring(zf.read(path))
            parsed_rows: list[list[str]] = []
            for row_el in ws_root.findall(f".//{ns_main}sheetData/{ns_main}row"):
                row_cells: dict[int, str] = {}
                max_col = -1
                for c_el in row_el.findall(f"{ns_main}c"):
                    col_idx = _col_letters_to_index(c_el.attrib.get("r", "A1"))
                    c_type = c_el.attrib.get("t", "")
                    val = ""
                    if c_type == "s":
                        v_el = c_el.find(f"{ns_main}v")
                        if v_el is not None and v_el.text is not None:
                            s_idx = int(v_el.text)
                            val = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                    elif c_type == "inlineStr":
                        val = "".join(t.text or "" for t in c_el.iter(f"{ns_main}t"))
                    else:
                        v_el = c_el.find(f"{ns_main}v")
                        if v_el is not None and v_el.text is not None:
                            val = v_el.text
                    if val.strip():
                        row_cells[col_idx] = val.strip()
                        if col_idx > max_col:
                            max_col = col_idx
                if max_col >= 0:
                    parsed_rows.append([row_cells.get(i, "") for i in range(max_col + 1)])
            sheets[name] = parsed_rows

    return sheets


def _score_rows_for_champions(rows: list[list[str]], champ_lookup: dict[str, int]) -> int:
    seen: set[int] = set()
    for row in rows[:500]:
        for cell in row[:4]:
            cid = _match_champion(cell, champ_lookup)
            if cid is not None:
                seen.add(cid)
                break
    return len(seen)


def _pick_best_sheet(
    sheets: dict[str, list[list[str]]],
    champ_lookup: dict[str, int],
    sheet_name: str | None,
) -> tuple[list[list[str]], str, dict[str, list[list[str]]]]:
    tab_names = list(sheets.keys())
    if sheet_name:
        for name in tab_names:
            if name.lower() == sheet_name.lower() or sheet_name.lower() in name.lower():
                return sheets[name], name, sheets
        raise ValueError(f"Sheet '{sheet_name}' not found. Available tabs: {tab_names}")

    best_tab = tab_names[0]
    best_hits = -1
    for name, rows in sheets.items():
        hits = _score_rows_for_champions(rows, champ_lookup)
        if hits > best_hits:
            best_hits = hits
            best_tab = name
    return sheets[best_tab], best_tab, sheets


def fetch_sheet_rows(
    champ_lookup: dict[str, int],
    url: str | None = None,
    csv_path: Path | None = None,
    sheet_name: str | None = None,
) -> tuple[list[list[str]], str, dict[str, list[list[str]]]]:
    """Fetch CSV or multi-tab XLSX and return (selected_rows, selected_tab_name, all_sheets)."""
    if csv_path is not None:
        raw_bytes = csv_path.read_bytes()
        if csv_path.suffix.lower() == ".xlsx":
            sheets = _parse_xlsx_sheets(raw_bytes)
            return _pick_best_sheet(sheets, champ_lookup, sheet_name)
        raw_text = raw_bytes.decode("utf-8-sig", errors="replace")
        rows = [r for r in csv.reader(io.StringIO(raw_text)) if any((c or "").strip() for c in r)]
        return rows, csv_path.name, {csv_path.name: rows}

    urls_to_try = [url] if url else [QUINNAD_XLSX_URL, *QUINNAD_CSV_FALLBACK_URLS]
    last_err: Exception | None = None

    for target_url in urls_to_try:
        try:
            resp = requests.get(target_url, timeout=30)
            resp.raise_for_status()
            content = resp.content
            if content[:2] == b"PK":
                sheets = _parse_xlsx_sheets(content)
                if sheets:
                    return _pick_best_sheet(sheets, champ_lookup, sheet_name)
            raw_text = content.decode("utf-8-sig", errors="replace")
            rows = [r for r in csv.reader(io.StringIO(raw_text)) if any((c or "").strip() for c in r)]
            if rows:
                return rows, "CSV", {"CSV": rows}
        except Exception as exc:
            last_err = exc
            continue

    raise RuntimeError(
        f"Could not download QuinnAD sheet ({last_err}). "
        "Download it as .xlsx/.csv and pass `--csv data/quinnad_guide.xlsx`."
    )


def import_quinnad_guides(
    conn: sqlite3.Connection,
    url: str | None = None,
    csv_path: Path | None = None,
    sheet_name: str | None = None,
    my_champion_name: str = "Quinn",
    my_role: str = "TOP",
    overwrite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    champ_lookup = _build_champion_lookup(conn)
    keystone_lookup = _build_keystone_lookup(conn)

    my_champ_id = _match_champion(my_champion_name, champ_lookup)
    if my_champ_id is None:
        raise RuntimeError(
            f"Champion '{my_champion_name}' not found in dim_champions. "
            "Run `python -m src.scripts.run_etl --sync-static` first."
        )

    rows, selected_tab, all_sheets = fetch_sheet_rows(
        champ_lookup=champ_lookup,
        url=url,
        csv_path=csv_path,
        sheet_name=sheet_name,
    )
    keystone_tab_notes = _extract_keystone_tab_notes(all_sheets)

    guides, skipped = parse_sheet_rows(
        rows,
        champ_lookup=champ_lookup,
        keystone_lookup=keystone_lookup,
        keystone_tab_notes=keystone_tab_notes,
        my_champion_id=my_champ_id,
        my_role=my_role.upper(),
    )

    existing_enemies = {
        int(r[0])
        for r in conn.execute(
            "SELECT enemy_champion_id FROM gold_matchup_guides WHERE my_champion_id = ? AND my_role = ?;",
            (my_champ_id, my_role.upper()),
        ).fetchall()
    }

    inserted = 0
    updated = 0
    preserved = 0

    for g in guides:
        enemy_id = g["enemy_champion_id"]
        already_exists = enemy_id in existing_enemies
        if already_exists and not overwrite:
            preserved += 1
            continue
        if not dry_run:
            upsert_matchup_guide(conn, g)
        if already_exists:
            updated += 1
        else:
            inserted += 1

    return {
        "selected_tab": selected_tab,
        "all_tabs": list(all_sheets.keys()),
        "keystone_tabs_parsed": sorted(keystone_tab_notes.keys()),
        "parsed": len(guides),
        "inserted": inserted,
        "updated": updated,
        "preserved_existing": preserved,
        "skipped_rows": skipped[:15],
        "sample": guides[:6],
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import QuinnAD's Google Sheet / XLSX matchup guide into gold_matchup_guides."
    )
    parser.add_argument("--url", type=str, default=None, help="Optional custom Google Sheet export URL.")
    parser.add_argument("--csv", type=Path, default=None, help="Local CSV or XLSX file path (e.g. data/quinnad_guide.xlsx).")
    parser.add_argument("--sheet", type=str, default=None, help="Optional workbook tab name (auto-detected if omitted).")
    parser.add_argument("--champion", type=str, default="Quinn", help="My champion name (default: Quinn).")
    parser.add_argument("--role", type=str, default="TOP", help="Role/Lane (default: TOP).")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing matchup guides for this champion/role.")
    parser.add_argument("--dry-run", action="store_true", help="Parse and preview without writing to SQLite.")
    parser.add_argument("--inspect", action="store_true", help="Print workbook tabs, detected headers & first 6 rows.")
    args = parser.parse_args()

    init_database(DEFAULT_DB_PATH)
    with get_connection(DEFAULT_DB_PATH) as conn:
        if args.inspect:
            champ_lookup = _build_champion_lookup(conn)
            rows, selected_tab, all_sheets = fetch_sheet_rows(
                champ_lookup=champ_lookup,
                url=args.url,
                csv_path=args.csv,
                sheet_name=args.sheet,
            )
            print(f"Workbook tabs ({len(all_sheets)}): {list(all_sheets.keys())}")
            h_idx, col_map = _detect_columns(rows, champ_lookup)
            print(f"Selected tab         : {selected_tab} ({len(rows)} rows)")
            print(f"Detected header row  : #{h_idx} -> {rows[h_idx] if h_idx < len(rows) else []}")
            print(f"Multi-row QuinnAD?   : {_is_quinnad_multirow_format(rows[h_idx] if h_idx < len(rows) else [])}")
            print(f"Detected column map  : {col_map}")
            return

        res = import_quinnad_guides(
            conn,
            url=args.url,
            csv_path=args.csv,
            sheet_name=args.sheet,
            my_champion_name=args.champion,
            my_role=args.role,
            overwrite=args.overwrite,
            dry_run=args.dry_run,
        )

    mode = "[DRY RUN] " if args.dry_run else ""
    print(f"{mode}QuinnAD Matchup Guide Import Summary:")
    print(f"  Workbook tabs      : {res['all_tabs']} (selected: '{res['selected_tab']}')")
    print(f"  Keystone tabs used : {res['keystone_tabs_parsed']}")
    print(f"  Parsed matchups    : {res['parsed']}")
    print(f"  Inserted new       : {res['inserted']}")
    print(f"  Updated existing   : {res['updated']}")
    print(f"  Preserved existing : {res['preserved_existing']} (use --overwrite to replace)")
    if res["sample"]:
        print("\nSample parsed matchups:")
        for s in res["sample"]:
            print(
                f"  - vs {s['enemy_raw_name']:<14} | {s['difficulty_tier']:<6} | "
                f"Build: {(s['core_build_notes'] or '—')[:48]}"
            )
            if s.get("recommended_secondary_tree"):
                print(f"      Runes: {s['recommended_secondary_tree'][:85]}")
    if res["skipped_rows"]:
        print(f"\nIgnored non-champion rows: {res['skipped_rows']}")


if __name__ == "__main__":
    main()
