"""Seed modern Quinn Top matchups missing from QuinnAD's Feb 2021 spreadsheet.

Safe by default: skips any enemy champion that ALREADY has a Quinn TOP guide
(so your Tahm Kench guide and all 46 imported QuinnAD guides stay untouched!).

Usage:
    python -m src.scripts.seed_modern_quinn_top --dry-run
    python -m src.scripts.seed_modern_quinn_top
"""

from __future__ import annotations

import argparse
import sqlite3
from typing import Any

from src.config import DEFAULT_DB_PATH
from src.db.init_db import get_connection, init_database
from src.db.repository import upsert_matchup_guide
from src.scripts.import_quinnad_guide import (
    _build_champion_lookup,
    _build_keystone_lookup,
    _match_champion,
    _match_keystone,
)


MODERN_QUINN_TOP_GUIDES: list[dict[str, str]] = [
    dict(
        enemy="K'Sante",
        difficulty="Medium",
        keystone="Fleet Footwork",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Teleport",
        starter="Doran's Blade",
        cooldowns=(
            "• K'Sante W (Path Maker): Unstoppable dash — NEVER Vault (E) into his W charge or he cancels your E and drags you.\n"
            "• K'Sante R (All Out): Never stand with your back to a wall near his turret post-6."
        ),
        early=(
            "Lv 1–5: Harass steadily when his Q3 tornado isn't primed. Step sideways to dodge Q3 knockup and W charge. "
            "Hold Vault (E) strictly for after his E dash or to kite his All Out form."
        ),
        mid="Once he stacks armor (Iceborn/Jak'Sho), stop forcing 1v1 kills; push waves and out-roam him across mid/objectives with R.",
        late="Melt him in 5v5s with LDR/Mortal Reminder and never give him a free wall-angle R kidnap.",
        core="Kraken Slayer -> Boots of Swiftness -> Lord Dominik's Regards -> Infinity Edge",
        situational="Edge of Night, Blade of the Ruined King, Mortal Reminder",
    ),
    dict(
        enemy="Gwen",
        difficulty="Medium",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Gwen W (Hallowed Mist): 22s CD — You cannot hit her from outside the ring; wait it out or walk in only if she's low.\n"
            "• Gwen Q (4 stacks) & R: Sidestep the center true-damage snip and save E to interrupt/kite her E dash."
        ),
        early=(
            "Lv 1–5: Punish her hard before she gets 4 Q stacks. Bait out her W mist, walk back, and re-engage during its 22s cooldown. "
            "Save E for when she uses E to dash onto you."
        ),
        mid="Gwen spikes hard at 2 items + Lv 11. Match her sidelane waveclear, then R-rotate to mid/river fights faster than she can walk.",
        late="Don't 1v1 her inside her W late game; burst squishies or wait out her W before committing.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> The Collector -> Lord Dominik's Regards",
        situational="Maw of Malmortius, Edge of Night, Mortal Reminder",
    ),
    dict(
        enemy="Ambessa",
        difficulty="Hard",
        keystone="Fleet Footwork",
        secondary="Precision (Triumph, Alacrity, Coup de Grace) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ghost",
        starter="Doran's Blade",
        cooldowns=(
            "• Ambessa R (Public Execution): Unstoppable long-range blink suppress — rush Edge of Night or sidestep.\n"
            "• Ambessa W (Shield) & Passive Dashes: Never waste E early; wait until she burns 2+ dashes so you actually create distance."
        ),
        early=(
            "Lv 1–5: Ambessa's cooldowns are very long at Lv 1–4. Punish her aggressively when she uses Q/W on the wave, "
            "and respect her energy bar + W shield during trades."
        ),
        mid="Rush Boots of Swiftness and Edge of Night so she cannot freely R-engage you on sidelanes. Push and roam with R.",
        late="Never face-check fog against Ambessa; track her R cooldown before committing to a flank.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Edge of Night -> Lord Dominik's Regards",
        situational="The Collector, Immortal Shieldbow, Guardian Angel",
    ),
    dict(
        enemy="Aurora",
        difficulty="Hard",
        keystone="Fleet Footwork",
        secondary="Precision (Absorb Life, Alacrity, Coup de Grace) | Resolve (Second Wind, Overgrowth)",
        summoners="Flash / Teleport",
        starter="Doran's Blade",
        cooldowns=(
            "• Aurora Q-E-Q Burst: Procs Electrocute/Passive fast — avoid letting her hit both Q cast and recast.\n"
            "• Aurora W (Stealth) & R (Cage): Hold Q blind until she exits W invisibility; Flash or respect R cage walls."
        ),
        early=(
            "Lv 1–5: She matches your range with high burst. Use Fleet Footwork + Second Wind to sustain her Q+E poke, "
            "and trade back immediately while her Q/E are on cooldown."
        ),
        mid="Early Hexdrinker/Edge of Night breaks her one-shot threshold. Shove and match her roam tempo with R.",
        late="Flank her first with Edge of Night spellshield so she cannot freely burst you.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Edge of Night -> The Collector",
        situational="Maw of Malmortius, Lord Dominik's Regards, Infinity Edge",
    ),
    dict(
        enemy="Gragas",
        difficulty="Hard",
        keystone="Fleet Footwork",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Teleport",
        starter="Doran's Blade",
        cooldowns=(
            "• Gragas E (Body Slam): HIGHEST PRIORITY — Gragas E beats Quinn E head-on! NEVER Vault into him while his E is up.\n"
            "• Gragas R (Explosive Cask): Respect tower knock-ins past Lv 6."
        ),
        early=(
            "Lv 1–5: Stand behind minions so he cannot land E Body Slam. Poke him when he walks up to Q/W minions, "
            "and ONLY use Quinn E after Gragas misses or commits his E."
        ),
        mid="He sustains poke with Passive + Catalyst/Lost Chapter. Stop forcing solo kills; rush Swifties, shove waves, and roam with R.",
        late="Edge of Night blocks his E or R engage and lets you sidelane safely.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Edge of Night -> Lord Dominik's Regards",
        situational="Maw of Malmortius, Mortal Reminder, The Collector",
    ),
    dict(
        enemy="Warwick",
        difficulty="Medium",
        keystone="Phase Rush",
        secondary="Sorcery (Nimbus Cloak, Celerity, Gathering Storm) | Precision (Alacrity, Cut Down)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Warwick Q (Hold): Follows dashes/Flash — NEVER Vault (E) while he is holding Q onto you.\n"
            "• Warwick E (Fear) & R (Infinite Duress): Save E for after his Fear ends or to kite; buy early Executioner's."
        ),
        early=(
            "Lv 1–5: Don't bait yourself into fighting him below 50% HP where his healing triples. "
            "Short kite trades with Phase Rush + Q blind; rush Executioner's Calling + Boots of Swiftness."
        ),
        mid="With Swifties + Mortal Reminder he can never stick to you. Shove waves and out-rotate him around objectives.",
        late="Save QSS or Edge of Night if he only looks to flash-R you in teamfights.",
        core="Kraken Slayer -> Boots of Swiftness -> Mortal Reminder -> Infinity Edge",
        situational="Edge of Night, Mercurial Scimitar, Youmuu's Ghostblade",
    ),
    dict(
        enemy="Udyr",
        difficulty="Easy",
        keystone="Phase Rush",
        secondary="Sorcery (Nimbus Cloak, Celerity, Gathering Storm) | Precision (Alacrity, Cut Down)",
        summoners="Flash / Ghost",
        starter="Doran's Blade",
        cooldowns=(
            "• Udyr Awakened E (CC Immune): NEVER waste Vault (E) into his purple Awakened E stun charge.\n"
            "• Udyr Awakened R (Storm): Huge slow + waveclear — proc Phase Rush and walk out immediately."
        ),
        early=(
            "Lv 1–5: Free harass whenever he walks up for minions. Hold Vault (E) to bounce off his regular Bear (E) stun "
            "and immediately proc Phase Rush."
        ),
        mid="He will proxy or spam R on waves. Buy Swifties + LDR/BotRK to melt him and beat him to every mid/river fight with R.",
        late="Kite him effortlessly in sidelanes and force 5v4s before he can walk to objectives.",
        core="Kraken Slayer -> Boots of Swiftness -> Lord Dominik's Regards -> Infinity Edge",
        situational="Blade of the Ruined King, Mortal Reminder, Youmuu's Ghostblade",
    ),
    dict(
        enemy="Yone",
        difficulty="Medium",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Coup de Grace) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Yone Q3 (Tornado Dash): Step back when he has 2 Q stacks; Vault (E) can cancel or create space right after.\n"
            "• Yone E (Soul Unbound) & R: Respect his extended engage range with E + Q3 + R past Lv 6."
        ),
        early=(
            "Lv 1–5: Punish him hard whenever Q3 is down. Land Q blind when he E's forward so he misses autos and Qs during Soul Unbound."
        ),
        mid="Yone spikes hard on Berserker's + BotRK/Kraken. Match waves cleanly and punish his immobile return body or roam with R.",
        late="Never stand in straight lines for his R; burst him during fog flanks or wait until he commits onto frontline.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> The Collector -> Infinity Edge",
        situational="Edge of Night, Lord Dominik's Regards, Guardian Angel",
    ),
    dict(
        enemy="Olaf",
        difficulty="Medium",
        keystone="Phase Rush",
        secondary="Sorcery (Nimbus Cloak, Celerity, Gathering Storm) | Precision (Alacrity, Cut Down)",
        summoners="Flash / Ghost",
        starter="Doran's Blade",
        cooldowns=(
            "• Olaf Q (Undertow Axe): Getting hit by one axe in a long lane = Ghost all-in death. Dodge Q sideways.\n"
            "• Olaf R (Ragnarok): CC-immune — your E knockback & Q blind do NOT stop him; kite out the 3s R with Phase Rush + Ghost!"
        ),
        early=(
            "Lv 1–5: Keep wave near your side so he cannot run you down with Ghost. Auto-E-Auto to proc Phase Rush the instant he lands Q."
        ),
        mid="Boots of Swiftness + Phase Rush makes it impossible for Olaf to keep R refreshed. Out-macro him with R roams.",
        late="Never duel him in melee range while Ragnarok is active; kite 3 seconds until R expires, then melt him.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Mortal Reminder -> Infinity Edge",
        situational="Kraken Slayer, Edge of Night, The Collector",
    ),
    dict(
        enemy="Trundle",
        difficulty="Easy",
        keystone="Phase Rush",
        secondary="Sorcery (Nimbus Cloak, Celerity, Gathering Storm) | Precision (Alacrity, Cut Down)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Trundle E (Pillar of Ice): 24s CD Lv1 — Hold Quinn E strictly until AFTER he drops Pillar behind you.\n"
            "• Trundle W (Frozen Domain): Huge move/attack speed zone — kite out of the ice circle immediately."
        ),
        early=(
            "Lv 1–5: Punish every last-hit. Never waste E aggressively; wait for his Pillar, Vault off him, and proc Phase Rush."
        ),
        mid="Never ignore Trundle on a sidelane for too long or he melts 2 turrets in 15 seconds. Catch his wave, chunk him, then R-rotate.",
        late="Buy Swifties + Mortal Reminder to cut his healing and kite him indefinitely.",
        core="Kraken Slayer -> Boots of Swiftness -> Mortal Reminder -> Infinity Edge",
        situational="Youmuu's Ghostblade, Blade of the Ruined King, Lord Dominik's Regards",
    ),
    dict(
        enemy="Vayne",
        difficulty="Hard",
        keystone="Electrocute",
        secondary="Domination (Sudden Impact, Eyeball Collection, Treasure Hunter) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Vayne E (Condemn): NEVER fight near terrain walls; Condemn also cancels your Vault (E) mid-air if timed well.\n"
            "• Vayne R + Q (Invisibility): Buy Oracle Lens (Sweeper) at Lv 6 so you can track her tumble stealth."
        ),
        early=(
            "Lv 1–5: You win short burst trades if you land Q (Blinding Assault) first! Avoid extended Silver Bolts (W) trades."
        ),
        mid="Swap to Oracle Lens + Edge of Night so she cannot Condemn you off your combo. Look to one-shot her from fog with R + Q.",
        late="She outscales in pure 1v1s; win through map tempo, picks from fog, and Edge of Night burst.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Edge of Night -> The Collector",
        situational="Infinity Edge, Immortal Shieldbow, Guardian Angel",
    ),
    dict(
        enemy="Smolder",
        difficulty="Easy",
        keystone="Electrocute",
        secondary="Domination (Sudden Impact, Eyeball Collection, Treasure Hunter) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Smolder E (Flap, Flap, Flap): 24s CD Lv1 — You can cancel his flight with Vault (E) or punish him hard while it's down."
        ),
        early=(
            "Lv 1–5: Abuse his weak early game relentlessly! Zone him off cannon waves/Q stacks, freeze near your tower, and look for Lv 2–3 all-ins."
        ),
        mid="Snowball your lead across the map with R and close the game before he hits 225 execute stacks.",
        late="One-shot him from flanks with Youmuu's + Collector + Edge of Night before he can stack Qs in 5v5s.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> The Collector -> Infinity Edge",
        situational="Edge of Night, Lord Dominik's Regards, Hubris",
    ),
    dict(
        enemy="Volibear",
        difficulty="Medium",
        keystone="Phase Rush",
        secondary="Sorcery (Nimbus Cloak, Celerity, Gathering Storm) | Precision (Alacrity, Cut Down)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Volibear Q (Thundering Smash): IMPORTANT — If you cancel his Q with Vault (E), his Q cooldown resets! Wait or use Phase Rush to kite it.\n"
            "• Volibear R (Stormbringer): Disables your turret for dives — never stay under tower below 50% HP past Lv 6."
        ),
        early=(
            "Lv 1–5: Respect his E lightning shield + Q stun combo. Proc Phase Rush as he runs at you with Q so he never reaches stun range without resetting Q."
        ),
        mid="Rush Boots of Swiftness + Kraken/LDR. Out-roam him post-6 and watch for tower dives with enemy jungler.",
        late="Melt him with LDR/Mortal Reminder while staying outside flash-Q range.",
        core="Kraken Slayer -> Boots of Swiftness -> Lord Dominik's Regards -> Infinity Edge",
        situational="Mortal Reminder, Blade of the Ruined King, Edge of Night",
    ),
    dict(
        enemy="Dr. Mundo",
        difficulty="Easy",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Mundo Passive (Canister): Blocks your first Vault (E) knockback! Break it early and step on the dropped canister.\n"
            "• Mundo Q (Cleaver): Stand behind minions so he has to farm safely and can't slow-chain you."
        ),
        early=(
            "Lv 1–5: Stay behind minions to block Q cleavers. Pop his passive canister, step on it to chunk him, then punish with PTA."
        ),
        mid="Buy Executioner's / Mortal Reminder + Blade of the Ruined King or Kraken + LDR so he can never just stat-check your tower.",
        late="Match his splitpush with anti-heal + %HP/armor pen, then R-rotate faster to win teamfights.",
        core="Kraken Slayer -> Boots of Swiftness -> Mortal Reminder -> Blade of the Ruined King",
        situational="Infinity Edge, Lord Dominik's Regards, Youmuu's Ghostblade",
    ),
    dict(
        enemy="Sett",
        difficulty="Easy",
        keystone="Phase Rush",
        secondary="Sorcery (Nimbus Cloak, Celerity, Gathering Storm) | Precision (Alacrity, Cut Down)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Sett E (Facebreaker): 16s CD — Respect stun angle when minions are behind you.\n"
            "• Sett W (Haymaker): NEVER stand in the glowing center true-damage stripe; sidestep immediately."
        ),
        early=(
            "Lv 1–5: Classic Quinn-favored juggernaut lane. Poke relentlessly, save Vault (E) strictly for when he uses Q speed boost or E pull, "
            "and sidestep W true damage."
        ),
        mid="Boots of Swiftness + Youmuu's lets you dominate sidelane and fly mid off every crashed wave.",
        late="Don't clump with frontline so Sett cannot R your tank into you.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> The Collector -> Lord Dominik's Regards",
        situational="Infinity Edge, Edge of Night, Kraken Slayer",
    ),
    dict(
        enemy="Mordekaiser",
        difficulty="Easy",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Mordekaiser E (Death's Grasp): 18s CD — Dodge sideways; if pulled, immediately Vault (E) away.\n"
            "• Mordekaiser R (Realm of Death): Keep space near your turret or kite him around the ring with Swifties/Ghost."
        ),
        early=(
            "Lv 1–5: Abuse his slow animations and low mobility. Avoid isolated Q hits by standing near minions and punish every missed E."
        ),
        mid="Boots of Swiftness makes dodging his Q/E trivial even inside Death Realm. Shove and roam with R.",
        late="Edge of Night or Kraken + LDR lets you shred him; avoid getting ulted when your E is on cooldown.",
        core="Kraken Slayer -> Boots of Swiftness -> Lord Dominik's Regards -> Infinity Edge",
        situational="Edge of Night, Maw of Malmortius, Youmuu's Ghostblade",
    ),
    dict(
        enemy="Illaoi",
        difficulty="Easy",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Illaoi E (Test of Spirit): 16s CD — Her entire champion! Hide behind minions; if she misses E, run her down.\n"
            "• Illaoi R (Leap of Faith): NEVER fight inside her ult tentacles — immediately walk out and wait 8 seconds."
        ),
        early=(
            "Lv 1–5: Clear wall tentacles whenever safe and keep minions between you and Illaoi. Rush Boots of Swiftness to dodge Q/E effortlessly."
        ),
        mid="Punish missed E windows; if she presses R, disengage immediately with E/Swifties and re-engage once R ends.",
        late="Match her push without getting hit by E, or R-rotate to win 5v4 objectives while she's stuck top.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> The Collector -> Lord Dominik's Regards",
        situational="Mortal Reminder, Kraken Slayer, Infinity Edge",
    ),
    dict(
        enemy="Heimerdinger",
        difficulty="Hard",
        keystone="Fleet Footwork",
        secondary="Precision (Absorb Life, Alacrity, Coup de Grace) | Resolve (Second Wind, Overgrowth)",
        summoners="Flash / Teleport",
        starter="Doran's Blade",
        cooldowns=(
            "• Heimerdinger E (Stun Grenade): Getting stunned inside 3 turrets = instant death. NEVER Vault (E) in a straight line while E is up.\n"
            "• Heimerdinger R-Q (Apex Turret): Walk away immediately if he drops the big turret."
        ),
        early=(
            "Lv 1–5: Auto down his turrets as he places them before he gets 3 stacked. Don't tank minion + turret aggro; sustain with Fleet + Second Wind."
        ),
        mid="You won't easily solo-dive him in a nest of turrets. Clear waves cleanly, build Swifties + Edge of Night, and dominate the rest of the map with R.",
        late="Edge of Night blocks his E stun so you can assassinate him from flanks.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Edge of Night -> The Collector",
        situational="Maw of Malmortius, Lord Dominik's Regards, Infinity Edge",
    ),
    dict(
        enemy="Kayle",
        difficulty="Easy",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Coup de Grace) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Kayle Lv 6 (Ranged Upgrade) & R (Invulnerability): Huge 160s CD Lv6 — bait R, disengage, then kill her on the next wave."
        ),
        early=(
            "Lv 1–5: Zone her off XP/CS aggressively! Crash wave 3, bounce wave 4, and freeze near your tower so she gets starved before Lv 6."
        ),
        mid="Snowball your top advantage into mid/bot turrets and Dragons to end before Kayle hits Lv 16.",
        late="Respect her Lv 16 DPS; flank with Q blind and burst her before she can react with R.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> The Collector -> Infinity Edge",
        situational="Edge of Night, Lord Dominik's Regards, Hubris",
    ),
    dict(
        enemy="Rumble",
        difficulty="Hard",
        keystone="Fleet Footwork",
        secondary="Precision (Absorb Life, Alacrity, Cut Down) | Resolve (Second Wind, Overgrowth)",
        summoners="Flash / Teleport",
        starter="Doran's Blade",
        cooldowns=(
            "• Rumble Danger Zone Q (Flamespitter): Massive AoE damage — never stand inside Q cone; back off when his heat bar is yellow.\n"
            "• Rumble R (The Equalizer): Huge slow + burn — walk sideways out of the carpet immediately."
        ),
        early=(
            "Lv 1–5: Stand behind minions to block E harpoons. Trade only right after his Q finishes and before his shield is back up."
        ),
        mid="Buy early Hexdrinker/Boots of Swiftness. Avoid fighting him in narrow jungle corridors where Equalizer covers the whole choke.",
        late="Flank him with Edge of Night / Maw and abuse his immobility once his R is down.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Edge of Night -> Lord Dominik's Regards",
        situational="Maw of Malmortius, The Collector, Infinity Edge",
    ),
    dict(
        enemy="Naafiri",
        difficulty="Hard",
        keystone="Fleet Footwork",
        secondary="Precision (Triumph, Alacrity, Coup de Grace) | Resolve (Bone Plating, Overgrowth)",
        summoners="Flash / Exhaust",
        starter="Doran's Blade",
        cooldowns=(
            "• Naafiri Packmates: Block your Q (Blinding Assault)! Clear dogs or aim Q around them.\n"
            "• Naafiri W (Hounds' Pursuit): Point-click dash — time your Vault (E) as she arrives to interrupt and knock her back."
        ),
        early=(
            "Lv 1–5: Dodge her double Q bleed (Q2 deals huge execute damage). Hold Vault strictly for her W engage."
        ),
        mid="Rush Edge of Night + Boots of Swiftness so her W engage cannot pop you.",
        late="Never face-check fog; group or peel with Exhaust/Edge of Night.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Edge of Night -> The Collector",
        situational="Lord Dominik's Regards, Guardian Angel, Immortal Shieldbow",
    ),
    dict(
        enemy="Zac",
        difficulty="Medium",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Zac E (Elastic Slingshot): Hold Vault (E) to CANCEL his jump mid-air!\n"
            "• Zac Passive Blobs: Step on his blobs in lane to deny his huge sustain."
        ),
        early=(
            "Lv 1–5: Harass him nonstop and step on every blob he drops. Save Vault strictly to interrupt his E slingshot."
        ),
        mid="Buy Executioner's / Mortal Reminder + Kraken/LDR. Track him in fog so he doesn't E-gank you from over walls.",
        late="Shred him with Mortal Reminder + LDR and cancel his engages with E.",
        core="Kraken Slayer -> Boots of Swiftness -> Mortal Reminder -> Infinity Edge",
        situational="Blade of the Ruined King, Edge of Night, Lord Dominik's Regards",
    ),
    dict(
        enemy="Briar",
        difficulty="Medium",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Ignite",
        starter="Doran's Blade",
        cooldowns=(
            "• Briar W (Blood Frenzy) + Q Leap: Hold Vault (E) until she commits Q/W onto you so you knock her away mid-frenzy.\n"
            "• Briar E (Chilling Scream): NEVER stand between Briar and a wall when she channels E."
        ),
        early=(
            "Lv 1–5: Poke her down; she has no base HP regen and relies on bleed/bite healing. Rush Executioner's Calling early."
        ),
        mid="Watch for global R sound cues when pushing sidelanes. Mortal Reminder + Swifties shuts down her chase.",
        late="Burst her during frenzy when she runs predictably in a straight line.",
        core="Youmuu's Ghostblade -> Boots of Swiftness -> Mortal Reminder -> The Collector",
        situational="Edge of Night, Infinity Edge, Kraken Slayer",
    ),
    dict(
        enemy="Skarner",
        difficulty="Medium",
        keystone="Press the Attack",
        secondary="Precision (Triumph, Alacrity, Cut Down) | Sorcery (Celerity, Gathering Storm)",
        summoners="Flash / Teleport",
        starter="Doran's Blade",
        cooldowns=(
            "• Skarner E (Ixtal's Impact): Wall-phase charge stun — sidestep or cancel it before he pins you to terrain.\n"
            "• Skarner R (Impale): Respect his pull under tower past Lv 6."
        ),
        early=(
            "Lv 1–5: Stay away from walls and dodge his thrown Q boulder. Punish him with PTA autos whenever his W shield drops."
        ),
        mid="Rush Boots of Swiftness + Kraken/LDR to cut through his HP stacking, and out-tempo him across the map with R.",
        late="Edge of Night or QSS prevents him from kidnapping you in 5v5s.",
        core="Kraken Slayer -> Boots of Swiftness -> Lord Dominik's Regards -> Infinity Edge",
        situational="Edge of Night, Blade of the Ruined King, Mercurial Scimitar",
    ),
]


def seed_modern_quinn_top(
    conn: sqlite3.Connection,
    overwrite: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    champ_lookup = _build_champion_lookup(conn)
    ks_lookup = _build_keystone_lookup(conn)

    quinn_id = _match_champion("Quinn", champ_lookup)
    if quinn_id is None:
        raise RuntimeError("Quinn not found in dim_champions. Run --sync-static first.")

    existing_enemies = {
        int(r[0])
        for r in conn.execute(
            "SELECT enemy_champion_id FROM gold_matchup_guides WHERE my_champion_id = ? AND my_role = 'TOP';",
            (quinn_id,),
        ).fetchall()
    }

    inserted: list[str] = []
    updated: list[str] = []
    preserved: list[str] = []
    missing_from_ddragon: list[str] = []

    for g in MODERN_QUINN_TOP_GUIDES:
        enemy_id = _match_champion(g["enemy"], champ_lookup)
        if enemy_id is None:
            missing_from_ddragon.append(g["enemy"])
            continue

        already_exists = enemy_id in existing_enemies
        if already_exists and not overwrite:
            preserved.append(g["enemy"])
            continue

        payload = {
            "my_champion_id": quinn_id,
            "my_role": "TOP",
            "enemy_champion_id": enemy_id,
            "difficulty_tier": g["difficulty"],
            "enemy_key_cooldowns": g["cooldowns"],
            "recommended_keystone_id": _match_keystone(g["keystone"], ks_lookup),
            "recommended_secondary_tree": g["secondary"],
            "recommended_summoners": g["summoners"],
            "recommended_starting_item": g["starter"],
            "early_game_plan": f"[Modern Top Supplement]\n{g['early']}",
            "mid_game_plan": g["mid"],
            "late_game_plan": g["late"],
            "core_build_notes": g["core"],
            "situational_items_notes": g["situational"],
        }
        if not dry_run:
            upsert_matchup_guide(conn, payload)

        if already_exists:
            updated.append(g["enemy"])
        else:
            inserted.append(g["enemy"])

    return {
        "inserted": inserted,
        "updated": updated,
        "preserved": preserved,
        "missing_from_ddragon": missing_from_ddragon,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fill modern Quinn Top matchups missing from QuinnAD's 2021 spreadsheet."
    )
    parser.add_argument("--overwrite", action="store_true", help="Overwrite existing guides for these champions.")
    parser.add_argument("--dry-run", action="store_true", help="Preview without writing to SQLite.")
    args = parser.parse_args()

    init_database(DEFAULT_DB_PATH)
    with get_connection(DEFAULT_DB_PATH) as conn:
        res = seed_modern_quinn_top(conn, overwrite=args.overwrite, dry_run=args.dry_run)

    mode = "[DRY RUN] " if args.dry_run else ""
    print(f"{mode}Modern Quinn Top Supplement Summary:")
    print(f"  Inserted new ({len(res['inserted'])})   : {', '.join(res['inserted']) or 'none'}")
    print(f"  Preserved ({len(res['preserved'])})     : {', '.join(res['preserved']) or 'none'}")
    if res["updated"]:
        print(f"  Updated ({len(res['updated'])})       : {', '.join(res['updated'])}")
    if res["missing_from_ddragon"]:
        print(f"  Not in dim_champions : {', '.join(res['missing_from_ddragon'])} (run --sync-static)")


if __name__ == "__main__":
    main()
