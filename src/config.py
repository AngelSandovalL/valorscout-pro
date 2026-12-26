"""Central configuration, constants, and Riot region mappings."""

from pathlib import Path
import os

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - optional fallback if dotenv isn't installed yet
    def load_dotenv(*_args, **_kwargs):
        return False


PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env")

SQL_DIR = PROJECT_ROOT / "sql"
SCHEMA_PATH = SQL_DIR / "schema.sql"
VIEWS_PATH = SQL_DIR / "views.sql"
DATA_DIR = PROJECT_ROOT / "data"
DEFAULT_DB_PATH = Path(os.getenv("LOL_GUIDE_DB_PATH", str(DATA_DIR / "lol_guide.db")))
if not DEFAULT_DB_PATH.is_absolute():
    DEFAULT_DB_PATH = PROJECT_ROOT / DEFAULT_DB_PATH

# Supported Riot Match-V5 queues
TRACKED_QUEUES = {
    420: "Ranked Solo/Duo",
    440: "Ranked Flex",
    400: "Normal Draft",
    480: "Swiftplay",
    490: "Swiftplay",
    430: "Normal Blind",
    450: "ARAM",
    700: "Clash",
    1700: "Arena",
}
RANKED_QUEUE_IDS = (420, 440)
NORMAL_SR_QUEUE_IDS = (400, 480, 490, 430, 700)
BOT_QUEUE_IDS = (830, 840, 850, 870, 880, 890)
TRACKED_QUEUE_IDS = tuple(TRACKED_QUEUES.keys())

# Riot platform -> regional routing mapping
PLATFORM_TO_ROUTING = {
    "NA1": "americas",
    "BR1": "americas",
    "LA1": "americas",
    "LA2": "americas",
    "EUW1": "europe",
    "EUN1": "europe",
    "TR1": "europe",
    "RU": "europe",
    "ME1": "europe",
    "KR": "asia",
    "JP1": "asia",
    "OC1": "sea",
    "PH2": "sea",
    "SG2": "sea",
    "TH2": "sea",
    "TW2": "sea",
    "VN2": "sea",
}

PLATFORM_REGIONS = tuple(PLATFORM_TO_ROUTING.keys())

ROLES = ("TOP", "MIDDLE", "JUNGLE", "BOTTOM", "UTILITY")
DIFFICULTY_TIERS = ("Easy", "Medium", "Hard")

# Activity 6: The 5 Post-Match Review Questions
LANING_OUTCOMES = (
    "Won Hard",
    "Slight Lead",
    "Even",
    "Slight Behind",
    "Lost Hard",
)

TRADING_EXECUTIONS = (
    "Followed Plan",
    "Misused Key Cooldown",
    "Got Out-Sustained/Poked",
    "Ganked/Camped",
)

ROAMING_IMPACTS = (
    "Great Roams",
    "Roamed & Lost Waves/Plates",
    "Stayed in Lane Too Long",
    "N/A",
)

BIGGEST_REASONS = (
    "My Lane/Roam Snowball",
    "My Macro/Positioning Mistake",
    "Team/Jungle Diff",
    "Bad Build/Runes",
)

# Tier/division numeric conversion for continuous LP climb charts
TIER_ORDER = {
    "IRON": 0,
    "BRONZE": 1,
    "SILVER": 2,
    "GOLD": 3,
    "PLATINUM": 4,
    "EMERALD": 5,
    "DIAMOND": 6,
    "MASTER": 7,
    "GRANDMASTER": 7,
    "CHALLENGER": 7,
}

DIVISION_ORDER = {
    "IV": 0,
    "III": 1,
    "II": 2,
    "I": 3,
}


def compute_absolute_lp(tier: str, division: str | None, league_points: int) -> int:
    """Convert Riot tier + division + LP into a continuous integer for plotting climb curves."""
    tier_u = tier.upper()
    base = TIER_ORDER.get(tier_u, 0) * 400
    if tier_u in ("MASTER", "GRANDMASTER", "CHALLENGER"):
        return base + max(0, int(league_points))
    div_offset = DIVISION_ORDER.get((division or "IV").upper(), 0) * 100
    return base + div_offset + max(0, int(league_points))


def get_riot_api_key(override: str | None = None) -> str:
    """Return Riot API key from explicit override or environment."""
    if override and override.strip():
        return override.strip()
    load_dotenv(PROJECT_ROOT / ".env", override=True)
    return os.getenv("RIOT_API_KEY", "").strip()
