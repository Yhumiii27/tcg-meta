import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import collecte


def tournament(name, count, **extra):
    standings = [{"leader": "Ornn, Fire Below the Mountain", "name": "Secret",
                  "deckObj": {"Mainboard": {"Defy (OGN-045)": {"count": 3}}, "Sideboard": {"Smite": {"count": 2}}}}]
    standings += [{} for _ in range(count - 1)]
    return {"tournamentName": name, "startDate": 1795867200, "standings": standings, **extra}


class Riftbound(unittest.TestCase):
    def test_feed_has_lists_without_statistics_or_names(self):
        feed = collecte.riftbound_feed([tournament("Petit", 40), tournament("Grand", 500), tournament("Trop petit", 10),
                                        tournament("Duos", 60, isTeamEvent=True)])
        self.assertEqual(len(feed), 1)
        self.assertEqual(set(feed[0]), {"id", "name", "lists"})
        self.assertEqual([l["event"] for l in feed[0]["lists"]], ["Grand", "Petit"])
        self.assertEqual(feed[0]["lists"][0]["cards"], [{"q": 1, "n": "Ornn, Fire Below the Mountain"}, {"q": 3, "n": "Defy"}])
        self.assertNotIn("Secret", json.dumps(feed))
        self.assertNotIn("record", feed[0]["lists"][0])

    def test_text_decklist(self):
        text = "~~Legend~~\\n1 Jinx, Loose Cannon\\n~~Mainboard~~\\n3x Defy\\n~~Sideboard~~\\n2 Smite"
        self.assertEqual(collecte.topdeck_cards({"decklist": text}),
                         [{"q": 1, "n": "Jinx, Loose Cannon"}, {"q": 3, "n": "Defy"}])

    def test_url_decklist_is_ignored(self):
        self.assertEqual(collecte.topdeck_cards({"decklist": "https://exemple.test/deck/1"}), [])


class Lorcana(unittest.TestCase):
    def test_feed(self):
        stats = {"data": [{"id": 1, "name": "Peu joué", "deckCount": 1, "metaShare": 5.0},
                          {"id": 7, "name": "Amber / Sapphire", "deckCount": 20, "metaShare": 15.5}]}
        event = {"name": "DLC", "date": "2026-12-18", "playerCount": 1516}
        entry = {"standing": 2, "wins": 9, "losses": 1, "draws": None, "player": {"name": "Secret"},
                 "deck": {"archetype": {"id": 7}, "cards": [
                     {"quantity": 4, "section": "Main Deck", "card": {"name": "Elsa - Spirit of Winter"}},
                     {"quantity": 1, "section": "Main Deck", "card": None}]}}
        feed = collecte.lorcana_feed(stats, [(event, [entry, {"standing": 3, "deck": None}])])
        self.assertEqual([a["name"] for a in feed], ["Amber / Sapphire", "Peu joué"])
        self.assertEqual(feed[0]["share"], 0.155)
        self.assertEqual(feed[0]["lists"][0]["record"], "9-1-0")
        self.assertEqual(feed[0]["lists"][0]["cards"], [{"q": 4, "n": "Elsa - Spirit of Winter"}])
        self.assertEqual(feed[1]["lists"], [])
        self.assertNotIn("Secret", json.dumps(feed))


if __name__ == "__main__":
    unittest.main()
