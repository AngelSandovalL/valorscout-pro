"""Insert custom user-curated matchup guides into gold_matchup_guides."""

from __future__ import annotations

import argparse

from src.config import DEFAULT_DB_PATH
from src.db.init_db import get_connection, init_database
from src.db.repository import upsert_matchup_guide
from src.scripts.import_quinnad_guide import (
    _build_champion_lookup,
    _build_keystone_lookup,
    _match_champion,
    _match_keystone,
)


CUSTOM_GUIDES = [
    {
        "my_champion": "Quinn",
        "my_role": "BOTTOM",
        "enemy_champion": "Caitlyn",
        "difficulty_tier": "Medium",
        "keystone": "Electrocute",
        "recommended_secondary_tree": "Precision",
        "recommended_summoners": "Flash / Ignite",
        "recommended_starting_item": "Doran's Blade (or Doran's Shield vs. double-poke like Caitlyn + Morgana/Lux)",
        "enemy_key_cooldowns": (
            "• Caitlyn 650 Range & Headshot: Never sacrifice your HP bar for contested CS early.\n"
            "• Caitlyn E (90 Caliber Net) & W (Traps): Punish every positioning mistake — once E is down or she eats a support hook, she dies.\n"
            "• Pairing Alert (vs. Morgana/Lux/Zyra): Respect root -> Caitlyn W trap chain; if enemy has Morgana Black Shield (26s CD), bait shield first then all-in."
        ),
        "early_game_plan": (
            "• Farm safe — lose the minions you have to lose, but DO NOT lose health (Doran's Shield works great into double-poke like Caitlyn + Morgana).\n"
            "• Punish every mistake she makes with quick Electrocute burst.\n"
            "• If your support has a hook, play aggressive whenever they land the hook — the 2nd trade is a free kill with Ignite + Electrocute.\n"
            "• Don't trade 1-for-1 after winning a kill: back off cleanly instead of chasing into support root/traps and handing free kill gold back to Caitlyn."
        ),
        "mid_game_plan": (
            "Stick to burst AD/Lethality/Crit items with Electrocute (Hubris / Stormrazor -> LDR -> IE; avoid BotRK with Electrocute). "
            "Boots rule: stay on Tier 1 Boots to accelerate damage spikes thanks to Quinn's W/R movement speed — only rush defensive Tier 2 boots (Mercs/Steelcaps) when facing a fed AP/AD threat or heavy CC."
        ),
        "late_game_plan": (
            "With Hubris -> LDR -> IE (+ Edge of Night vs. Morgana Q / assassin dive), flank from fog with Q (Blinding Assault) + Electrocute to burst Caitlyn before she can set traps or kite."
        ),
        "core_build_notes": "Hubris -> Lord Dominik's Regards -> Infinity Edge",
        "situational_items_notes": "Edge of Night, The Collector, Mortal Reminder, Maw of Malmortius",
    },
    {
        "my_champion": "Quinn",
        "my_role": "BOTTOM",
        "enemy_champion": "Singed",
        "difficulty_tier": "Easy",
        "keystone": "Phase Rush",
        "recommended_secondary_tree": "Sorcery (Nimbus Cloak, Celerity, Gathering Storm) | Precision (Triumph, Alacrity) — or Electrocute + Precision with engage support",
        "recommended_summoners": "Flash / Cleanse (or Ignite / Ghost)",
        "recommended_starting_item": "Doran's Blade",
        "enemy_key_cooldowns": (
            "• Singed E (Fling): NEVER Vault (E) into Singed before he flips you — his Fling cancels Quinn E mid-air and throws you into poison + enemy support.\n"
            "• Singed W (Mega Adhesive): GROUNDS you (no Quinn E, no Flash) — stay clear of glue + enemy hook/CC chain.\n"
            "• Bot Lane Lv 1–2 Cheese (vs Pyke/Hook Support): Unlike Top lane, NEVER disrespect Lv 1–2 past minions or hook + Fling = instant First Blood."
        ),
        "early_game_plan": (
            "• Key difference vs. Top Lane: In Top you bully Singed Lv 1 for free; in Bot vs. Singed + Hook/Engage support (like Pyke), respect Lv 1–2 behind minions until their hook is down.\n"
            "• Hold Vault (E) strictly for AFTER Singed flips you (or to cancel/escape support engage).\n"
            "• Do NOT chase Singed through poison or trade 1-for-1 for him — Singed is happy going 7/15 if he drags a fed ADC down with him.\n"
            "• Punish whenever Singed walks up to poison-shove waves; with an engage support (e.g. Rakan), burst the squishy support or focus Singed before Lv 6."
        ),
        "mid_game_plan": (
            "Singed will try to proxy/shove waves fast to drop your CS. Rush Boots of Swiftness + anti-heal (Executioner's/Mortal Reminder) to negate his R healing & W slow, catch waves cleanly, and out-rotate him with R."
        ),
        "late_game_plan": (
            "Never over-commit 1-for-1 when you are the carry! Build Edge of Night (blocks Fling/Pyke Q) or Maw vs AP dive, kite Singed out with Swifties + Mortal Reminder, and stay alive to close Baron/Elder."
        ),
        "core_build_notes": "Boots of Swiftness -> Kraken Slayer -> Mortal Reminder -> Infinity Edge",
        "situational_items_notes": "Edge of Night, Bloodthirster, Maw of Malmortius",
    },
    {
        "my_champion": "Quinn",
        "my_role": "BOTTOM",
        "enemy_champion": "Miss Fortune",
        "difficulty_tier": "Easy",
        "keystone": "Electrocute",
        "recommended_secondary_tree": "Precision (Triumph, Alacrity, Coup de Grace)",
        "recommended_summoners": "Flash / Ignite",
        "recommended_starting_item": "Doran's Blade",
        "enemy_key_cooldowns": (
            "• MF Q (Double Up): NEVER stand directly behind a low-HP caster minion — the crit Q bounce deals huge chunk damage.\n"
            "• MF R (Bullet Time): Hold Vault (E) to INSTANTLY cancel her ult channel if she presses R in range.\n"
            "• Post-Kill Jungle Punish: MF has no dashes so you will push/kill bot early — recall right away when low instead of staying for plates vs. dive junglers."
        ),
        "early_game_plan": (
            "• MF is completely immobile — stand sideways off the minion wave so she cannot bounce Q off dying casters.\n"
            "• Avoid 1-auto poke trades (her Love Tap passive wins single autos); instead commit to full Q-blind + Electrocute bursts.\n"
            "• Punish her squishy support whenever they miss CC, then force MF off the wave — once ahead, she cannot survive a 1v1 all-in."
        ),
        "mid_game_plan": (
            "Hunt MF on sidelanes with Behind Enemy Lines (R) — she has zero mobility and loses every 1v1 when blinded by Q and cancelled out of R by Vault (E)."
        ),
        "late_game_plan": (
            "Respect enemy frontline/dive first, adapt defensive items (Edge of Night / Maw / Mortal Reminder), and flank MF from fog before she can channel a teamfight Bullet Time."
        ),
        "core_build_notes": "Kraken Slayer -> Mortal Reminder -> Infinity Edge -> Edge of Night",
        "situational_items_notes": "Maw of Malmortius, Blade of the Ruined King, Serpent's Fang, The Collector",
    },
    {
        "my_champion": "Quinn",
        "my_role": "BOTTOM",
        "enemy_champion": "Kai'Sa",
        "difficulty_tier": "Easy",
        "keystone": "Lethal Tempo",
        "recommended_secondary_tree": "Precision (Triumph, Alacrity, Coup de Grace) | Domination (Sudden Impact, Treasure Hunter)",
        "recommended_summoners": "Flash / Ignite",
        "recommended_starting_item": "Doran's Blade",
        "enemy_key_cooldowns": (
            "• Kai'Sa Isolated Q (Icathian Rain): NEVER fight her isolated away from minions — stay inside your wave so Q missiles split damage.\n"
            "• Kai'Sa W & 5-Stack Plasma: Stand behind minions to block W and land Quinn Q (Blind) mid-fight so she cannot proc her 5th Plasma stack.\n"
            "• Kai'Sa R (Killer Instinct): Hold Vault (E) for when she R-dashes onto you to knock her back and reset max range."
        ),
        "early_game_plan": (
            "• Both champions share 525 range, but Quinn hard-wins trades inside the minion wave where Kai'Sa Q is diluted and Q blind denies her Plasma stacks.\n"
            "• Punish her support early to build an XP/level lead, then freeze or deny Kai'Sa farm before her Q evolve spike.\n"
            "• Once you have a level/item lead, you easily solo-kill her whenever she steps up for CS — watch mid/jg roams around minute 5–7."
        ),
        "mid_game_plan": (
            "Keep high CS/min (8+/m) while punishing Kai'Sa every time she tries to catch side waves alone. Use Stormrazor / Voltaic burst + R tempo to choke out her scaling."
        ),
        "late_game_plan": (
            "Don't let Kai'Sa isolate you with R + E invisibility; carry Oracle Lens (Sweeper), fight near allies/minions, and burst her during Q blind before she can stack Plasma."
        ),
        "core_build_notes": "Voltaic Cyclosword -> Stormrazor -> Mortal Reminder -> Infinity Edge",
        "situational_items_notes": "Edge of Night, Lord Dominik's Regards, Bloodthirster",
    },
    {
        "my_champion": "Quinn",
        "my_role": "BOTTOM",
        "enemy_champion": "Vayne",
        "difficulty_tier": "Medium",
        "keystone": "Electrocute",
        "recommended_secondary_tree": "Precision (Triumph, Alacrity, Coup de Grace)",
        "recommended_summoners": "Flash / Ignite",
        "recommended_starting_item": "Doran's Blade",
        "enemy_key_cooldowns": (
            "• Vayne E (Condemn): NEVER fight near bot-lane walls/alcove; Condemn can also cancel Vault (E) mid-air if used predictably.\n"
            "• Vayne W (Silver Bolts): Avoid extended 3-auto trades early — win with short Q-blind + Electrocute bursts and disengage.\n"
            "• Vayne R + Q (Stealth): Carry Oracle Lens (Sweeper) post-6 so she cannot outplay you in tumble invisibility."
        ),
        "early_game_plan": (
            "• Stay disciplined and deathless through lane (especially vs. poke supports like Brand) — focus on building a CS & XP lead (+20 CS / +1k XP @ 14m starves Vayne).\n"
            "• Always initiate trades with Q (Blinding Assault) + Electrocute burst so she cannot stack Silver Bolts.\n"
            "• Play around your support's CC (e.g. TF Gold Card / hook) for guaranteed bursts; never let her get free wall angles for Condemn."
        ),
        "mid_game_plan": (
            "Abuse your R roam tempo to snowball mid and jungle skirmishes while Vayne is stuck farming side waves. Catch her isolated with Q blind + Electrocute."
        ),
        "late_game_plan": (
            "Adapt defensively against enemy AD dive/assassins (Death's Dance + Guardian Angel or Edge of Night) so you survive dive and still burst Vayne with Q blind to close late teamfights."
        ),
        "core_build_notes": "Kraken Slayer -> Lord Dominik's Regards -> Infinity Edge -> Blade of the Ruined King",
        "situational_items_notes": "Guardian Angel, Death's Dance, Edge of Night",
    },
    {
        "my_champion": "Quinn",
        "my_role": "BOTTOM",
        "enemy_champion": "Aphelios",
        "difficulty_tier": "Medium",
        "keystone": "Electrocute",
        "recommended_secondary_tree": "Precision (Triumph, Alacrity, Coup de Grace)",
        "recommended_summoners": "Flash / Ignite",
        "recommended_starting_item": "Doran's Blade",
        "enemy_key_cooldowns": (
            "• White (Crescendum) + Red (Severum) Guns: NEVER take extended close-range auto duels into stacked Chakrams — burst with Q blind or disengage with Vault (E).\n"
            "• Purple (Gravitum) Root & Blue (Infernum) R: Respect slow-to-root gank setup and don't clump in minion waves for Infernum splash.\n"
            "• Lv 1 Discipline (vs. Hook Supports like Blitzcrank): Never face-check pre-minion invade angles and hand immobile Aphelios free First Blood."
        ),
        "early_game_plan": (
            "• Prefer Electrocute burst over Lethal Tempo — Aphelios wants extended auto trades (especially with Red/White), whereas short Q-blind + Electrocute bursts punish his zero mobility.\n"
            "• Stay on Tier 1 Boots early so you hit your 1st-item AD spike fast (don't delay AD by rushing Swifties at 7m).\n"
            "• Punish him hard when he is on weak gun rotations (Purple/Blue) or whenever enemy support misses hook/CC."
        ),
        "mid_game_plan": (
            "Aphelios is completely immobile on sidelanes — shove waves and hunt him with R + Q blind before he reaches his 3-item crit spike. Build Edge of Night 2nd/3rd into hook/pick comps (Blitzcrank/Warwick)."
        ),
        "late_game_plan": (
            "Never fight him front-to-back while he has White chakrams stacked; flank from fog with Edge of Night + Electrocute to delete him before he can press R."
        ),
        "core_build_notes": "Hubris -> Kraken Slayer -> Lord Dominik's Regards -> Infinity Edge",
        "situational_items_notes": "Edge of Night, The Collector, Mortal Reminder, Guardian Angel",
    },
    {
        "my_champion": "Quinn",
        "my_role": "BOTTOM",
        "enemy_champion": "Jinx",
        "difficulty_tier": "Easy",
        "keystone": "Electrocute",
        "recommended_secondary_tree": "Precision (Triumph, Alacrity, Coup de Grace)",
        "recommended_summoners": "Flash / Ignite",
        "recommended_starting_item": "Doran's Blade (or Doran's Shield vs. double-poke like Jinx + Senna/Lux)",
        "enemy_key_cooldowns": (
            "• Jinx Q (Fishbones Rockets): Outranges you (700+ range) — avoid standing clumped with low-HP minions where she gets free rocket splash.\n"
            "• Jinx E (Flame Chompers): NEVER Vault (E) straight onto her traps — wait out Chompers or engage off your support's hook/CC.\n"
            "• Jinx Passive (Get Excited!): Never give her a free reset in skirmishes; focus her first from fog."
        ),
        "early_game_plan": (
            "• Jinx has zero dashes — play aggressive around hook/engage supports (e.g. Pyke) from Lv 1–2 to starve her out of the game.\n"
            "• After getting an early lead/First Blood, buy raw AD components first (stay on Tier 1 Boots instead of rushing Swifties at 3m) to accelerate your 1st-item snowball.\n"
            "• Land Q (Blinding Assault) + Electrocute bursts whenever she walks up with Minigun or after enemy support misses CC."
        ),
        "mid_game_plan": (
            "Keep Jinx permanently behind by punishing her whenever she tries to solo-farm side waves. Watch enemy mid/jg burst picks (e.g. Lux/Jarvan) — pick up Edge of Night if enemy mages threaten solo-kills."
        ),
        "late_game_plan": (
            "Never let Jinx free-fire behind frontline for Passive resets; flank from fog with Q blind + Electrocute + Edge of Night to eliminate her at the start of fights."
        ),
        "core_build_notes": "Hubris -> Essence Reaver -> Kraken Slayer -> Infinity Edge",
        "situational_items_notes": "Edge of Night, Lord Dominik's Regards, Mortal Reminder, Maw of Malmortius",
    },
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Safely insert custom matchup guides (skips existing guides unless --overwrite is set)."
    )
    parser.add_argument("--enemy", type=str, default=None, help="Only apply guide(s) matching this enemy champion.")
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing guides in SQLite.")
    args = parser.parse_args()

    init_database(DEFAULT_DB_PATH)
    with get_connection(DEFAULT_DB_PATH) as conn:
        champ_lookup = _build_champion_lookup(conn)
        ks_lookup = _build_keystone_lookup(conn)

        for g in CUSTOM_GUIDES:
            if args.enemy and args.enemy.lower() not in g["enemy_champion"].lower():
                continue

            my_id = _match_champion(g["my_champion"], champ_lookup)
            enemy_id = _match_champion(g["enemy_champion"], champ_lookup)
            if my_id is None or enemy_id is None:
                raise RuntimeError(f"Champion lookup failed for {g['my_champion']} vs {g['enemy_champion']}.")

            exists = conn.execute(
                """
                SELECT 1 FROM gold_matchup_guides
                WHERE my_champion_id = ? AND my_role = ? AND enemy_champion_id = ?;
                """,
                (my_id, g["my_role"], enemy_id),
            ).fetchone()

            if exists and not args.overwrite:
                print(f"Skipped existing guide (preserving your edits): {g['my_champion']} ({g['my_role']}) vs {g['enemy_champion']}")
                continue

            upsert_matchup_guide(
                conn,
                {
                    "my_champion_id": my_id,
                    "my_role": g["my_role"],
                    "enemy_champion_id": enemy_id,
                    "difficulty_tier": g["difficulty_tier"],
                    "enemy_key_cooldowns": g["enemy_key_cooldowns"],
                    "recommended_keystone_id": _match_keystone(g["keystone"], ks_lookup),
                    "recommended_secondary_tree": g["recommended_secondary_tree"],
                    "recommended_summoners": g["recommended_summoners"],
                    "recommended_starting_item": g["recommended_starting_item"],
                    "early_game_plan": g["early_game_plan"],
                    "mid_game_plan": g["mid_game_plan"],
                    "late_game_plan": g["late_game_plan"],
                    "core_build_notes": g["core_build_notes"],
                    "situational_items_notes": g["situational_items_notes"],
                },
            )
            action = "Updated" if exists else "Inserted"
            print(f"{action} guide: {g['my_champion']} ({g['my_role']}) vs {g['enemy_champion']}")


if __name__ == "__main__":
    main()
