"""Robot des decks méta : lit les API officielles et écrit un JSON par jeu dans data/.

- Lorcana : API développeur Lorcanahunter (LORCANAHUNTER_CLIENT_ID / LORCANAHUNTER_CLIENT_SECRET).
- Riftbound : API TopDeck.gg (TOPDECK_API_KEY).

Les clés viennent uniquement des variables d'environnement (secrets GitHub). Aucun nom de joueur n'est écrit.
Riftbound : ni part de méta ni taux de victoire, car les règles de Riot interdisent de publier ces chiffres.
"""
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

DAYS = 30
MIN_PLAYERS = 32
MAX_EVENTS = 15
LISTS_PER_EVENT = 16
LISTS_PER_ARCHETYPE = 8
DATA = Path(__file__).resolve().parent / "data"
HUNTER = "https://lorcanahunter.com"
TOPDECK = "https://topdeck.gg/api"
SKIPPED_SECTIONS = ("side", "maybe", "token", "metadata")


def request(url, headers=None, body=None, tries=4):
    """Requête JSON ; attend et réessaie sur 429 et sur les erreurs passagères du serveur."""
    headers = {"User-Agent": "tcg-meta-robot", "Accept": "application/json", **(headers or {})}
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=headers), timeout=60) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                raise
            retry_after = error.headers.get("Retry-After") or ""
            wait = int(retry_after) if retry_after.isdigit() else 5 * 2 ** attempt
            if wait > 300:
                raise
            time.sleep(wait)


def keep_section(name):
    return not any(word in name.lower() for word in SKIPPED_SECTIONS)


# Lorcana


def hunter_token(client_id, secret):
    basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
    return request(f"{HUNTER}/api/oauth/token", {
        "Authorization": f"Basic {basic}",
        "Content-Type": "application/x-www-form-urlencoded",
    }, b"grant_type=client_credentials")["access_token"]


def lorcana_list(entry, event):
    """Une decklist Lorcanahunter au format publié, ou None si elle est vide."""
    deck = entry.get("deck") or {}
    cards = [{"q": line["quantity"], "n": line["card"]["name"]}
             for line in deck.get("cards") or []
             if line.get("card") and keep_section(line.get("section") or "")]
    if not cards:
        return None
    return {
        "placing": entry.get("standing"),
        "event": event["name"],
        "date": event.get("date"),
        "players": event.get("playerCount"),
        "record": "-".join(str(entry.get(key) or 0) for key in ("wins", "losses", "draws")),
        "cards": cards,
    }


def lorcana_feed(stats, events):
    """stats : réponse /archetypes ; events : [(tournoi, decklists)]."""
    lists = {}
    for event, entries in events:
        for entry in entries:
            archetype = (entry.get("deck") or {}).get("archetype") or {}
            item = lorcana_list(entry, event)
            if item and archetype.get("id") is not None:
                lists.setdefault(archetype["id"], []).append(item)
    return [{
        "id": f"lorcana-{stat['id']}",
        "name": stat["name"],
        "decks": stat["deckCount"],
        "share": round(stat["metaShare"] / 100, 4),
        "lists": best_lists(lists.get(stat["id"], [])),
    } for stat in sorted(stats["data"], key=lambda s: -s["deckCount"]) if stat["deckCount"] > 0]


def fetch_lorcana(now):
    token = hunter_token(os.environ["LORCANAHUNTER_CLIENT_ID"], os.environ["LORCANAHUNTER_CLIENT_SECRET"])

    def get(path, **params):
        time.sleep(1.1)  # 60 requêtes par minute au plus
        return request(f"{HUNTER}/api/v1/{path}?{urllib.parse.urlencode(params)}", {"Authorization": f"Bearer {token}"})

    stats = get("archetypes", days=DAYS, format="core")
    since = (now - timedelta(days=DAYS)).date().isoformat()
    found = get("tournaments", dateFrom=since, dateTo=now.date().isoformat(), format="core", limit=100)["data"]
    chosen = sorted((t for t in found if (t.get("playerCount") or 0) >= MIN_PLAYERS), key=lambda t: -t["playerCount"])
    events = []
    for tournament in chosen[:MAX_EVENTS]:
        try:
            page = get(f"tournaments/{tournament['id']}/decklists", limit=LISTS_PER_EVENT)
        except urllib.error.HTTPError as error:
            if error.code in (403, 404):  # listes gardées privées par l'organisateur
                continue
            raise
        events.append((tournament, page["data"]))
    return lorcana_feed(stats, events)


# Riftbound


def clean_name(name):
    """« Defy (OGN-045) » → « Defy »."""
    return re.sub(r"\s*\([A-Z0-9]{2,5}[-\s]?\w*(/\d+)?\)\s*$", "", name).strip()


def topdeck_cards(standing):
    """Cartes d'un classement TopDeck : deckObj structuré, sinon texte de la decklist (jamais une simple URL)."""
    cards = {}
    structured = standing.get("deckObj")
    if isinstance(structured, dict):
        for section, content in structured.items():
            if not isinstance(content, dict) or not keep_section(section):
                continue
            for name, info in content.items():
                count = info.get("count") if isinstance(info, dict) else info
                if isinstance(count, int) and count > 0:
                    cards[clean_name(name)] = cards.get(clean_name(name), 0) + count
    if not cards:
        keep = True
        for line in (standing.get("decklist") or "").replace("\\n", "\n").splitlines():
            line = line.strip()
            title = re.fullmatch(r"~~(.+)~~|([A-Za-z ]+):", line)
            if title:
                keep = keep_section(title[1] or title[2])
                continue
            match = re.fullmatch(r"(\d{1,2})x?\s+(.+)", line)
            if match and keep:
                name = clean_name(match[2])
                cards[name] = cards.get(name, 0) + int(match[1])
    return [{"q": count, "n": name} for name, count in cards.items()]


def riftbound_feed(tournaments):
    """Meilleures listes par Légende ; volontairement sans nombre de joueurs par Légende, part ni bilan."""
    legends = {}
    for tournament in tournaments:
        standings = tournament.get("standings") or []
        if tournament.get("isTeamEvent") or len(standings) < MIN_PLAYERS:
            continue
        date = datetime.fromtimestamp(tournament["startDate"], timezone.utc).date().isoformat()
        for placing, standing in enumerate(standings[:LISTS_PER_EVENT], start=1):
            leader = standing.get("leader")
            cards = topdeck_cards(standing)
            if not leader or not cards:
                continue
            if not any(card["n"].casefold() == leader.casefold() for card in cards):
                cards.insert(0, {"q": 1, "n": leader})
            legends.setdefault(leader, []).append({
                "placing": placing,
                "event": tournament["tournamentName"],
                "date": date,
                "players": len(standings),
                "cards": cards,
            })
    feed = [{"id": name, "name": name, "lists": best_lists(lists)} for name, lists in legends.items()]
    return sorted(feed, key=lambda legend: (legend["lists"][0]["placing"], -legend["lists"][0]["players"], legend["name"]))


def fetch_riftbound(now):
    # Colonnes limitées au nécessaire : pas de nom de joueur demandé.
    body = json.dumps({"game": "Riftbound", "format": "Constructed", "last": DAYS,
                       "participantMin": MIN_PLAYERS, "columns": ["decklist"]}).encode()
    return riftbound_feed(request(f"{TOPDECK}/v2/tournaments", {
        "Authorization": os.environ["TOPDECK_API_KEY"], "Content-Type": "application/json"}, body))


# Commun


def best_lists(lists):
    """Meilleures places d'abord, puis les plus gros tournois."""
    return sorted(lists, key=lambda l: (l["placing"] or 999, -(l["players"] or 0)))[:LISTS_PER_ARCHETYPE]


SOURCES = {
    "lorcana": (("LORCANAHUNTER_CLIENT_ID", "LORCANAHUNTER_CLIENT_SECRET"), fetch_lorcana,
                {"name": "Lorcanahunter", "url": "https://lorcanahunter.com"}),
    "riftbound": (("TOPDECK_API_KEY",), fetch_riftbound,
                  {"name": "TopDeck.gg", "url": "https://topdeck.gg"}),
}


def main():
    now = datetime.now(timezone.utc)
    failed = False
    DATA.mkdir(exist_ok=True)
    for game, (keys, fetch, source) in SOURCES.items():
        if not all(os.environ.get(key) for key in keys):
            print(f"{game} : clé absente, ignoré")
            continue
        try:
            archetypes = fetch(now)
            if not any(archetype["lists"] for archetype in archetypes):
                raise ValueError("aucune decklist reçue, ancien fichier gardé")
        except Exception as error:  # une source en panne ne bloque pas l'autre
            print(f"::error::{game} : {type(error).__name__} {error}")
            failed = True
            continue
        feed = {"version": 1, "game": game, "updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "days": DAYS,
                "minPlayers": MIN_PLAYERS, "source": source, "archetypes": archetypes}
        (DATA / f"{game}.json").write_text(json.dumps(feed, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"{game} : {len(archetypes)} archétypes, {sum(len(a['lists']) for a in archetypes)} listes")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
