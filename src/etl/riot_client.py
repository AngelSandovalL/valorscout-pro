"""Rate-limited Riot Developer API & Data Dragon HTTP client (Module 2)."""

from __future__ import annotations

import time
from typing import Any
from urllib.parse import quote

import requests


class RiotAPIError(RuntimeError):
    """Raised when Riot API returns an unrecoverable error."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class DataDragonClient:
    """Client for Riot's free public Data Dragon CDN (no API key required)."""

    BASE_URL = "https://ddragon.leagueoflegends.com"

    def __init__(self, timeout: int = 20):
        self.session = requests.Session()
        self.timeout = timeout

    def _get_json(self, url: str) -> Any:
        resp = self.session.get(url, timeout=self.timeout)
        resp.raise_for_status()
        return resp.json()

    def get_latest_version(self) -> str:
        versions = self._get_json(f"{self.BASE_URL}/api/versions.json")
        return str(versions[0])

    def get_champions(self, version: str) -> dict[str, Any]:
        payload = self._get_json(
            f"{self.BASE_URL}/cdn/{version}/data/en_US/champion.json"
        )
        return payload.get("data", {})

    def get_items(self, version: str) -> dict[str, Any]:
        payload = self._get_json(
            f"{self.BASE_URL}/cdn/{version}/data/en_US/item.json"
        )
        return payload.get("data", {})

    def get_runes(self, version: str) -> list[dict[str, Any]]:
        return self._get_json(
            f"{self.BASE_URL}/cdn/{version}/data/en_US/runesReforged.json"
        )


class RiotAPIClient:
    """Rate-limit-aware client for Account-V1, Match-V5, and League-V4."""

    def __init__(
        self,
        api_key: str,
        timeout: int = 20,
        min_request_interval: float = 0.08,
        max_retries: int = 6,
        on_rate_limit=None,
    ):
        if not api_key or not api_key.strip():
            raise RiotAPIError(
                "RIOT_API_KEY is missing. Add it to .env or paste it in the sidebar."
            )
        self.api_key = api_key.strip()
        self.timeout = timeout
        self.min_request_interval = min_request_interval
        self.max_retries = max_retries
        self.on_rate_limit = on_rate_limit
        self._last_request_ts = 0.0
        self.session = requests.Session()
        self.session.headers.update({"X-Riot-Token": self.api_key})

    def _throttle(self) -> None:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.min_request_interval:
            time.sleep(self.min_request_interval - elapsed)
        self._last_request_ts = time.monotonic()

    def _get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        for attempt in range(self.max_retries + 1):
            self._throttle()
            try:
                resp = self.session.get(url, params=params, timeout=self.timeout)
            except requests.RequestException as exc:
                if attempt == self.max_retries:
                    raise RiotAPIError(f"Network error calling Riot API: {exc}") from exc
                time.sleep(1.5 * (attempt + 1))
                continue

            if resp.status_code == 200:
                return resp.json()

            if resp.status_code == 429:
                retry_after = float(resp.headers.get("Retry-After", "2"))
                wait_sec = retry_after + 0.5
                if self.on_rate_limit:
                    self.on_rate_limit(wait_sec)
                time.sleep(wait_sec)
                continue

            if resp.status_code in (500, 502, 503, 504) and attempt < self.max_retries:
                time.sleep(1.5 * (attempt + 1))
                continue

            if resp.status_code in (401, 403):
                raise RiotAPIError(
                    "Riot API rejected your key (401/403). Development keys expire every 24 hours — generate a fresh key at developer.riotgames.com.",
                    status_code=resp.status_code,
                )

            if resp.status_code == 404:
                raise RiotAPIError(
                    f"Resource not found (404) at {url}",
                    status_code=404,
                )

            raise RiotAPIError(
                f"Riot API error {resp.status_code}: {resp.text[:200]}",
                status_code=resp.status_code,
            )

        raise RiotAPIError("Exceeded max retries due to Riot API rate limiting (429).", status_code=429)

    # ------------------------------------------------------------------
    # Account-V1 (Regional routing: americas / europe / asia / sea)
    # ------------------------------------------------------------------
    def get_account_by_riot_id(
        self, routing_region: str, game_name: str, tag_line: str
    ) -> dict[str, Any]:
        enc_name = quote(game_name.strip(), safe="")
        enc_tag = quote(tag_line.strip(), safe="")
        url = (
            f"https://{routing_region.lower()}.api.riotgames.com"
            f"/riot/account/v1/accounts/by-riot-id/{enc_name}/{enc_tag}"
        )
        return self._get(url)

    # ------------------------------------------------------------------
    # Match-V5 (Regional routing)
    # ------------------------------------------------------------------
    def get_match_ids(
        self,
        routing_region: str,
        puuid: str,
        queue_id: int | None = None,
        start: int = 0,
        count: int = 20,
    ) -> list[str]:
        url = (
            f"https://{routing_region.lower()}.api.riotgames.com"
            f"/lol/match/v5/matches/by-puuid/{puuid}/ids"
        )
        params: dict[str, Any] = {"start": start, "count": min(count, 100)}
        if queue_id is not None:
            params["queue"] = queue_id
        return self._get(url, params=params)

    def get_match(self, routing_region: str, match_id: str) -> dict[str, Any]:
        url = (
            f"https://{routing_region.lower()}.api.riotgames.com"
            f"/lol/match/v5/matches/{match_id}"
        )
        return self._get(url)

    def get_timeline(self, routing_region: str, match_id: str) -> dict[str, Any]:
        url = (
            f"https://{routing_region.lower()}.api.riotgames.com"
            f"/lol/match/v5/matches/{match_id}/timeline"
        )
        return self._get(url)

    # ------------------------------------------------------------------
    # League-V4 (Platform routing: la1 / na1 / euw1 / etc.)
    # ------------------------------------------------------------------
    def get_league_entries_by_puuid(
        self, platform_region: str, puuid: str
    ) -> list[dict[str, Any]]:
        host = f"https://{platform_region.lower()}.api.riotgames.com"
        try:
            return self._get(f"{host}/lol/league/v4/entries/by-puuid/{puuid}")
        except RiotAPIError as exc:
            # Fallback if a platform returns 404/400 on by-puuid
            if exc.status_code not in (400, 404):
                raise
            summoner = self._get(f"{host}/lol/summoner/v4/summoners/by-puuid/{puuid}")
            summoner_id = summoner.get("id")
            if not summoner_id:
                return []
            return self._get(f"{host}/lol/league/v4/entries/by-summoner/{summoner_id}")
