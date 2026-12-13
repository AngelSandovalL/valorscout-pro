"""Tests for the QuinnAD multi-row workbook and standard CSV matchup importers."""

from __future__ import annotations

from pathlib import Path

from src.db.init_db import get_connection, init_database
from src.scripts.import_quinnad_guide import import_quinnad_guides, parse_sheet_rows, _build_champion_lookup, _build_keystone_lookup
from src.scripts.seed_demo import _seed_static_subset


SAMPLE_CSV = """QuinnAD Season Matchup Guide,,,,,,
Champion,Difficulty,Keystone / Runes,Summoners,Start Item,Core Items,Playstyle & Tips
Darius,Easy,Phase Rush / Celerity,Flash / Ghost,Doran's Blade,Youmuu's -> Swifties,Hold Vault (E) strictly to cancel Darius E pull. Respect Ghost when pushed up.
Malphite,Extreme,Fleet Footwork,Flash / Teleport,Cull,Youmuu's -> LDR,Very hard post-6. Respect Malphite R cooldown and roam mid after pushing waves.
Camille,Medium,Press the Attack,Flash / Ignite,Doran's Blade,Youmuu's -> Collector,Cancel Camille E2 dash with your Vault (E) mid-air for a huge trade win.
Garen,2/10,Phase Rush,Flash / Ignite,Doran's Blade,Youmuu's -> Collector,Proc Phase Rush when he uses Q so he can never stick to you.
Random Header Note,N/A,,,,,
"""


def test_import_quinnad_csv_and_preserve_custom(tmp_path: Path):
    db_path = tmp_path / "quinnad_test.db"
    csv_file = tmp_path / "quinnad.csv"
    csv_file.write_text(SAMPLE_CSV, encoding="utf-8")

    init_database(db_path)
    with get_connection(db_path) as conn:
        _seed_static_subset(conn)

        res = import_quinnad_guides(conn, csv_path=csv_file, overwrite=False)
        assert res["parsed"] == 4
        assert res["inserted"] == 4
        assert res["preserved_existing"] == 0

        malph = conn.execute(
            "SELECT * FROM gold_matchup_guides WHERE my_champion_id = 133 AND enemy_champion_id = 54;"
        ).fetchone()
        assert malph is not None
        assert malph["difficulty_tier"] == "Hard"
        assert malph["recommended_keystone_id"] == 8021
        assert "Malphite R" in (malph["enemy_key_cooldowns"] or "")

        res2 = import_quinnad_guides(conn, csv_path=csv_file, overwrite=False)
        assert res2["inserted"] == 0
        assert res2["preserved_existing"] == 4

        res3 = import_quinnad_guides(conn, csv_path=csv_file, overwrite=True)
        assert res3["updated"] == 4


def test_parse_quinnad_multirow_workbook_format(tmp_path: Path):
    db_path = tmp_path / "quinnad_multirow.db"
    init_database(db_path)
    with get_connection(db_path) as conn:
        _seed_static_subset(conn)
        champ_lookup = _build_champion_lookup(conn)
        ks_lookup = _build_keystone_lookup(conn)

        rows = [
            ["THIS MATCHUP GUIDE CHANGED TO A WEBSITE:"],
            ["CHAMPION", "MATCHUP", "KEYSTONE", "BUILD (Updated Feb 2021)", "WHAT TO DO", "CLIPS"],
            ["AatroxAatrox", "Medium", "Phase Rush", "1) Kraken Slayer", "Hold Vault (E) for his dash. Respect level 6 ult.", "Clip 1"],
            ["", "", "", "2) Mortal Reminder", "", "Clip 2"],
            ["", "", "", "3) Infinity Edge", "", ""],
            ["", "", "", "5) Situational (Lord Doms)", "", ""],
            ["", "", "", "Primary Runes: Sorcery - Nimbus Cloak, Celerity", "", ""],
            ["DariusDarius", "Easy", "Phase Rush", "1) Kraken Slayer", "Never waste E before Darius uses E pull.", ""],
            ["", "", "", "2) Collector", "", ""],
        ]

        guides, _ = parse_sheet_rows(
            rows,
            champ_lookup=champ_lookup,
            keystone_lookup=ks_lookup,
            keystone_tab_notes={"phase rush": "Run Phase Rush to kite slows and melee gap-closers."},
        )
        assert len(guides) == 2
        aatrox = guides[0]
        assert aatrox["enemy_champion_id"] == 266
        assert aatrox["difficulty_tier"] == "Medium"
        assert aatrox["recommended_keystone_id"] == 8230
        assert aatrox["core_build_notes"] == "Kraken Slayer -> Mortal Reminder -> Infinity Edge"
        assert "Lord Doms" in aatrox["situational_items_notes"]
        assert "Sorcery" in aatrox["recommended_secondary_tree"]
        assert "Why Phase Rush (QuinnAD)" in aatrox["mid_game_plan"]
