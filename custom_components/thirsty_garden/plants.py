"""Plant look-up: bundled database, iNaturalist and (optionally) Perenual."""

from __future__ import annotations

from difflib import SequenceMatcher
import json
import logging
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from aiohttp import ClientError, ClientSession, ClientTimeout

from .const import DOMAIN, INATURALIST_URL, PERENUAL_URL, VERSION

_LOGGER = logging.getLogger(__name__)
TIMEOUT = ClientTimeout(total=12)
HEADERS = {"User-Agent": f"HomeAssistant-{DOMAIN}/{VERSION}"}

# Perenual describes watering in words; these are the matching coefficients.
PERENUAL_KC = {"frequent": 0.8, "average": 0.5, "minimum": 0.25, "none": 0.12}
USER_FILE = "thirsty_garden_plants.json"
FALLBACK = "Perennial flower (generic)"


# Limits for the user's own plant file. A zero or a text here would otherwise
# break the calculation.
LIMITS = {
    "kc": (0.02, 2.0),
    "root_m": (0.05, 5.0),
    "p": (0.05, 0.9),
    "spread_cm": (1, 5000),
}
TEXT_LIMIT = 200


def _problem(item: Any) -> str | None:
    """Why an entry in the user's plant file cannot be used."""
    if not isinstance(item, dict) or not isinstance(item.get("name"), str):
        return "it needs a name"
    name = item["name"][:40]
    for key, (low, high) in LIMITS.items():
        value = item.get(key, low)
        if isinstance(value, bool) or not isinstance(value, int | float):
            return f"{name}: {key} must be a number"
        if not low <= value <= high:
            return f"{name}: {key} must be from {low} to {high}"
    if item.get("sun", "full") not in ("full", "part", "shade"):
        return f"{name}: sun must be full, part or shade"
    if not isinstance(item.get("scientific", ""), str):
        return f"{name}: scientific must be text"
    aliases = item.get("aliases", [])
    if not isinstance(aliases, list) or not all(isinstance(a, str) for a in aliases):
        return f"{name}: aliases must be a list of names"
    return None


def _text(value: Any) -> str:
    """Text from an online source, on one line and of sane length."""
    return " ".join(value.split())[:TEXT_LIMIT] if isinstance(value, str) else ""


def _https(value: Any) -> str | None:
    """A web address that is safe to store and show, or None."""
    if not isinstance(value, str) or len(value) > 500:
        return None
    try:
        parts = urlsplit(value)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            return None
        if parts.username or parts.password:
            return None
    except ValueError:
        return None
    return urlunsplit(parts._replace(scheme="https"))


def _similar(typed: str, name: str) -> bool:
    """Whether two names differ only by a typo or a space."""
    left, right = typed.replace(" ", ""), name.replace(" ", "")
    return len(left) > 4 and SequenceMatcher(None, left, right).ratio() >= 0.85


class PlantDatabase:
    """The bundled plant list plus the user's own additions."""

    def __init__(self, data: dict[str, Any], extra: list[dict[str, Any]]) -> None:
        """Index the plants."""
        self.generic: list[dict] = data["generic"]
        self.families: dict[str, dict] = data["families"]
        base = next(g for g in self.generic if g["name"] == FALLBACK)
        own = [
            {**base, "scientific": "", "aliases": [], **p, "basis": "your plant file"}
            for p in extra
        ]
        names = {p["name"].lower() for p in own}
        self.plants: list[dict] = own + [
            p for p in data["plants"] if p["name"].lower() not in names
        ]

    @classmethod
    def load(cls, config_dir: str) -> PlantDatabase:
        """Read the files. Blocking, so run in the executor."""
        data = json.loads(
            (Path(__file__).parent / "data" / "plants.json").read_text("utf-8")
        )
        extra: list[dict[str, Any]] = []
        user_file = Path(config_dir) / USER_FILE
        if user_file.exists():
            try:
                loaded = json.loads(user_file.read_text("utf-8"))
                for item in loaded if isinstance(loaded, list) else []:
                    if problem := _problem(item):
                        _LOGGER.error("Skipped an entry in %s: %s", USER_FILE, problem)
                    else:
                        extra.append(item)
            except (ValueError, TypeError, OSError) as err:
                _LOGGER.error("Could not read %s: %s", USER_FILE, err)
        return cls(data, extra)

    def search(self, query: str, limit: int = 8) -> list[dict]:
        """Rank plants against what the user typed."""
        text = " ".join(query.lower().split())
        words = text.split()
        if not words:
            return []
        scored = []
        for plant in self.plants:
            names = [plant["name"].lower(), *(a.lower() for a in plant["aliases"])]
            if plant["scientific"]:
                names.append(plant["scientific"].lower())
            if text in names:
                score = 0
            elif any(n.startswith(text) for n in names):
                score = 1
            elif any(set(words) <= set(n.replace("-", " ").split()) for n in names):
                score = 2
            elif any(text in n for n in names):
                score = 3
            elif part := max(
                (len(" ".join(w for w in n.split() if w != "tree"))
                 for n in names if len(n) > 3 and set(n.split()) <= set(words)),
                default=0,
            ):
                # "brandywine tomato" still finds Tomato; the fullest match wins.
                score = 5 - part / 100
            elif any(_similar(text, n) for n in names):
                score = 6  # misspellings
            else:
                continue
            scored.append((score, len(plant["name"]), plant["name"], plant))
        scored.sort(key=lambda item: item[:3])
        return [item[3] for item in scored[:limit]]

    def match(self, scientific: str, family: str | None) -> tuple[dict, str]:
        """Closest water-use figures for a scientific name."""
        name = scientific.lower().replace("×", "x").strip()
        for plant in self.plants:
            if plant["scientific"].lower() == name:
                return plant, "species"
        genus = name.split(" ")[0]
        related = [
            p for p in self.plants if p["scientific"].lower().split(" ")[0] == genus
        ]
        if related:
            # An entry for the whole genus beats an arbitrary sibling.
            related.sort(key=lambda p: " " in p["scientific"])
            return related[0], "genus"
        if family and family in self.families:
            return self.families[family], "family"
        return next(g for g in self.generic if g["name"] == FALLBACK), "default"


async def _get_json(session: ClientSession, url: str, params: dict | None) -> Any:
    """GET with errors turned into None; look-ups must never block adding."""
    try:
        async with session.get(
            url,
            params=params,
            headers=HEADERS,
            timeout=TIMEOUT,
            # Never carry an API key along to wherever a redirect points.
            allow_redirects="key" not in (params or {}),
        ) as response:
            if response.status != 200:
                _LOGGER.warning("Plant look-up: HTTP %s from %s", response.status, url)
                return None
            data = await response.json()
            return data if isinstance(data, dict) else None
    except (ClientError, TimeoutError, ValueError) as err:
        # Log the type only: the text can hold the request URL and API key.
        _LOGGER.warning("Plant look-up failed at %s: %s", url, type(err).__name__)
        return None


async def search_inaturalist(session: ClientSession, query: str) -> list[dict]:
    """Search plant names on iNaturalist (no key needed)."""
    data = await _get_json(
        session,
        f"{INATURALIST_URL}/taxa/autocomplete",
        {"q": query, "per_page": "20", "is_active": "true"},
    )
    out = []
    for taxon in (data or {}).get("results") or []:
        if not isinstance(taxon, dict) or taxon.get("iconic_taxon_name") != "Plantae":
            continue
        name = _text(taxon.get("name"))
        if not name or not isinstance(taxon.get("id"), int):
            continue
        if taxon.get("rank") not in ("genus", "species", "hybrid", "subspecies", "variety"):
            continue
        out.append(
            {
                "id": taxon["id"],
                "name": (_text(taxon.get("preferred_common_name")) or name).capitalize(),
                "scientific": name,
            }
        )
    return out[:6]


async def inaturalist_details(session: ClientSession, taxon_id: int) -> dict[str, Any]:
    """Family, photo and reference link for a taxon."""
    data = await _get_json(session, f"{INATURALIST_URL}/taxa/{int(taxon_id)}", None)
    results = (data or {}).get("results") or []
    if not results or not isinstance(results[0], dict):
        return {}
    taxon = results[0]
    details: dict[str, Any] = {}
    for ancestor in taxon.get("ancestors") or []:
        if ancestor.get("rank") == "family":
            details["family"] = _text(ancestor.get("name"))
    photo = taxon.get("default_photo") or {}
    # Only openly licensed photos are used, always with their credit line.
    if photo.get("license_code") and (address := _https(photo.get("medium_url"))):
        details["photo"] = address
        details["photo_credit"] = _text(photo.get("attribution")) or "iNaturalist"
    details["url"] = (
        _https(taxon.get("wikipedia_url"))
        or f"https://www.inaturalist.org/taxa/{taxon_id}"
    )
    return details


async def search_perenual(session: ClientSession, key: str, query: str) -> list[dict]:
    """Search Perenual (needs the user's free key)."""
    data = await _get_json(
        session, f"{PERENUAL_URL}/species-list", {"key": key, "q": query}
    )
    out = []
    for item in (data or {}).get("data") or []:
        if not isinstance(item, dict) or not isinstance(item.get("id"), int):
            continue
        names = item.get("scientific_name")
        names = [_text(n) for n in names] if isinstance(names, list) else [_text(names)]
        common = _text(item.get("common_name"))
        if not (names and names[0]) and not common:
            continue
        out.append(
            {
                "id": item["id"],
                "name": (common or names[0]).capitalize(),
                "scientific": names[0] if names else common,
            }
        )
    return out[:6]


async def perenual_details(
    session: ClientSession, key: str, species_id: int
) -> dict[str, Any]:
    """Watering and sun needs from Perenual."""
    data = await _get_json(
        session, f"{PERENUAL_URL}/species/details/{int(species_id)}", {"key": key}
    )
    if not isinstance(data, dict):
        return {}
    details: dict[str, Any] = {"family": _text(data.get("family"))}
    if kc := PERENUAL_KC.get(str(data.get("watering") or "").lower()):
        details["kc"] = kc
    sunlight = data.get("sunlight") or []
    if isinstance(sunlight, str):
        sunlight = [sunlight]
    text = " ".join(str(s) for s in sunlight).lower()
    if "full sun" in text:
        details["sun"] = "full"
    elif "part" in text:
        details["sun"] = "part"
    elif "shade" in text:
        details["sun"] = "shade"
    return details


def build_profile(
    db: PlantDatabase, name: str, scientific: str, source: str, details: dict[str, Any]
) -> dict[str, Any]:
    """Combine a looked-up plant with water-use figures."""
    base, level = db.match(scientific, details.get("family"))
    profile = {**base, "name": name, "scientific": scientific}
    profile["source"] = source
    profile["basis"] = {
        "species": base.get("basis", "estimate"),
        "genus": f"estimate from {base.get('name', 'a relative')}",
        "family": f"estimate for the family {details.get('family')}",
        "default": "generic estimate",
    }[level]
    # A species-specific rating beats a guess from a relative.
    if level != "species":
        if "kc" in details:
            profile["kc"] = details["kc"]
            profile["basis"] = f"{source} watering rating"
        if "sun" in details:
            profile["sun"] = details["sun"]
    for extra in ("photo", "photo_credit", "url"):
        if details.get(extra):
            profile[extra] = details[extra]
    return clean_profile(profile)


def clean_profile(profile: dict[str, Any]) -> dict[str, Any]:
    """Keep only what is stored with the plant."""
    keys = (
        "name", "scientific", "category", "kc", "root_m", "p", "sun", "spread_cm",
        "evergreen", "basis", "source", "photo", "photo_credit", "url",
    )
    out = {k: profile[k] for k in keys if k in profile}
    for key in ("url", "photo"):
        if key in out and not (address := _https(out[key])):
            del out[key]
        elif key in out:
            out[key] = address
    return out
