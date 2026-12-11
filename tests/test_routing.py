import itertools
import random

from app.services import overpass, routing


def test_fallback_loads_18_unique_codes():
    items = overpass.load_buca_containers()
    codes = [i["code"] for i in items]
    assert len(items) == 18
    assert codes == [f"BUCA-{n:03d}" for n in range(1, 19)]
    assert all(i["source"] == "fallback" for i in items)


def test_two_opt_matches_brute_force_with_fixed_ends():
    random.seed(7)
    pts = [(38.37 + random.random() * 0.04, 27.14 + random.random() * 0.06) for _ in range(8)]
    d = [[routing.road_estimate_m(a, b) for b in pts] for a in pts]
    best = min(itertools.permutations(range(2, 7)), key=lambda p: routing.path_cost([0, 1, *p, 7], d))
    start = [0, 1] + routing.nearest_neighbor(1, list(range(2, 7)), d) + [7]
    opt = routing.two_opt(start, d, fixed_prefix=2, fixed_suffix=1)
    assert opt[:2] == [0, 1] and opt[-1] == 7
    assert abs(routing.path_cost(opt, d) - routing.path_cost([0, 1, *best, 7], d)) < 1e-6


def test_plan_dispatch_urgent_first_and_depot_last():
    items = overpass.load_buca_containers()
    stops = [routing.Stop("container", i["code"], i["street"], i["lat"], i["lon"], fill=i["fill_level"]) for i in items]
    depot = routing.Stop("depot", "DEPO", "Tesis", overpass.DEPOT["lat"], overpass.DEPOT["lon"])
    plan = routing.plan_dispatch((depot.lat, depot.lon), stops[6], stops[7:10], depot, use_osrm=False)
    assert plan.stops[0].code == stops[6].code
    assert plan.stops[-1].type == "depot" and plan.stops[-1].frac == 1.0
    fracs = [s.frac for s in plan.stops]
    assert fracs == sorted(fracs)
    assert plan.distance_m > 0 and plan.duration_s > 0
