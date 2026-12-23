import unittest

from .pastures import pasture_context, project_pastures


FARM = "farm-demo"


def state():
    return {
        "farm": {"id": FARM},
        "pastures": [
            {"id": "p1", "farmId": FARM, "name": "Manga", "polygon": [[-1, -1], [-1, 1], [1, 1]]},
            {"id": "p2", "farmId": FARM, "name": "Braquiária", "polygon": [[2, 2], [2, 3], [3, 3]]},
            {"id": "outro", "farmId": "other", "name": "Fora", "polygon": []},
        ],
        "groups": [{"id": "g1", "farmId": FARM, "name": "Primeiro", "milkingsPerDay": 2}],
        "occupancies": [{"id": "o1", "groupId": "g1", "pastureId": "p1", "start": "2026-01-05", "end": None}],
        "assignments": [
            {"id": "a1", "animalId": "cow1", "groupId": "g1", "start": "2026-01-07", "end": None},
            {"id": "a2", "animalId": "cow2", "groupId": "g1", "start": "2026-01-01", "end": "2026-01-10"},
        ],
        "animals": [{"id": "cow1", "name": "Mimosa", "tag": "10"}, {"id": "cow2", "name": "Estrela", "tag": "20"}],
    }


class PastureTest(unittest.TestCase):
    def context(self, at, origins, snapshot=None):
        snapshot = snapshot or state()
        projected = project_pastures(snapshot, FARM)
        return pasture_context(projected, {"date": at}, origins, snapshot["animals"])

    def test_projection_is_scoped_and_keeps_map_geometry(self):
        projected = project_pastures(state(), FARM)
        self.assertEqual([row["id"] for row in projected["pastures"]], ["p1", "p2"])
        self.assertEqual(projected["pastures"][0]["polygon"], [[-1, -1], [-1, 1], [1, 1]])
        self.assertEqual(projected["occupancies"][0]["pastureId"], "p1")

    def test_confirmed_origin_calculates_only_intersection_time_per_animal(self):
        context = self.context("2026-01-15", {"g1": "p1"})
        self.assertEqual(context["origins"], {"g1": "p1"})
        self.assertEqual({row["animalId"]: row["days"] for row in context["suggestions"]}, {"cow1": 8})
        self.assertEqual(context["suggestions"][0]["basis"], "lotacao+ocupacao_confirmadas")

    def test_unconfirmed_or_ambiguous_origin_never_invents_duration(self):
        context = self.context("2026-01-15", [
            {"groupId": "g1", "pastureId": "p1", "confirmed": True},
            {"groupId": "g1", "pastureId": "p2", "confirmed": True},
        ])
        self.assertEqual(context["ambiguousGroups"], ["g1"])
        self.assertEqual(context["suggestions"], [])
        context = self.context("2026-01-15", {})
        self.assertEqual(len(context["pastures"]), 2)
        self.assertEqual(context["suggested_origins"], {"g1": "p1"})
        self.assertEqual(context["suggestions"], [])

    def test_occupancy_and_membership_conflicts_are_not_durations(self):
        snapshot = state()
        snapshot["assignments"].append(snapshot["assignments"][0] | {"id": "a3"})
        self.assertEqual(self.context("2026-01-15", {"g1": "p1"}, snapshot)["suggestions"], [])
        snapshot["occupancies"].append(snapshot["occupancies"][0] | {"id": "o2", "pastureId": "p2"})
        self.assertEqual(self.context("2026-01-15", {"g1": "p1"}, snapshot)["suggested_origins"], {})

    def test_missing_or_invalid_scope_fails_closed(self):
        bad = state()
        bad["pastures"].append({"id": "broken", "farmId": FARM, "polygon": "not-a-polygon"})
        self.assertEqual(len(project_pastures(bad, FARM)["pastures"]), 2)
        with self.assertRaises(ValueError):
            pasture_context(state(), {"date": "not-a-date"}, {})


if __name__ == "__main__":
    unittest.main()
