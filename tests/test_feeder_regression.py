"""Independent enumeration checks for the feeder conflict heuristic."""
from itertools import combinations, product
import random
import unittest
from feeder import conflict_edges, rank_feeders


def reference_edges(feeders, finals):
    keys = list(feeders)
    edges = set()
    options = [
        [feeders[key]["winner"]] if feeders[key].get("winner") else ["a", "b"]
        for key in keys
    ]
    for outcomes in product(*options):
        chosen = dict(zip(keys, outcomes))
        participants = {}
        for final, matches in finals.items():
            participants[final] = set().union(
                *(set(feeders[match]["side_" + chosen[match]]) for match in matches)
            )
        for left, right in combinations(finals, 2):
            if participants[left] & participants[right]:
                edges.add((left, right))
    return edges


class FeederEnumerationTests(unittest.TestCase):
    def test_conflict_closure_matches_exhaustive_outcome_enumeration(self):
        rng = random.Random(173)
        finals = {"singles": ["a", "b"], "mixed": ["c", "d"], "doubles": ["e", "f"]}
        for _ in range(40):
            feeders = {}
            for key in "abcdef":
                first, second = rng.sample("abcdefghijkl", 2)
                feeders[key] = {
                    "side_a": [first], "side_b": [second],
                    "probability_a": rng.random(),
                    "winner": rng.choice([None, None, "a", "b"]),
                }
            before = reference_edges(feeders, finals)
            self.assertEqual(conflict_edges(feeders, finals), before)
            for result in rank_feeders(feeders, finals):
                key = result["feeder_id"]
                outcomes = []
                for winner in ("a", "b"):
                    variant = {name: dict(data) for name, data in feeders.items()}
                    variant[key]["winner"] = winner
                    after = reference_edges(variant, finals)
                    self.assertTrue(after <= before)
                    outcomes.append(len(before - after))
                p = feeders[key]["probability_a"]
                self.assertAlmostEqual(result["expected_removed"], p * outcomes[0] + (1-p) * outcomes[1])


if __name__ == "__main__":
    unittest.main()
