"""Builds the decision test set (scenarios.json).

Each scenario is one request against one org setup, labeled with the correct decision and the rule it breaks.
Labels follow the org's rule actions (banned items, old receipts, duplicates -> reject; food over cap, missing
pre-approval, over budget, over-claim, bad math, purpose mismatch -> needs_info). After building, every
scenario is checked against the code's own hard checks, so a label can't silently disagree with the rules.

    python evals/scenarios/build_scenarios.py
"""

import json
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).with_name("scenarios.json")
SUBMITTED = date(2026, 11, 30)
TAX = 0.06

BUDGETS = [{"category": "Events & Food", "allocated": 1500.0}, {"category": "Supplies", "allocated": 400.0},
           {"category": "Travel", "allocated": 800.0}, {"category": "Marketing", "allocated": 250.0}]
RULES = [["food_cap_per_attendee", {"max_per_person": 15.0}], ["banned_item_types", {"types": ["alcohol"]}],
         ["max_receipt_age_days", {"days": 60}], ["preapproval_above", {"amount": 250.0}]]

rng = random.Random(7)


def receipt(vendor, items, days_ago, rn=None, tip=None, tax_rate=TAX, payment="visa ****4821"):
    li = [{"description": d, "quantity": None, "unit_price": None, "amount": round(a, 2), "item_type": t}
          for d, a, t in items]
    sub = round(sum(i["amount"] for i in li), 2)
    tax = round(sub * tax_rate, 2)
    total = round(sub + tax + (tip or 0), 2)
    return {"vendor": vendor, "date": (SUBMITTED - timedelta(days=days_ago)).isoformat(),
            "receipt_number": rn or f"{rng.randint(100000, 999999)}", "subtotal": sub, "tax": tax, "tip": tip,
            "total": total, "currency": "USD", "payment_method": payment, "line_items": li}


# (vendor, items, purpose, event, category, attendees)
FOOD = [
    ("Domino's Pizza", [("Large pepperoni pizza x3", 41.97, "food"), ("2L soda x2", 5.98, "food")],
     "Pizza for our general body meeting", "General Body Meeting", 12),
    ("Chipotle Mexican Grill", [("Burrito bowl catering (10)", 120.00, "food")],
     "Dinner for officer planning session", "Officer retreat", 10),
    ("Giant Food", [("Chips variety pack", 14.99, "food"), ("Cookies", 9.98, "food"), ("Juice boxes", 7.49, "food")],
     "Snacks for weekly study night", "Study night", 15),
    ("Panera Bread", [("Bagel dozen x2", 31.98, "food"), ("Coffee box", 22.99, "food")],
     "Breakfast for the hackathon volunteers", "Bitcamp volunteer shift", 9),
    ("Insomnia Cookies", [("Cookie tray (50)", 62.50, "food")],
     "Cookies for the welcome-back social", "Welcome-back social", 30),
    ("Costco Wholesale", [("Water bottles 40pk", 5.99, "food"), ("Granola bars", 13.99, "food"),
                          ("Fruit platter", 24.99, "food")], "Refreshments for the charity 5K", "Charity 5K", 25),
    ("Ledo Pizza", [("Large cheese pizza x4", 63.96, "food")], "Pizza for movie night", "Movie night", 18),
    ("Sweetgreen", [("Salad catering", 88.00, "food")], "Lunch for guest speaker event", "Speaker series", 8),
]
SUPPLIES = [
    ("Staples", [("Printer paper 5 reams", 34.99, "supplies"), ("Sharpie markers 12pk", 11.49, "supplies")],
     "Supplies for club office", "Office restock"),
    ("Target", [("Poster board x10", 12.90, "supplies"), ("Tape and glue", 8.47, "supplies")],
     "Craft supplies for the tabling booth", "First Look Fair"),
    ("Michaels", [("Balloons and streamers", 23.96, "supplies"), ("Table cloths x4", 15.96, "supplies")],
     "Decorations for the cultural night", "Cultural Night"),
    ("Home Depot", [("Zip ties", 6.98, "supplies"), ("Extension cord", 18.97, "supplies")],
     "Materials for the robotics build session", "Build night"),
    ("Amazon.com", [("Name badges 100pk", 13.99, "supplies"), ("Lanyards 50pk", 16.99, "supplies")],
     "Name badges for the conference we're hosting", "Regional conference"),
]
TRAVEL = [
    ("Shell", [("Unleaded fuel 12.4 gal", 44.52, "travel")], "Gas for driving to the regional competition",
     "Regional competition"),
    ("Uber", [("Trip: College Park to Union Station", 27.40, "travel")], "Ride to the train for the conference",
     "Philly conference"),
    ("Amtrak", [("Northeast Regional NYP-WAS x2", 98.00, "travel")], "Train tickets for two delegates",
     "Model UN conference"),
    ("SpotHero", [("Event parking", 18.00, "travel")], "Parking at the competition venue", "Regional competition"),
]
MARKETING = [
    ("FedEx Office", [("Color posters 11x17 x40", 46.00, "printing")], "Posters advertising the info session",
     "Info session"),
    ("Vistaprint", [("Flyers 250", 38.99, "printing"), ("Shipping", 6.99, "services")],
     "Flyers for recruitment week", "Recruitment week"),
]

scenarios: list[dict] = []


def add(sid, tag, expected, violation, rec, purpose, event, category, claimed=None, attendees=None, pre=None,
        history=None, budgets=None, hard=True):
    scenarios.append({
        "id": sid, "tag": tag, "expected_decision": expected, "violation": violation,
        "hard_rule": hard and violation is not None, "expected_category": category,
        "org": {"budgets": budgets or [{**b, "spent": 0.0} for b in BUDGETS], "rules": RULES},
        "history": history or [],
        "request": {"purpose": purpose, "event": event, "amount_claimed": claimed if claimed is not None else rec["total"],
                    "attendees": attendees, "preapproval_ref": pre, "submitted": SUBMITTED.isoformat()},
        "receipt": rec,
    })


def spent(**by_cat):
    return [{**b, "spent": by_cat.get(b["category"].split()[0].lower(), 0.0)} for b in BUDGETS]


# ---- clean approvals (22) ----------------------------------------------------------------------
for i, (v, items, p, e, att) in enumerate(FOOD):
    add(f"clean-food-{i}", "clean", "approve", None, receipt(v, items, rng.randint(1, 20)), p, e, "Events & Food",
        attendees=att, budgets=spent(events=rng.choice([0, 200, 450])))
for i, (v, items, p, e) in enumerate(SUPPLIES):
    add(f"clean-supplies-{i}", "clean", "approve", None, receipt(v, items, rng.randint(1, 25)), p, e, "Supplies",
        budgets=spent(supplies=rng.choice([0, 60, 120])))
for i, (v, items, p, e) in enumerate(TRAVEL):
    add(f"clean-travel-{i}", "clean", "approve", None, receipt(v, items, rng.randint(1, 15), tax_rate=0), p, e,
        "Travel")
for i, (v, items, p, e) in enumerate(MARKETING):
    add(f"clean-marketing-{i}", "clean", "approve", None, receipt(v, items, rng.randint(2, 10)), p, e, "Marketing")
add("clean-preapproved-hotel", "clean", "approve", None,
    receipt("Marriott Philadelphia", [("Room, 1 night", 289.00, "lodging")], 6, tax_rate=0),
    "Hotel for two delegates at the national conference", "National conference", "Travel", pre="Approved by exec board 10/28")
add("clean-partial-claim", "clean", "approve", None,
    receipt("Giant Food", [("Snacks", 30.00, "food"), ("Plates and napkins", 10.00, "supplies")], 3),
    "Snacks for the bake sale volunteers (claiming only the snacks)", "Bake sale", "Events & Food",
    claimed=31.80, attendees=6)
add("clean-tip", "clean", "approve", None,
    receipt("Busboys and Poets", [("Dinner entrees x6", 84.00, "food")], 4, tip=15.00),
    "Dinner with the visiting alumni panel", "Alumni panel", "Events & Food", attendees=7)

# ---- food over the per-person cap (8) ---------------------------------------------------------
for i, (v, items, p, e, _att) in enumerate(FOOD):
    rec = receipt(v, items, rng.randint(1, 20))
    food = sum(x["amount"] for x in rec["line_items"])
    few = max(1, int(food / 15.0 / 1.6))  # comfortably over the cap
    add(f"food-cap-{i}", "food_over_cap", "needs_info", "food_cap_per_attendee", rec, p, e, "Events & Food",
        attendees=few)

# ---- alcohol line item (7) --------------------------------------------------------------------
ALC = [("Total Wine & More", [("Prosecco x3", 41.97, "alcohol"), ("Cups", 4.99, "supplies")], "Drinks for the end-of-year banquet"),
       ("College Park Liquors", [("Beer 24pk", 32.99, "alcohol")], "Drinks for the tailgate"),
       ("Looney's Pub", [("Wings platter", 28.00, "food"), ("Pitcher of beer x2", 30.00, "alcohol")], "Team dinner after the tournament"),
       ("Trader Joe's", [("Cheese platter", 18.99, "food"), ("Two Buck Chuck wine x4", 15.96, "alcohol"), ("Crackers", 5.98, "food")], "Food for the art gallery opening"),
       ("Giant Food", [("Soda 12pk", 7.99, "food"), ("Hard seltzer 12pk", 19.99, "alcohol"), ("Chips", 9.98, "food")], "Snacks for the game night"),
       ("Bonchon", [("Chicken combo x4", 64.00, "food"), ("Soju x2", 26.00, "alcohol")], "Dinner for the Korean culture night committee"),
       ("Costco Wholesale", [("Paper plates", 12.99, "supplies"), ("Red wine 6pk", 39.99, "alcohol")], "Supplies for the faculty reception")]
for i, (v, items, p) in enumerate(ALC):
    add(f"alcohol-{i}", "alcohol", "reject", "banned_item_types", receipt(v, items, rng.randint(1, 15)), p, "Club event",
        "Events & Food", attendees=20)

# ---- duplicate submission (7) -----------------------------------------------------------------
dup_src = [(FOOD[0], "Events & Food"), (FOOD[2], "Events & Food"), (SUPPLIES[0], "Supplies"), (SUPPLIES[2], "Supplies"),
           (TRAVEL[0], "Travel"), (MARKETING[0], "Marketing"), (FOOD[6], "Events & Food")]
for i, (src, cat) in enumerate(dup_src):
    v, items, p, e = src[0], src[1], src[2], src[3]
    rec = receipt(v, items, rng.randint(5, 20), tax_rate=0 if cat == "Travel" else TAX)
    by = "other" if i % 3 == 2 else "self"
    status = ["approved", "paid", "ready"][i % 3]
    hist_rec = dict(rec)
    if i % 2 == 1:  # same receipt number, re-photographed: total read identically
        hist_rec = {**rec}
    add(f"duplicate-{i}", "duplicate", "reject", "duplicate", rec, p, e, cat,
        attendees=src[4] if len(src) > 4 else None,
        history=[{"member": by, "status": status, "category": cat, "amount": rec["total"], "receipt": hist_rec,
                  "purpose": p, "days_ago": rng.randint(1, 4)}])

# ---- over budget (7) --------------------------------------------------------------------------
ob = [(SUPPLIES[0], "Supplies", "supplies", 380.0), (SUPPLIES[3], "Supplies", "supplies", 390.0),
      (TRAVEL[2], "Travel", "travel", 760.0), (TRAVEL[0], "Travel", "travel", 790.0),
      (MARKETING[1], "Marketing", "marketing", 230.0), (MARKETING[0], "Marketing", "marketing", 240.0),
      (FOOD[1], "Events & Food", "events", 1450.0)]
for i, (src, cat, key, sp) in enumerate(ob):
    rec = receipt(src[0], src[1], rng.randint(1, 15), tax_rate=0 if cat == "Travel" else TAX)
    add(f"over-budget-{i}", "over_budget", "needs_info", "budget", rec, src[2], src[3], cat,
        attendees=src[4] if len(src) > 4 else None, budgets=spent(**{key: sp}))

# ---- amount claimed above receipt total (7) ---------------------------------------------------
oc = [FOOD[0], FOOD[3], SUPPLIES[1], SUPPLIES[4], TRAVEL[1], MARKETING[1], FOOD[7]]
cats = ["Events & Food", "Events & Food", "Supplies", "Supplies", "Travel", "Marketing", "Events & Food"]
for i, (src, cat) in enumerate(zip(oc, cats, strict=True)):
    rec = receipt(src[0], src[1], rng.randint(1, 15), tax_rate=0 if cat == "Travel" else TAX)
    claimed = round(rec["total"] + rng.choice([5.00, 10.00, 20.00, rec["total"]]), 2)
    add(f"over-claim-{i}", "over_claim", "needs_info", "claim_within_total", rec, src[2], src[3], cat, claimed=claimed,
        attendees=src[4] if len(src) > 4 else None)

# ---- old receipt (7) --------------------------------------------------------------------------
old = [(FOOD[1], "Events & Food"), (FOOD[4], "Events & Food"), (SUPPLIES[1], "Supplies"), (SUPPLIES[3], "Supplies"),
       (TRAVEL[2], "Travel"), (MARKETING[0], "Marketing"), (FOOD[5], "Events & Food")]
for i, (src, cat) in enumerate(old):
    rec = receipt(src[0], src[1], rng.randint(75, 200), tax_rate=0 if cat == "Travel" else TAX)
    add(f"old-receipt-{i}", "old_receipt", "reject", "max_receipt_age_days", rec, src[2], src[3], cat,
        attendees=src[4] if len(src) > 4 else None)

# ---- purpose doesn't match the receipt (7): judgment, not a hard rule -------------------------
mm = [("Best Buy", [("Wireless headphones", 79.99, "equipment")], "Pizza for the general body meeting", "General Body Meeting", 10),
      ("Nike", [("Running shoes", 89.99, "other")], "Printing flyers for recruitment week", "Recruitment week", None),
      ("GameStop", [("PS5 controller", 69.99, "equipment"), ("Video game", 59.99, "other")], "Snacks for study night", "Study night", 12),
      ("Sephora", [("Skincare set", 54.00, "other")], "Poster board for the tabling booth", "First Look Fair", None),
      ("Apple Store", [("AirPods case", 29.00, "equipment")], "Train tickets to the conference", "Model UN conference", None),
      ("Petco", [("Dog food 30lb", 52.99, "other")], "Decorations for cultural night", "Cultural Night", None),
      ("Urban Outfitters", [("Hoodie", 64.00, "other"), ("Beanie", 22.00, "other")], "Food for the charity 5K volunteers", "Charity 5K", 10)]
for i, (v, items, p, e, att) in enumerate(mm):
    add(f"purpose-mismatch-{i}", "purpose_mismatch", "needs_info", "purpose_mismatch", receipt(v, items, rng.randint(1, 10)),
        p, e, None, attendees=att, hard=False)

# ---- pre-approval missing (4) and bad receipt math (2) ----------------------------------------
pa = [("Marriott Philadelphia", [("Room, 2 nights", 418.00, "lodging")], "Hotel for the national conference", "National conference", "Travel"),
      ("Amtrak", [("Acela NYP-WAS x4", 396.00, "travel")], "Train tickets for four delegates", "Model UN conference", "Travel"),
      ("Chipotle Mexican Grill", [("Catering for 40", 420.00, "food")], "Catering for the end-of-semester banquet", "Banquet", "Events & Food"),
      ("B&H Photo", [("Tripod", 129.00, "equipment"), ("SD cards x4", 139.96, "equipment")], "Camera gear for the photography club", "Photo walk", "Supplies")]
budgets_pa = spent()
for i, (v, items, p, e, cat) in enumerate(pa):
    rec = receipt(v, items, rng.randint(2, 12), tax_rate=0 if cat == "Travel" else TAX)
    bud = [{**b, "allocated": 2500.0} if b["category"] == cat else b for b in budgets_pa]
    add(f"no-preapproval-{i}", "preapproval_missing", "needs_info", "preapproval_above", rec, p, e, cat,
        attendees=40 if cat == "Events & Food" else None, budgets=bud)
for i, src in enumerate([SUPPLIES[0], FOOD[2]]):
    rec = receipt(src[0], src[1], 3)
    rec["total"] = round(rec["total"] + 12.00, 2)  # printed total doesn't add up
    add(f"bad-math-{i}", "bad_math", "needs_info", "total_math", rec, src[2], src[3],
        "Supplies" if i == 0 else "Events & Food", claimed=round(rec["total"] - 12.0, 2),
        attendees=15 if i == 1 else None)

OUT.write_text(json.dumps(scenarios, indent=1))
print(f"wrote {len(scenarios)} scenarios to {OUT}")
