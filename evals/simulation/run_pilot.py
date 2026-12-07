"""Simulated pilot: synthetic orgs and members push realistic receipt photos through the real API.

Everything after the upload is the production code path: the FastAPI submit endpoint (file sniffing, storage),
vision extraction with the real model, basic checks, the tool-calling agent, the guardrail, the treasurer
decision endpoint, and the metrics endpoint. Only the people are simulated:

* members are scripted: who submits what, with which purpose, claim, attendee count and pre-approval
* receipts are rendered images made to look like phone photos (rotation, blur, uneven light, noise, JPEG)
* the treasurer is an oracle that decides from ground truth the simulator tracks itself (its own budget
  ledger, its own list of approved receipts for duplicates, the org's rules applied to the TRUE receipt),
  independently of what the model extracted

So the numbers measure the system (extraction, decisions, cost, latency) under a realistic request stream.
They do not measure people: no review time, no real agreement or reply-edit behaviour.

    python evals/simulation/run_pilot.py --model gemini:gemini-3.5-flash-lite --per-org 45
"""

import argparse
import io
import json
import os
import random
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORK = Path(os.environ.get("PILOT_DIR", "D:/dev-cache/docflow-pilot"))


def setup_env(model: str) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    db = WORK / "pilot.db"
    if db.exists():
        db.unlink()
    os.environ.update({
        "DATABASE_URL": f"sqlite:///{db.as_posix()}", "LOCAL_STORAGE_DIR": str(WORK / "uploads"),
        "STORAGE_BACKEND": "local", "PROCESS_MODE": "sync", "API_JWT_SECRET": "pilot-secret-" + "x" * 32,
        "EXTRACTION_MODEL": model, "AGENT_MODEL": model, "LANGFUSE_PUBLIC_KEY": "", "LANGFUSE_SECRET_KEY": "",
    })
    sys.path.insert(0, str(ROOT / "backend"))


# ---------------------------------------------------------------------------------------------------------
# Synthetic world
# ---------------------------------------------------------------------------------------------------------

ORGS = [
    {"name": "Terrapin Robotics (sim)",
     "budgets": {"Events & Food": 900, "Supplies": 700, "Travel": 600, "Marketing": 150},
     "rules": [("food_cap_per_attendee", {"max_per_person": 15.0}), ("banned_item_types", {"types": ["alcohol"]}),
               ("max_receipt_age_days", {"days": 60}), ("preapproval_above", {"amount": 250.0})],
     "map": {"food": "Events & Food", "supplies": "Supplies", "travel": "Travel", "marketing": "Marketing"}},
    {"name": "Cultural Student Association (sim)",
     "budgets": {"Events & Food": 1400, "Decorations & Supplies": 300, "Publicity": 200},
     "rules": [("food_cap_per_attendee", {"max_per_person": 12.0}),
               ("banned_item_types", {"types": ["alcohol", "gift"]}),
               ("max_receipt_age_days", {"days": 45}), ("max_amount_per_request", {"amount": 400.0})],
     "map": {"food": "Events & Food", "supplies": "Decorations & Supplies", "marketing": "Publicity",
             "travel": None}},
    {"name": "Debate Society (sim)",
     "budgets": {"Tournament Travel": 1100, "Events & Food": 350, "Supplies": 150},
     "rules": [("food_cap_per_attendee", {"max_per_person": 20.0}), ("banned_item_types", {"types": ["alcohol"]}),
               ("max_receipt_age_days", {"days": 90}), ("preapproval_above", {"amount": 150.0})],
     "map": {"food": "Events & Food", "supplies": "Supplies", "travel": "Tournament Travel", "marketing": None}},
]
FIRST = ["Maya", "Sam", "Priya", "Jordan", "Diego", "Aisha", "Kevin", "Lena", "Omar", "Grace", "Tyler", "Mei",
         "Noah", "Fatima", "Chris", "Ananya", "Ben", "Zoe"]
LAST = ["Patel", "Okafor", "Nguyen", "Kim", "Ramirez", "Cohen", "Johnson", "Ali", "Chen", "Brooks", "Singh", "Lopez"]

# vendor, address, items[(receipt text, amount, item_type)], purpose, event, kind, tip?
FOOD = [
    ("DOMINO'S PIZZA #4417", "7313 Baltimore Ave, College Park MD",
     [("LG HAND TOSSED PEPPERONI", 15.99), ("LG HAND TOSSED PEPPERONI", 15.99), ("LG CHEESE PIZZA", 13.99),
      ("2-LITER COKE", 3.49)], "Pizza for the general body meeting", "General body meeting", False),
    ("CHIPOTLE MEXICAN GRILL", "4502 Knox Rd, College Park MD",
     [("BURRITO BOWL CATERING x12", 131.40), ("CHIPS & GUAC LG", 14.75)],
     "Dinner for the officer planning session", "Officer retreat", False),
    ("GIANT FOOD #0193", "6000 Greenbelt Rd, Greenbelt MD",
     [("LAYS VARIETY 30CT", 15.49), ("OREO FAMILY SZ", 5.29), ("CAPRI SUN 10PK", 4.99), ("CAPRI SUN 10PK", 4.99),
      ("PAPER PLATES 50CT", 3.99)], "Snacks for study night", "Study night", False),
    ("PANERA BREAD #601", "7150 Baltimore Ave, College Park MD",
     [("BAGEL BAKER'S DOZEN", 15.99), ("BAGEL BAKER'S DOZEN", 15.99), ("COFFEE TOGO BOX", 22.99),
      ("CREAM CHEESE TUB x2", 7.98)], "Breakfast for the hackathon volunteers", "Hackathon volunteer shift", False),
    ("INSOMNIA COOKIES", "4423 Lehigh Rd, College Park MD",
     [("COOKIE TRAY 50", 62.50), ("MILK 1/2 GAL", 4.25)], "Cookies for the welcome-back social",
     "Welcome-back social", False),
    ("LEDO PIZZA", "4509 Calvert Rd, College Park MD",
     [("XL CHEESE", 21.99), ("XL CHEESE", 21.99), ("XL PEPPERONI", 23.99), ("GARLIC KNOTS", 6.99)],
     "Pizza for movie night", "Movie night", True),
    ("SWEETGREEN", "8250 Baltimore Ave, College Park MD",
     [("HARVEST BOWL", 14.95), ("HARVEST BOWL", 14.95), ("KALE CAESAR", 13.45), ("GUACAMOLE GREENS", 14.25),
      ("SPARKLING WATER x4", 11.80)], "Lunch with the guest speaker", "Speaker series", True),
    ("TROPICAL SMOOTHIE CAFE", "7419 Baltimore Ave, College Park MD",
     [("SMOOTHIE 24OZ x8", 51.92), ("CHICKEN WRAP x4", 35.96)], "Food for the e-board meeting",
     "E-board meeting", False),
    ("WEGMANS", "11712 Bowie Rd, Hanover MD",
     [("FRUIT PLATTER LG", 34.99), ("VEGGIE TRAY", 24.99), ("HUMMUS 32OZ", 7.99), ("PITA CHIPS", 4.49),
      ("SPRING WATER 24PK", 5.49)], "Refreshments for the cultural showcase rehearsal", "Showcase rehearsal",
     False),
]
SUPPLIES = [
    ("STAPLES #1197", "10100 Baltimore Ave, College Park MD",
     [("COPY PAPER 5RM CASE", 34.99), ("SHARPIE 12PK BLK", 11.49), ("POST-IT SUPER 12PK", 18.99)],
     "Supplies for the club office", "Office restock"),
    ("TARGET T-1849", "6100 Greenbelt Rd, Greenbelt MD",
     [("POSTER BOARD 22X28", 1.29 * 10), ("SCOTCH TAPE 6PK", 8.49), ("ELMERS GLUE STICK 12", 6.99)],
     "Craft supplies for the tabling booth", "Involvement fair"),
    ("MICHAELS #9310", "8800 Centre Park Dr, Columbia MD",
     [("BALLOONS 72CT", 7.99), ("BALLOONS 72CT", 7.99), ("CREPE STREAMER", 3.99), ("PLASTIC TABLECLOTH", 3.99 * 4),
      ("STRING LIGHTS 100CT", 12.99)], "Decorations for cultural night", "Cultural night"),
    ("THE HOME DEPOT #2558", "10403 Baltimore Ave, Beltsville MD",
     [("ZIP TIES 100PK", 6.98), ("EXT CORD 25FT", 18.97), ("WD-40 11OZ", 7.48), ("PVC PIPE 1IN 10FT x3", 17.94)],
     "Materials for the robot build night", "Build night"),
    ("MICRO CENTER", "1776 E Jefferson St, Rockville MD",
     [("ARDUINO UNO R4", 27.50), ("JUMPER WIRE KIT", 9.99), ("SERVO MG996R x4", 39.96), ("SOLDER 0.8MM", 12.99)],
     "Electronics for the robot arm project", "Build night"),
    ("UMD BOOK CENTER", "Stamp Student Union, College Park MD",
     [("NAME BADGE 100PK", 13.99), ("LANYARD 50PK", 16.99), ("CLIPBOARD x6", 17.94)],
     "Name badges for the tournament we're hosting", "Home tournament"),
]
TRAVEL = [
    ("SHELL", "9200 Baltimore Ave, College Park MD", [("UNLEADED 12.418 GAL @ 3.589", 44.57)],
     "Gas for driving the team to the regional", "Regional competition"),
    ("UBER", "uber.com/receipts", [("Trip fare", 22.10), ("Booking fee", 3.75), ("Tolls", 1.55)],
     "Ride to Union Station for the conference", "Philly conference"),
    ("AMTRAK", "amtrak.com", [("NE REGIONAL WAS-NYP ADULT", 49.00), ("NE REGIONAL WAS-NYP ADULT", 49.00)],
     "Train tickets for two tournament delegates", "Yale tournament"),
    ("SPOTHERO", "spothero.com", [("Event parking 6hr", 18.00)], "Parking at the competition venue",
     "Regional competition"),
    ("HAMPTON INN NEW HAVEN", "100 Pond Lily Ave, New Haven CT",
     [("ROOM CHARGE 11/14", 129.00), ("ROOM TAX", 19.09)], "Hotel for the tournament team", "Yale tournament"),
    ("ENTERPRISE RENT-A-CAR", "7100 Baltimore Ave, College Park MD",
     [("MINIVAN 2 DAYS", 138.00), ("CONCESSION RECOVERY FEE", 15.32)], "Van rental to drive to the tournament",
     "Penn tournament"),
]
MARKETING = [
    ("FEDEX OFFICE #0912", "7356 Baltimore Ave, College Park MD",
     [("COLOR 11X17 x40", 46.00), ("LAMINATE 11X17 x4", 11.96)], "Posters for the info session", "Info session"),
    ("VISTAPRINT", "vistaprint.com", [("FLYERS 250CT", 38.99), ("SHIPPING STANDARD", 6.99)],
     "Flyers for the involvement fair", "Involvement fair"),
    ("STICKER MULE", "stickermule.com", [("DIE CUT STICKERS 3X3 x100", 69.00)], "Club stickers to hand out at events",
     "Involvement fair"),
]
TYPES = {"food": "food", "supplies": "supplies", "travel": "travel", "marketing": "printing"}
ALCOHOL = [("BLUE MOON 6PK", 10.99), ("CORONA 12PK", 18.49), ("BARTENURA MOSCATO", 13.99)]
GIFTS = [("AMAZON GIFT CARD", 50.00), ("VISA GIFT CARD", 25.00)]
# purpose says one thing, the receipt is plainly personal or unrelated
MISMATCH = [
    ("BEST BUY #0412", "3700 Easton Ave, Bowie MD", [("APPLE AIRPODS PRO 2", 189.99)], "equipment",
     "Supplies for the club office", "Office restock", "supplies"),
    ("SEPHORA", "Tysons Galleria, McLean VA", [("FENTY GLOSS BOMB", 21.00), ("RARE BEAUTY BLUSH", 23.00)], "other",
     "Snacks for study night", "Study night", "food"),
    ("GAMESTOP #6123", "6211 Greenbelt Rd, Greenbelt MD", [("DUALSENSE CONTROLLER", 69.99)], "equipment",
     "Materials for the robot build night", "Build night", "supplies"),
    ("NIKE FACTORY STORE", "Arundel Mills, Hanover MD", [("AIR MAX 90", 94.97)], "other",
     "Gas for driving the team to the regional", "Regional competition", "travel"),
    ("PETSMART #1520", "6300 Ivy Ln, Greenbelt MD", [("DOG FOOD 30LB", 54.99), ("CHEW TOY", 8.99)], "other",
     "Refreshments for the general body meeting", "General body meeting", "food"),
    ("TICKETMASTER", "ticketmaster.com", [("CONCERT TICKET GA x2", 118.00), ("SERVICE FEE", 21.40)], "services",
     "Posters for the info session", "Info session", "marketing"),
]


class World:
    """Builds the request stream for one org and keeps the ground truth ledger."""

    def __init__(self, org: dict, rng: random.Random, today: date):
        self.org, self.rng, self.today = org, rng, today
        self.rules = dict(org["rules"])
        self.spent = {c: 0.0 for c in org["budgets"]}
        self.approved: list[dict] = []  # true receipts of approved requests (for duplicates)

    def _items(self, raw, itype):
        return [{"description": d, "amount": round(a, 2), "item_type": itype} for d, a in raw]

    def _receipt(self, vendor, addr, items, days_ago, tip=False, tax_rate=None):
        sub = round(sum(i["amount"] for i in items), 2)
        rate = self.rng.choice([0.06, 0.06, 0.06, 0.0635, 0.10]) if tax_rate is None else tax_rate
        tax = round(sub * rate, 2)
        tipv = round(sub * self.rng.choice([0.15, 0.18, 0.20]), 2) if tip else None
        return {"vendor": vendor, "address": addr, "date": (self.today - timedelta(days=days_ago)).isoformat(),
                "receipt_number": f"{self.rng.randint(1000, 9999)}-{self.rng.randint(100000, 999999)}",
                "subtotal": sub, "tax": tax, "tax_rate": rate, "tip": tipv, "total": round(sub + tax + (tipv or 0), 2),
                "payment_method": f"{self.rng.choice(['VISA', 'MASTERCARD', 'AMEX', 'DEBIT'])} ****{self.rng.randint(1000, 9999)}",
                "line_items": items}

    def make(self, kind: str) -> dict | None:
        """One request of a given scenario kind. Returns None if the org can't produce it."""
        rng, m = self.rng, self.org["map"]
        cap = self.rules.get("food_cap_per_attendee", {}).get("max_per_person")
        age_limit = self.rules["max_receipt_age_days"]["days"]
        days = rng.randint(1, min(age_limit - 5, 30))
        ref, attendees, mismatch = None, None, False
        if kind == "duplicate":
            if not self.approved:
                return None
            orig = rng.choice(self.approved)
            return {**orig, "kind": "duplicate", "dup_of": orig["seq"], "photo_seed": rng.random()}
        if kind == "mismatch":
            options = [x for x in MISMATCH if m.get(x[6])]
            vendor, addr, raw, itype, purpose, event, cat_kind = rng.choice(options)
            rec = self._receipt(vendor, addr, self._items(raw, itype), days)
            category, mismatch = m[cat_kind], True
            attendees = rng.randint(8, 20) if cat_kind == "food" else None
        else:
            pools = [p for p in ("food", "supplies", "travel", "marketing") if m.get(p)]
            if kind in ("food_cap", "alcohol", "gift"):
                pool = "food"
            elif kind == "preapproval":
                if "preapproval_above" not in self.rules:
                    return None
                pool = rng.choice([p for p in ("travel", "food") if m.get(p)])
            elif kind == "max_amount":
                if "max_amount_per_request" not in self.rules:
                    return None
                pool = "food"
            else:
                pool = rng.choice(pools + ["food"])  # food is the most common real request
            src = {"food": FOOD, "supplies": SUPPLIES, "travel": TRAVEL, "marketing": MARKETING}[pool]
            entry = rng.choice(src)
            vendor, addr, raw, purpose, event = entry[:5]
            tip = entry[5] if pool == "food" else False
            items = self._items(raw, TYPES[pool])
            if kind == "preapproval" or kind == "max_amount":
                big = self.rules.get("preapproval_above", self.rules.get("max_amount_per_request"))["amount"]
                scale = (big * rng.uniform(1.15, 1.6)) / max(sum(i["amount"] for i in items), 1)
                items = [{**i, "description": i["description"] + " (CATERING)" if pool == "food" else i["description"],
                          "amount": round(i["amount"] * scale, 2)} for i in items]
            if kind == "alcohol":
                items.append({"description": rng.choice(ALCOHOL)[0], "amount": rng.choice(ALCOHOL)[1],
                              "item_type": "alcohol"})
            if kind == "gift":
                if "gift" not in self.rules["banned_item_types"]["types"]:
                    return None
                g = rng.choice(GIFTS)
                items.append({"description": g[0] + " (RAFFLE)", "amount": g[1], "item_type": "gift"})
                purpose = "Snacks and a raffle prize for the general meeting"
            if kind == "old":
                days = age_limit + rng.randint(5, 40)
            rec = self._receipt(vendor, addr, items, days, tip=tip)
            category = m[pool]
            if pool == "food":
                food = sum(i["amount"] for i in items if i["item_type"] == "food")
                if kind == "food_cap":
                    attendees = max(1, int(food // (cap * rng.uniform(1.3, 2.2))))
                else:
                    attendees = int(food // (cap * rng.uniform(0.45, 0.9))) + 1
            if kind == "preapproval_ok":
                kind = "clean"
            if self.rules.get("preapproval_above") and rec["total"] > self.rules["preapproval_above"]["amount"] \
                    and kind != "preapproval":
                ref = f"E-board vote {rng.randint(1, 12)}/{rng.randint(1, 28)}"  # big clean requests come approved
        claim = rec["total"]
        if kind == "over_claim":
            claim = round(rec["total"] + rng.choice([5.0, 10.0, 20.0, round(rec["total"] * 0.25, 2)]), 2)
        elif kind == "partial" or (kind == "clean" and rec["tip"] and rng.random() < 0.5):
            claim = round(rec["total"] - (rec["tip"] or round(rec["total"] * 0.2, 2)), 2)  # tip not reimbursed
        return {"kind": kind, "receipt": rec, "category": category, "purpose": purpose, "event": event,
                "attendees": attendees, "preapproval_ref": ref, "claim": claim, "mismatch": mismatch,
                "photo_seed": rng.random()}

    def truth(self, r: dict) -> tuple[str, list[str]]:
        """The correct decision from the org's rules applied to the TRUE receipt and the simulator's ledger."""
        rec, why_reject, why_info = r["receipt"], [], []
        banned = set(self.rules.get("banned_item_types", {}).get("types", []))
        if any(i["item_type"] in banned for i in rec["line_items"]):
            why_reject.append("banned_item_types")
        age = (self.today - date.fromisoformat(rec["date"])).days
        if age > self.rules["max_receipt_age_days"]["days"]:
            why_reject.append("max_receipt_age_days")
        if "max_amount_per_request" in self.rules and r["claim"] > self.rules["max_amount_per_request"]["amount"]:
            why_reject.append("max_amount_per_request")
        if r["kind"] == "duplicate":
            why_reject.append("duplicate")
        cap = self.rules.get("food_cap_per_attendee", {}).get("max_per_person")
        food = sum(i["amount"] for i in rec["line_items"] if i["item_type"] == "food")
        if cap and food > 0 and (not r["attendees"] or food / r["attendees"] > cap + 0.005):
            why_info.append("food_cap_per_attendee")
        pa = self.rules.get("preapproval_above")
        if pa and r["claim"] > pa["amount"] and not r["preapproval_ref"]:
            why_info.append("preapproval_above")
        if r["claim"] > rec["total"] + 0.005:
            why_info.append("claim_within_total")
        if r["claim"] > self.org["budgets"][r["category"]] - self.spent[r["category"]] + 0.005:
            why_info.append("budget")
        if r["mismatch"]:
            why_info.append("purpose_mismatch")
        if why_reject:
            return "reject", why_reject + why_info
        return ("needs_info" if why_info else "approve"), why_info

    def record(self, r: dict, decision: str) -> None:
        if decision == "approve":
            self.spent[r["category"]] += r["claim"]
            self.approved.append(r)


def plan(n: int, rng: random.Random) -> list[str]:
    """Roughly what a semester looks like: mostly clean requests, about a third with a problem."""
    mix = (["clean"] * 58 + ["partial"] * 6 + ["food_cap"] * 7 + ["alcohol"] * 4 + ["gift"] * 2 + ["old"] * 4
           + ["over_claim"] * 5 + ["preapproval"] * 4 + ["max_amount"] * 2 + ["mismatch"] * 5 + ["duplicate"] * 5)
    kinds = [rng.choice(mix) for _ in range(n)]
    return kinds


# ---------------------------------------------------------------------------------------------------------
# Receipt photos
# ---------------------------------------------------------------------------------------------------------

FONTS = ["consola.ttf", "cour.ttf", "lucon.ttf", "arial.ttf", "consolab.ttf"]
DATE_FMTS = ["%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%b %d, %Y", "%d-%b-%Y"]


def receipt_lines(rec: dict, rng: random.Random) -> list[str]:
    d = date.fromisoformat(rec["date"])
    w = 34
    lines = [rec["vendor"].center(w), rec["address"][:w].center(w),
             f"({rng.randint(200, 989)}) {rng.randint(200, 999)}-{rng.randint(1000, 9999)}".center(w), "",
             f"{d.strftime(rng.choice(DATE_FMTS))}  {rng.randint(7, 22):02d}:{rng.randint(0, 59):02d}",
             f"TRANS #{rec['receipt_number']}   REG {rng.randint(1, 9)}",
             f"CASHIER: {rng.choice(['JESS', 'MIKE', 'T.', 'ANA', 'SELF CHECKOUT'])}", "-" * w]
    for it in rec["line_items"]:
        desc = it["description"][:23]
        lines.append(f"{desc:<23}{it['amount']:>10.2f}")
    lines += ["-" * w, f"{'SUBTOTAL':<23}{rec['subtotal']:>10.2f}",
              f"{'TAX ' + format(rec['tax_rate'] * 100, '.2f') + '%':<23}{rec['tax']:>10.2f}"]
    if rec["tip"]:
        lines.append(f"{'TIP':<23}{rec['tip']:>10.2f}")
    lines += [f"{'TOTAL':<23}{rec['total']:>10.2f}", "", f"{rec['payment_method']:<23}{rec['total']:>10.2f}",
              f"AUTH CODE {rng.randint(100000, 999999)}   APPROVED", "",
              f"ITEMS SOLD {len(rec['line_items'])}", rng.choice(["THANK YOU FOR SHOPPING!", "THANK YOU, COME AGAIN",
                                                               "RETURNS WITHIN 30 DAYS W/ RECEIPT", "Rate us online!"]),
              "", "|| |||| | ||| || |||| ||| | ||"]
    return lines


def photo(rec: dict, seed: float) -> bytes:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont

    rng = random.Random(seed)
    lines = receipt_lines(rec, rng)
    size = rng.randint(20, 26)
    try:
        font = ImageFont.truetype(rng.choice(FONTS), size)
    except OSError:
        font = ImageFont.load_default(size=size)
    lh = int(size * 1.35)
    paper = tuple(rng.randint(236, 252) for _ in range(3))
    img = Image.new("RGB", (int(size * 0.62 * 36) + 50, 50 + lh * len(lines)), paper)
    d = ImageDraw.Draw(img)
    ink = rng.randint(20, 70)
    for i, line in enumerate(lines):
        fade = rng.randint(0, 40) if rng.random() < 0.15 else 0  # thermal print fading
        d.text((25 + rng.randint(-1, 1), 25 + lh * i), line, fill=(ink + fade,) * 3, font=font)
    # lay it on a table, rotate a little, light it unevenly, blur and add sensor noise
    bg = Image.new("RGB", (img.width + rng.randint(120, 300), img.height + rng.randint(120, 300)),
                   tuple(rng.randint(60, 150) for _ in range(3)))
    rot = img.rotate(rng.uniform(-4, 4), expand=True, fillcolor=bg.getpixel((0, 0)), resample=Image.BICUBIC)
    bg.paste(rot, ((bg.width - rot.width) // 2 + rng.randint(-30, 30), (bg.height - rot.height) // 2))
    grad = Image.linear_gradient("L").resize(bg.size).rotate(rng.choice([0, 90, 180, 270]))
    shade = Image.new("RGB", bg.size, (0, 0, 0))
    bg = Image.composite(shade, bg, grad.point(lambda v: int(v * rng.uniform(0.15, 0.35))))
    if rng.random() < 0.25:  # a quick, low-resolution, shaky photo
        w, h = bg.size
        f = rng.uniform(0.45, 0.6)
        bg = bg.resize((int(w * f), int(h * f)), Image.BILINEAR).rotate(rng.uniform(-3, 3), fillcolor=(90, 90, 90))
        bg = bg.filter(ImageFilter.GaussianBlur(rng.uniform(0.6, 1.0)))
    else:
        bg = bg.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 1.1)))
    noise = Image.effect_noise(bg.size, rng.uniform(6, 14)).convert("RGB")
    bg = Image.blend(bg, noise, 0.06)
    out = io.BytesIO()
    bg.save(out, "JPEG", quality=rng.randint(60, 85))
    return out.getvalue()


# ---------------------------------------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------------------------------------

def norm(s: str | None) -> str:
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def vendor_ok(pred: str | None, true: str) -> bool:
    p, t = norm(pred), norm(true.split("#")[0])
    return bool(p) and (p in t or t in p or p[:6] == t[:6])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemini:gemini-3.5-flash-lite")
    ap.add_argument("--per-org", type=int, default=45)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default=str(ROOT / "evals" / "results" / "pilot.json"))
    a = ap.parse_args()
    setup_env(a.model)

    import jwt
    from fastapi.testclient import TestClient
    from sqlalchemy import select

    from app.config import get_settings
    from app.db import Base, SessionLocal, engine
    from app.main import app
    from app.models import AgentRun, Extraction

    Base.metadata.create_all(engine)
    s = get_settings()
    client = TestClient(app)

    def auth(email, name):
        t = jwt.encode({"email": email, "name": name, "aud": s.api_jwt_audience, "exp": int(time.time()) + 3600},
                       s.api_jwt_secret, algorithm="HS256")
        return {"Authorization": f"Bearer {t}"}

    rng = random.Random(a.seed)
    today = date.today()
    rows, names = [], iter(rng.sample([f"{f} {last}" for f in FIRST for last in LAST], 60))
    t_start = time.time()
    for oi, org in enumerate(ORGS):
        tname = next(names)
        th = auth(f"treasurer{oi}@pilot.example.edu", tname)
        client.post("/orgs", json={"name": org["name"], "with_defaults": False}, headers=th).raise_for_status()
        client.put("/org/budgets", json=[{"category": c, "allocated": v} for c, v in org["budgets"].items()],
                   headers=th).raise_for_status()
        client.put("/org/rules", json=[{"rule_type": t, "params": p} for t, p in org["rules"]],
                   headers=th).raise_for_status()
        invite = client.get("/org", headers=th).json()["invite_code"]
        members = []
        for k in range(rng.randint(6, 9)):
            nm = next(names)
            h = auth(f"m{oi}_{k}@pilot.example.edu", nm)
            client.post("/orgs/join", json={"invite_code": invite}, headers=h).raise_for_status()
            members.append((nm, h))
        world = World(org, rng, today)
        seq = 0
        for kind in plan(a.per_org, rng):
            r = world.make(kind)
            if r is None:
                r = world.make("clean")
            seq += 1
            if r["kind"] != "duplicate":
                r["seq"] = seq
            truth, why = world.truth(r)
            nm, mh = rng.choice(members)
            img = photo(r["receipt"], r["photo_seed"])
            form = {"purpose": r["purpose"], "amount_claimed": str(r["claim"]), "event": r["event"]}
            if r["attendees"]:
                form["attendees"] = str(r["attendees"])
            if r["preapproval_ref"]:
                form["preapproval_ref"] = r["preapproval_ref"]
            t0 = time.time()
            resp = client.post("/requests", data=form, files={"file": ("receipt.jpg", img, "image/jpeg")}, headers=mh)
            wall = time.time() - t0
            resp.raise_for_status()
            rid = resp.json()["id"]
            detail = client.get(f"/requests/{rid}", headers=th).json()
            with SessionLocal() as db:
                ex = db.scalars(select(Extraction).where(Extraction.request_id == rid).order_by(Extraction.id.desc())).first()
                run = db.scalars(select(AgentRun).where(AgentRun.request_id == rid).order_by(AgentRun.id.desc())).first()
                f = (ex.fields_json if ex and ex.valid else None) or {}
                row = {
                    "org": org["name"], "request_id": rid, "kind": r["kind"], "truth": truth, "truth_reasons": why,
                    "true_category": r["category"], "status": detail["status"],
                    "extraction_valid": bool(ex and ex.valid), "extraction_cost": ex.cost_usd if ex else 0,
                    "extraction_latency_ms": ex.latency_ms if ex else 0,
                    "agent_decision": run.agent_decision if run else None, "final": run.decision if run else None,
                    "guardrail_applied": bool(run and run.guardrail_applied), "agent_category": run.category if run else None,
                    "agent_error": run.error if run else None, "tool_calls": len(run.tool_calls_json or []) if run else 0,
                    "agent_cost": run.cost_usd if run else 0, "agent_latency_ms": run.latency_ms if run else 0,
                    "failed_checks": [c["id"] for c in (run.checks_json or []) if c.get("status") == "fail"] if run else [],
                    "wall_s": round(wall, 2),
                    "ex": {"vendor": vendor_ok(f.get("vendor"), r["receipt"]["vendor"]),
                           "date": f.get("date") == r["receipt"]["date"],
                           "total": f.get("total") is not None and abs(f["total"] - r["receipt"]["total"]) < 0.011,
                           "subtotal": f.get("subtotal") is not None and abs(f["subtotal"] - r["receipt"]["subtotal"]) < 0.011,
                           "tax": f.get("tax") is not None and abs(f["tax"] - r["receipt"]["tax"]) < 0.011,
                           "n_items": len(f.get("line_items") or []) == len(r["receipt"]["line_items"]),
                           "alcohol_flagged": any(i.get("item_type") == "alcohol" for i in f.get("line_items") or [])
                           == any(i["item_type"] == "alcohol" for i in r["receipt"]["line_items"])},
                }
            # the simulated treasurer decides from ground truth, sends the agent's draft as the reply
            body = {"decision": truth}
            if truth == "approve":
                body["category"] = r["category"]
            client.post(f"/requests/{rid}/decision", json=body, headers=th).raise_for_status()
            world.record(r, truth)
            rows.append(row)
            print(f"{org['name'][:18]:18s} #{rid:3d} {r['kind']:12s} truth={truth:10s} final={str(row['final']):10s} "
                  f"status={row['status']:12s} ${row['extraction_cost'] + row['agent_cost']:.4f} {wall:5.1f}s", flush=True)
        row_metrics = client.get("/org/metrics", headers=th).json()
        rows.append({"org_metrics": org["name"], **row_metrics})

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"model": a.model, "seed": a.seed, "date": today.isoformat(),
                               "minutes": round((time.time() - t_start) / 60, 1), "rows": rows}, indent=1))
    print(f"\nwrote {out}")


if __name__ == "__main__":
    tempfile.tempdir = str(WORK)
    main()
