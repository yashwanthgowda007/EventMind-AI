"""Structured reference rules grounded directly in the three sample PDFs.

Keeping exact catalogue numbers and safety thresholds here guarantees that
budget arithmetic, venue capacities, and rule checks never suffer from LLM
hallucination — while CrewAI agents perform real LLM reasoning over these
facts plus the ChromaDB RAG passages.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any

# Grounded in Venue_Rules_and_Capacity_2026_27.pdf (Pages 1-2)
# and Event_Cost_Catalogue_2026_27.pdf (Page 1, Section 1.1)
VENUES: list[dict[str, Any]] = [
    {
        "name": "Innovation Lab",
        "capacity": 50,
        "type": "Indoor, AC",
        "fee": 2000,
        "deposit": 1500,
        "best_for": ["workshop", "hackathon", "coding"],
        "indoor": True,
        "allows_food": False,
        "allows_loud_music": False,
        "citation": "Venue Rules & Capacity [SAMPLE], Page 1, Section 1.2; Event Cost Catalogue [SAMPLE], Page 1, Section 1.1",
    },
    {
        "name": "CS Seminar Hall",
        "capacity": 80,
        "type": "Indoor, AC",
        "fee": 1500,
        "deposit": 1500,
        "best_for": ["seminar", "workshop", "guest lecture", "talk", "quiz", "meeting"],
        "indoor": True,
        "allows_food": False,
        "allows_loud_music": False,
        "citation": "Venue Rules & Capacity [SAMPLE], Page 1, Section 1.2; Event Cost Catalogue [SAMPLE], Page 1, Section 1.1",
    },
    {
        "name": "Mini Auditorium (C-Block Hall)",
        "capacity": 180,
        "type": "Indoor, AC",
        "fee": 5000,
        "deposit": 2000,
        "best_for": ["seminar", "workshop", "hackathon", "quiz", "debate", "conference", "technical"],
        "indoor": True,
        "allows_food": False,
        "allows_loud_music": True,
        "citation": "Venue Rules & Capacity [SAMPLE], Page 1, Section 1.2; Event Cost Catalogue [SAMPLE], Page 1, Section 1.1",
    },
    {
        "name": "Amphitheatre",
        "capacity": 300,
        "type": "Outdoor, Open-Air",
        "fee": 8000,
        "deposit": 3000,
        "best_for": ["cultural", "music", "open mic", "seminar", "community"],
        "indoor": False,
        "allows_food": True,
        "allows_loud_music": False,
        "citation": "Venue Rules & Capacity [SAMPLE], Page 2, Section 2.1; Event Cost Catalogue [SAMPLE], Page 1, Section 1.1",
    },
    {
        "name": "Basketball Court Arena",
        "capacity": 400,
        "type": "Outdoor, Floodlit",
        "fee": 7500,
        "deposit": 3000,
        "best_for": ["sports", "cultural", "expo", "fest", "concert", "dj"],
        "indoor": False,
        "allows_food": True,
        "allows_loud_music": True,
        "citation": "Venue Rules & Capacity [SAMPLE], Page 2, Section 2.1; Event Cost Catalogue [SAMPLE], Page 1, Section 1.1",
    },
    {
        "name": "Main Auditorium",
        "capacity": 500,
        "type": "Indoor, AC",
        "fee": 18000,
        "deposit": 5000,
        "best_for": ["cultural", "conference", "annual", "technical", "symposium", "seminar", "fest"],
        "indoor": True,
        "allows_food": False,
        "allows_loud_music": True,
        "citation": "Venue Rules & Capacity [SAMPLE], Page 2, Section 2.1; Event Cost Catalogue [SAMPLE], Page 1, Section 1.1",
    },
    {
        "name": "Central Quadrangle Lawn",
        "capacity": 800,
        "type": "Outdoor, Lawn",
        "fee": 10000,
        "deposit": 5000,
        "best_for": ["cultural", "fest", "concert", "dj", "expo", "sports", "annual"],
        "indoor": False,
        "allows_food": True,
        "allows_loud_music": True,
        "citation": "Venue Rules & Capacity [SAMPLE], Page 2, Section 2.1; Event Cost Catalogue [SAMPLE], Page 1, Section 1.1",
    },
]

VENUE_BY_NAME = {v["name"].lower(): v for v in VENUES}

PROHIBITED_TERMS = {
    "alcohol": "Alcohol is strictly prohibited on campus (Guidelines, Page 2, Section 2.2).",
    "liquor": "Alcohol is strictly prohibited on campus (Guidelines, Page 2, Section 2.2).",
    "beer": "Alcohol is strictly prohibited on campus (Guidelines, Page 2, Section 2.2).",
    "tobacco": "Tobacco/vaping products are strictly prohibited (Guidelines, Page 2, Section 2.2).",
    "smoke machine": "Smoke/fog machines are strictly prohibited indoors as they trigger fire alarms (Venue Rules, Page 3, Section 3.2; Guidelines, Page 2, Section 2.2).",
    "fog machine": "Fog machines are strictly prohibited indoors (Venue Rules, Page 3, Section 3.2; Guidelines, Page 2, Section 2.2).",
    "pyrotechnic": "Pyrotechnics/fireworks are strictly prohibited (Guidelines, Page 2, Section 2.2).",
    "firework": "Fireworks/pyrotechnics are strictly prohibited (Guidelines, Page 2, Section 2.2).",
    "open flame": "Open flames/candles are strictly prohibited indoors (Guidelines, Page 2, Section 2.2; Venue Rules, Page 3, Section 3.2).",
    "sky lantern": "Sky lanterns are strictly prohibited on campus (Guidelines, Page 2, Section 2.2).",
    "candle": "Candles/open flames are strictly prohibited indoors (Venue Rules, Page 3, Section 3.2).",
    "helium balloon": "Helium balloons are prohibited in Main/Mini Auditorium (Venue Rules, Page 3, Section 3.2).",
    "plastic bottle": "Single-use plastic bottles are banned on campus (Guidelines, Page 3, Section 3.1; Cost Catalogue, Page 3, Section 3.1).",
}

COST_REF = {
    "av_basic": ("Basic PA System (2 Mics + Speakers)", 2500, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "av_concert": ("Concert Sound & Stage Lighting Rig", 15000, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "led_wall": ("LED Wall Backdrop (12×8 ft)", 20000, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "projector": ("Projector & Screen Package", 1500, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "decor_std": ("Stage Decoration — Standard", 4000, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "decor_prem": ("Stage Decoration — Premium", 12000, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "generator": ("Backup Generator (25 kVA)", 6500, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "photo_student": ("Photography & Videography — Student Media Club", 2000, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "photo_pro": ("Photography & Videography — Professional Agency", 12000, "Cost Catalogue [SAMPLE], Page 2, Section 2.1"),
    "guard": ("Security Guard (1 per 75 participants)", 1200, "Cost Catalogue [SAMPLE], Page 2, Section 2.2"),
    "first_aid": ("First-Aid Kit & Medical Volunteer", 1500, "Cost Catalogue [SAMPLE], Page 2, Section 2.2"),
    "cert_digital": ("Digital Certificates & E-Badges", 0, "Cost Catalogue [SAMPLE], Page 2, Section 2.2"),
    "cert_print": ("Printed Certificates", 20, "Cost Catalogue [SAMPLE], Page 2, Section 2.2"),
    "banner_std": ("Standard Banners & Posters", 1500, "Cost Catalogue [SAMPLE], Page 2, Section 2.2"),
    "banner_full": ("Full Event Branding Package", 5000, "Cost Catalogue [SAMPLE], Page 2, Section 2.2"),
    "trophies": ("Trophies & Mementos Pack", 3000, "Cost Catalogue [SAMPLE], Page 2, Section 2.2"),
    "food_none": ("Water Dispensers Only (Free)", 0, "Cost Catalogue [SAMPLE], Page 3, Section 3.1"),
    "food_snack": ("Standard Snack Box", 80, "Cost Catalogue [SAMPLE], Page 3, Section 3.1"),
    "food_hightea": ("High-Tea Buffet", 150, "Cost Catalogue [SAMPLE], Page 3, Section 3.1"),
    "food_lunch": ("Full Veg Lunch Meal", 250, "Cost Catalogue [SAMPLE], Page 3, Section 3.1"),
}


def find_venue(name: str) -> dict[str, Any] | None:
    key = (name or "").strip().lower()
    if key in VENUE_BY_NAME:
        return VENUE_BY_NAME[key]
    for v in VENUES:
        if key and (key in v["name"].lower() or v["name"].lower() in key):
            return v
    return None


def recommend_suitable_venue(
    participants: int,
    event_type: str,
    requirements: str,
    prefer_cheapest: bool = False,
) -> dict[str, Any] | None:
    """Select the best venue that strictly meets capacity and activity rules."""
    req_l = f"{event_type} {requirements}".lower()
    needs_loud = any(k in req_l for k in ["dj", "concert", "band", "rock", "music night", "dance"])
    needs_computers = any(k in req_l for k in ["hackathon", "computer", "workstation", "lab"])

    candidates = [v for v in VENUES if v["capacity"] >= participants]
    if needs_loud:
        loud_ok = [v for v in candidates if v["allows_loud_music"]]
        if loud_ok:
            candidates = loud_ok
    if needs_computers and participants <= 50:
        lab = [v for v in candidates if v["name"] == "Innovation Lab"]
        if lab:
            return lab[0]

    if not candidates:
        return None

    if prefer_cheapest:
        candidates.sort(key=lambda v: (v["fee"], v["capacity"]))
    else:
        candidates.sort(key=lambda v: (v["capacity"], v["fee"]))
    return candidates[0]


def calculate_budget(
    event: dict[str, Any],
    venue: dict[str, Any],
    low_cost_mode: bool = False,
) -> dict[str, Any]:
    """Compute exact grounded INR budget from Event Cost Catalogue."""
    participants = int(event["participants"])
    req_l = f"{event.get('event_type', '')} {event.get('requirements', '')}".lower()
    items: list[dict[str, Any]] = []

    def add(name: str, unit_cost: int, qty: int, citation: str, note: str = ""):
        items.append(
            {
                "item": name,
                "unit_cost": unit_cost,
                "quantity": qty,
                "total": unit_cost * qty,
                "citation": citation,
                "note": note,
            }
        )

    # 1. Venue
    add(
        f"Venue Fee: {venue['name']}",
        venue["fee"],
        1,
        "Event Cost Catalogue [SAMPLE], Page 1, Section 1.1",
        f"Refundable deposit ₹{venue['deposit']:,} tracked separately",
    )

    # 2. AV & Stage
    wants_concert = any(k in req_l for k in ["concert", "dj", "band", "cultural", "stage lighting", "fest"])
    wants_led = "led wall" in req_l or "led screen" in req_l
    if wants_concert and not low_cost_mode:
        n, c, cit = COST_REF["av_concert"]
        add(n, c, 1, cit)
    else:
        n, c, cit = COST_REF["av_basic"]
        add(n, c, 1, cit, "Cost-optimized AV" if (wants_concert and low_cost_mode) else "")

    if wants_led and not low_cost_mode:
        n, c, cit = COST_REF["led_wall"]
        add(n, c, 1, cit)

    # 3. Decor & Branding
    wants_prem_decor = any(k in req_l for k in ["premium decor", "floral", "grand stage", "full decor", "theme"])
    if wants_prem_decor and not low_cost_mode:
        n, c, cit = COST_REF["decor_prem"]
        add(n, c, 1, cit)
    elif wants_concert or wants_prem_decor or "conference" in req_l:
        n, c, cit = COST_REF["decor_std"]
        add(n, c, 1, cit)

    wants_branding = any(k in req_l for k in ["branding", "standee", "photo booth", "lanyard"])
    if wants_branding and not low_cost_mode:
        n, c, cit = COST_REF["banner_full"]
        add(n, c, 1, cit)
    else:
        n, c, cit = COST_REF["banner_std"]
        add(n, c, 1, cit)

    # 4. Generator (outdoor + AV)
    if not venue["indoor"] and ("generator" in req_l or wants_concert or participants >= 200):
        n, c, cit = COST_REF["generator"]
        add(n, c, 1, cit, "Required for outdoor high-power AV")

    # 5. Photography
    wants_pro_photo = any(k in req_l for k in ["professional photo", "videography", "agency", "hd shoot", "reel"])
    if wants_pro_photo and not low_cost_mode:
        n, c, cit = COST_REF["photo_pro"]
        add(n, c, 1, cit)
    elif any(k in req_l for k in ["photo", "video", "media", "record"]) or not low_cost_mode:
        n, c, cit = COST_REF["photo_student"]
        add(n, c, 1, cit)

    # 6. Catering
    if "no food" in req_l or "water only" in req_l:
        n, c, cit = COST_REF["food_none"]
        add(n, c, participants, cit)
    elif "lunch" in req_l or "meal" in req_l:
        if low_cost_mode:
            n, c, cit = COST_REF["food_snack"]
            add(n, c, participants, cit, "Downgraded from Full Lunch to fit budget")
        else:
            n, c, cit = COST_REF["food_lunch"]
            add(n, c, participants, cit)
    elif "high-tea" in req_l or "high tea" in req_l or "buffet" in req_l:
        if low_cost_mode:
            n, c, cit = COST_REF["food_snack"]
            add(n, c, participants, cit, "Downgraded from High-Tea to fit budget")
        else:
            n, c, cit = COST_REF["food_hightea"]
            add(n, c, participants, cit)
    elif any(k in req_l for k in ["refreshment", "snack", "food", "tea", "catering"]):
        n, c, cit = COST_REF["food_snack"]
        add(n, c, participants, cit)
    else:
        n, c, cit = COST_REF["food_snack"]
        add(n, c, participants, cit, "Standard refreshments assumed")

    # 7. Mandatory Safety & Security
    if participants > 50:
        guards = math.ceil(participants / 75)
        n, c, cit = COST_REF["guard"]
        add(n, c, guards, cit, "Mandatory: 1 guard per 75 participants")

    if participants > 100:
        n, c, cit = COST_REF["first_aid"]
        add(n, c, 1, cit, "Mandatory for >100 participants")

    # 8. Certificates & Trophies
    if "printed certificate" in req_l and not low_cost_mode:
        n, c, cit = COST_REF["cert_print"]
        add(n, c, participants, cit)
    else:
        n, c, cit = COST_REF["cert_digital"]
        add(n, c, 1, cit, "Eco-friendly digital option")

    if any(k in req_l for k in ["trophy", "trophies", "prize", "award", "competition", "hackathon", "quiz"]):
        n, c, cit = COST_REF["trophies"]
        add(n, c, 1, cit)

    subtotal = sum(i["total"] for i in items)
    contingency = round(subtotal * 0.10, 2)
    grand_total = round(subtotal + contingency, 2)
    return {
        "items": items,
        "subtotal": subtotal,
        "contingency": contingency,
        "grand_total": grand_total,
        "refundable_deposit": venue["deposit"],
        "within_budget": grand_total <= float(event["budget"]),
        "low_cost_mode": low_cost_mode,
    }


def evaluate_policy_rules(
    event: dict[str, Any],
    venue: dict[str, Any] | None,
    missing_evidence: list[str] | None = None,
) -> dict[str, Any]:
    """Deterministic policy & compliance check grounded in Guidelines & Venue Rules."""
    violations: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []
    permissions: list[str] = [
        "Venue Booking Permission — Estate Office (Guidelines, Page 2, Section 2.3)",
        "Faculty Coordinator Approval Form — Mandatory before booking/email (Guidelines, Page 1, Section 1.1)",
    ]

    participants = int(event["participants"])
    budget = float(event["budget"])
    req_l = f"{event.get('event_name', '')} {event.get('requirements', '')}".lower()

    # Approval tier
    if participants > 300 or budget > 50000 or "sponsor" in req_l or "overnight" in req_l:
        tier = "Tier 3 (Faculty Coordinator + HoD + Dean of Student Affairs)"
        permissions.append("HoD & Dean of Student Affairs Sign-off — Tier 3 (Guidelines, Page 1, Section 1.2)")
    elif participants > 100 or budget > 25000:
        tier = "Tier 2 (Faculty Coordinator + Head of Department)"
        permissions.append("Head of Department (HoD) Sign-off — Tier 2 (Guidelines, Page 1, Section 1.2)")
    else:
        tier = "Tier 1 (Faculty Coordinator)"

    # Budget cap rule
    if budget > 120000:
        violations.append(
            {
                "type": "BUDGET_CAP_EXCEEDED",
                "severity": "HIGH",
                "issue": f"Budget ₹{budget:,.0f} exceeds maximum standard student club ceiling of ₹1,20,000.",
                "suggestion": "Reduce scope below ₹1,20,000 or escalate for special Principal/Dean approval.",
                "citation": "College Event Guidelines [SAMPLE], Page 3, Section 3.1",
            }
        )
    elif budget > 50000:
        warnings.append(
            {
                "type": "DEAN_APPROVAL_BUDGET",
                "issue": f"Budget ₹{budget:,.0f} exceeds standard ₹50,000 club cap; documented Dean approval required.",
                "citation": "College Event Guidelines [SAMPLE], Page 3, Section 3.1",
            }
        )

    # Venue capacity check
    if venue is None:
        violations.append(
            {
                "type": "NO_SUITABLE_VENUE",
                "severity": "CRITICAL",
                "issue": f"No campus venue can host {participants} participants (max is Central Quadrangle Lawn: 800).",
                "suggestion": "Split into multiple sessions or escalate to faculty for off-campus venue approval.",
                "citation": "Venue Rules & Capacity [SAMPLE], Page 3, Section 3.3",
            }
        )
    else:
        if participants > venue["capacity"]:
            violations.append(
                {
                    "type": "CAPACITY_EXCEEDED",
                    "severity": "HIGH",
                    "issue": f"{venue['name']} max capacity is {venue['capacity']}, but {participants} participants requested.",
                    "suggestion": "Move to a venue with rated capacity ≥ participant count.",
                    "citation": "Venue Rules & Capacity [SAMPLE], Page 1, Section 1.1 & Page 3, Section 3.3",
                }
            )
        if not venue["allows_loud_music"] and any(k in req_l for k in ["dj", "band", "concert", "loud music"]):
            violations.append(
                {
                    "type": "VENUE_NOISE_RESTRICTION",
                    "severity": "MEDIUM",
                    "issue": f"Loud music/DJ is prohibited inside {venue['name']}.",
                    "suggestion": "Relocate to Basketball Court Arena, Central Quadrangle Lawn, or Main Auditorium with acoustic clearance.",
                    "citation": "Venue Rules & Capacity [SAMPLE], Page 2, Section 2.2",
                }
            )
        if not venue["indoor"]:
            permissions.append("Weather / Rain-Backup Indoor Venue Allocation (Venue Rules, Page 2, Section 2.2)")
            permissions.append("Noise & Sound Clearance — Outdoor PA (Guidelines, Page 2, Section 2.3)")
            if "generator" in req_l or participants >= 200:
                permissions.append("Estate Officer Electrical Permit — Generator (Venue Rules, Page 3, Section 3.1)")

    # Fire safety, medical, security, IT, guests
    if (venue and venue["indoor"] and participants > 150) or "stage light" in req_l or "lighting rig" in req_l:
        permissions.append("Fire Safety Clearance — Estate & Safety Office, 48h prior (Guidelines, Page 2, Section 2.1)")
    if participants > 100:
        permissions.append("Medical Readiness: First-Aid Kit + Trained Volunteer (Guidelines, Page 2, Section 2.1)")
        permissions.append("Wheelchair Accessibility Lane & 4 Reserved Seats (Venue Rules, Page 3, Section 3.1)")
    if participants > 50:
        guards = math.ceil(participants / 75)
        permissions.append(f"Campus Security Deployment: {guards} guard(s) minimum (Guidelines, Page 2, Section 2.1)")
    if any(k in req_l for k in ["hackathon", "coding", "wifi", "wi-fi", "lan", "network", "live demo"]):
        permissions.append("IT & Network Access Request (Guidelines, Page 2, Section 2.3)")
    if any(k in req_l for k in ["external", "guest", "visitor", "inter-college"]):
        permissions.append("External Guest Gate Pass (Guidelines, Page 2, Section 2.3)")
    if any(k in req_l for k in ["record", "livestream", "photo", "video"]):
        permissions.append("Media & Photography Consent Notice (Guidelines, Page 2, Section 2.3)")

    # Advance notice & weekday/weekend curfew check
    try:
        ev_date = datetime.strptime(str(event["event_date"]), "%Y-%m-%d").date()
        days_ahead = (ev_date - date.today()).days
        min_days = 21 if participants > 300 else 7
        if days_ahead < min_days:
            warnings.append(
                {
                    "type": "SHORT_NOTICE",
                    "issue": f"Event is {days_ahead} day(s) away; standard notice is {min_days} days.",
                    "citation": "College Event Guidelines [SAMPLE], Page 1, Section 1.3",
                }
            )
        is_weekend = ev_date.weekday() >= 5
        curfew_hour = 22 if is_weekend else 21
        end_t = str(event.get("event_end_time", "17:00"))
        end_h = int(end_t.split(":")[0])
        end_m = int(end_t.split(":")[1]) if ":" in end_t else 0
        if end_h > curfew_hour or (end_h == curfew_hour and end_m > 0):
            violations.append(
                {
                    "type": "CURFEW_VIOLATION",
                    "severity": "HIGH",
                    "issue": f"End time {end_t} exceeds the {'10:00 PM weekend' if is_weekend else '09:00 PM weekday'} campus curfew.",
                    "suggestion": f"Adjust event end time to {curfew_hour:02d}:00 or obtain special Dean & Chief Proctor permission.",
                    "citation": "College Event Guidelines [SAMPLE], Page 1, Section 1.3",
                }
            )
    except Exception:
        pass

    # Overnight check
    if "overnight" in req_l or "24-hr" in req_l or "24 hour" in req_l:
        warnings.append(
            {
                "type": "OVERNIGHT_PERMIT",
                "issue": "Overnight event requires special Dean of Student Affairs + Chief Proctor written approval.",
                "citation": "College Event Guidelines [SAMPLE], Page 1, Section 1.3",
            }
        )

    # Prohibited items check
    for term, explanation in PROHIBITED_TERMS.items():
        if term in req_l:
            violations.append(
                {
                    "type": "PROHIBITED_ITEM",
                    "severity": "CRITICAL",
                    "issue": explanation,
                    "suggestion": f"Remove '{term}' from the event plan or seek explicit written Principal exemption.",
                    "citation": "College Event Guidelines [SAMPLE], Page 2, Section 2.2",
                }
            )

    # Undocumented / missing RAG evidence check
    for msg in (missing_evidence or []):
        violations.append(
            {
                "type": "INSUFFICIENT_EVIDENCE",
                "severity": "CRITICAL",
                "issue": msg,
                "suggestion": "Do not assume rules or prices. Escalate to Faculty Coordinator / Dean for manual decision.",
                "citation": "College Event Guidelines [SAMPLE], Page 3, Section 3.2",
            }
        )

    has_critical = any(v["severity"] == "CRITICAL" for v in violations)
    status = (
        "ESCALATE"
        if has_critical
        else ("VIOLATIONS_FOUND" if violations else ("COMPLIANT_WITH_NOTES" if warnings else "COMPLIANT"))
    )

    return {
        "status": status,
        "approval_tier": tier,
        "violations": violations,
        "warnings": warnings,
        "permissions": permissions,
        "needs_escalation": has_critical,
    }


def build_event_schedule(event: dict[str, Any]) -> list[dict[str, str]]:
    """Build a simple, clean time-slot schedule within event hours."""
    start_str = str(event.get("event_start_time", "10:00"))
    end_str = str(event.get("event_end_time", "17:00"))
    try:
        sh = int(start_str.split(":")[0])
        eh = int(end_str.split(":")[0])
    except Exception:
        sh, eh = 10, 17
    if eh <= sh:
        eh = min(21, sh + 4)

    dur = eh - sh
    e_type = event.get("event_type", "Event")
    return [
        {"time": f"{max(6, sh-2):02d}:00 – {sh:02d}:00", "activity": "Setup, AV check, safety exit check & signage (2-hr buffer per Venue Rules)"},
        {"time": f"{sh:02d}:00 – {sh+1:02d}:00", "activity": f"Registration, welcome address & opening briefing for {e_type}"},
        {"time": f"{sh+1:02d}:00 – {sh + max(2, dur//2):02d}:00", "activity": f"Main session / core {e_type} activities"},
        {"time": f"{sh + max(2, dur//2):02d}:00 – {sh + max(2, dur//2)+1:02d}:00", "activity": "Refreshment break & eco-friendly catering service"},
        {"time": f"{sh + max(2, dur//2)+1:02d}:00 – {eh:02d}:00", "activity": "Closing session, digital certificates, awards & vote of thanks"},
        {"time": f"{eh:02d}:00 – {min(23, eh+1):02d}:00", "activity": "Cleanup, waste segregation & venue handover (1-hr buffer per Venue Rules)"},
    ]
