"""Seed 100 realistic Tamil Nadu customers (Hindu, Christian, Muslim names) across English & Tamil groups.

Idempotent: skips any customer whose (name, section) already exists in the organization.
Run:
    python scripts/seed_100_customers.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select

from app.database import SessionLocal, engine
from app.db_models import (
    Organization,
    Store,
    StoreAlias,
    StoreAssignment,
    User,
)
from app.routers.stores import _auto_generate_aliases, _generate_store_code, _validate_and_dedupe_aliases

# 100 authentic Tamil Nadu customer names: mix of Hindu, Christian & Muslim names
# Format: (customer_name, owner_name, group/section, mobile_number)
SAMPLE_CUSTOMERS: list[tuple[str, str, str, str]] = [
    # --- Group A (13) ---
    ("Murugan Silks", "Murugesan", "A", "9842100001"),
    ("Joseph Bakery", "Joseph Raj", "A", "9842100002"),
    ("Imran Mobiles", "Mohamed Imran", "A", "9842100003"),
    ("Karthik Medicals", "Karthikeyan", "A", "9842100004"),
    ("Mary Fancy", "Mary Stella", "A", "9842100005"),
    ("Rahim Hardwares", "Abdul Rahim", "A", "9842100006"),
    ("Senthil Traders", "Senthilkumar", "A", "9842100007"),
    ("Antony Auto Parts", "Antony Xavier", "A", "9842100008"),
    ("Fathima Textiles", "Fathima Beevi", "A", "9842100009"),
    ("Velu Tea Stall", "Velmurugan", "A", "9842100010"),
    ("Peter Electricals", "Peter Selvam", "A", "9842100011"),
    ("Salman Fruit Mart", "Salman Khan", "A", "9842100012"),
    ("Meenakshi Jewellers", "Sundar", "A", "9842100013"),

    # --- Group B (13) ---
    ("Raja Stores", "Rajendran", "B", "9842100014"),  # intentional duplicate across groups A/B
    ("David Opticals", "Davidraj", "B", "9842100015"),
    ("Ismail Mutton Stall", "Mohamed Ismail", "B", "9842100016"),
    ("Lakshmi Provision", "Lakshmanan", "B", "9842100017"),
    ("Theresa Medicals", "Theresa Mary", "B", "9842100018"),
    ("Hussain Plywood", "Syed Hussain", "B", "9842100019"),
    ("Saravanan Timber", "Saravanan", "B", "9842100020"),
    ("Michael Mobiles", "Michael Raj", "B", "9842100021"),
    ("Ameer Chicken Centre", "Ameer Basha", "B", "9842100022"),
    ("Anitha Tailors", "Anitha Devi", "B", "9842100023"),
    ("John Hardware", "John Bosco", "B", "9842100024"),
    ("Noor Footwear", "Noorul Ameen", "B", "9842100025"),
    ("Ganesh Rice Mandy", "Ganesan", "B", "9842100026"),

    # --- Group C (13) ---
    ("Balaji Paints", "Balasubramanian", "C", "9842100027"),
    ("Joseph Bakery", "Joseph Amalraj", "C", "9842100028"),  # intentional duplicate across A/C
    ("Kareem Electronics", "Abdul Kareem", "C", "9842100029"),
    ("Selvam Batteries", "Selvakumar", "C", "9842100030"),
    ("Grace Beauty Parlour", "Grace Sophia", "C", "9842100031"),
    ("Jaffer Provision", "Jaffer Sadiq", "C", "9842100032"),
    ("Prabhu Agencies", "Prabhakaran", "C", "9842100033"),
    ("Thomas Cycles", "Thomas Edison", "C", "9842100034"),
    ("Shabnam Bangles", "Shabnam Begum", "C", "9842100035"),
    ("Dinesh Plastics", "Dineshkumar", "C", "9842100036"),
    ("Stephen Traders", "Stephen Raj", "C", "9842100037"),
    ("Yusuf Dates Mart", "Mohamed Yusuf", "C", "9842100038"),
    ("Kaveri Supermarket", "Ramesh", "C", "9842100039"),

    # --- Group D (13) ---
    ("Vignesh Stationery", "Vigneshwaran", "D", "9842100040"),
    ("Francis Tyres", "Francis Xavier", "D", "9842100041"),
    ("Farooq Watch House", "Umar Farooq", "D", "9842100042"),
    ("Natarajan Vessels", "Natarajan", "D", "9842100043"),
    ("Angel Florist", "Angelina", "D", "9842100044"),
    ("Riyaz Cool Drinks", "Mohamed Riyaz", "D", "9842100045"),
    ("Suresh Cement", "Sureshbabu", "D", "9842100046"),
    ("Daniel Sports", "Daniel Raj", "D", "9842100047"),
    ("Ayesha Tailoring", "Ayesha Siddika", "D", "9842100048"),
    ("Pandian Oil Mill", "Pandiyarajan", "D", "9842100049"),
    ("Victor Computers", "Victor Paul", "D", "9842100050"),
    ("Mustafa Glass Works", "Mustafa Kamal", "D", "9842100051"),
    ("Manikandan Sweets", "Manikandan", "D", "9842100052"),

    # --- Tamil Group அ (12) ---
    ("அமுதா ஸ்டோர்ஸ்", "அமுதா", "அ", "9842100053"),
    ("Imran Mobiles", "Imran Ali", "அ", "9842100054"),  # intentional duplicate across A/அ
    ("Selvi Vegetables", "Selvi", "அ", "9842100055"),
    ("Xavier Xerox", "Xavier Prabhu", "அ", "9842100056"),
    ("Rasheed Garments", "Abdul Rasheed", "அ", "9842100057"),
    ("Perumal Flowers", "Perumal", "அ", "9842100058"),
    ("Lourdes Medicals", "Lourdes Mary", "அ", "9842100059"),
    ("Aslam Stationery", "Aslam Basha", "அ", "9842100060"),
    ("Kavitha Fancy", "Kavitha", "அ", "9842100061"),
    ("Paulraj Agencies", "Paulraj", "அ", "9842100062"),
    ("Naseer Spices", "Naseer Ahmed", "அ", "9842100063"),
    ("Madurai Mess", "Chellappa", "அ", "9842100064"),

    # --- Tamil Group ஆ (12) ---
    ("கண்ணன் பேக்கரி", "கண்ணன்", "ஆ", "9842100065"),
    ("Samuel Electricals", "Samuel Jebaraj", "ஆ", "9842100066"),
    ("Babu Biryani", "Haji Babu", "ஆ", "9842100067"),
    ("Devi Silks", "Devi Priya", "ஆ", "9842100068"),
    ("Arockiam Stores", "Arockiasamy", "ஆ", "9842100069"),
    ("Sadiq Mobiles", "Mohamed Sadiq", "ஆ", "9842100070"),
    ("Gopal Dairy", "Gopalakrishnan", "ஆ", "9842100071"),
    ("Philomena Books", "Philomena", "ஆ", "9842100072"),
    ("Nawaz Perfumes", "Nawaz Sharif", "ஆ", "9842100073"),
    ("Thangam Jewels", "Thangavel", "ஆ", "9842100074"),
    ("Lawrence Paints", "Lawrence", "ஆ", "9842100075"),
    ("Bilal Dry Fruits", "Bilal Ahmed", "ஆ", "9842100076"),

    # --- Tamil Group இ (12) ---
    ("முருகன் டிரேடர்ஸ்", "முருகன்", "இ", "9842100077"),
    ("Simon Furniture", "Simon Peter", "இ", "9842100078"),
    ("Habib Provision", "Habib Rahman", "இ", "9842100079"),
    ("Vijay Mobiles", "Vijayakumar", "இ", "9842100080"),
    ("Rosy Bakery", "Rosy Rani", "இ", "9842100081"),
    ("Zahir Hardware", "Zahir Hussain", "இ", "9842100082"),
    ("Palani Rice Store", "Palanisamy", "இ", "9842100083"),
    ("Martin Motors", "Martin Selvam", "இ", "9842100084"),
    ("Yasmin Boutique", "Yasmin Banu", "இ", "9842100085"),
    ("Nagaraj Welding", "Nagarajan", "இ", "9842100086"),
    ("James Studio", "James Amal", "இ", "9842100087"),
    ("Shakeel Tea Shop", "Shakeel Ahmed", "இ", "9842100088"),

    # --- Tamil Group க (12) ---
    ("சிவா மெடிக்கல்ஸ்", "சிவக்குமார்", "க", "9842100089"),
    ("George Tyres", "George Fernandez", "க", "9842100090"),
    ("Firoz Electronics", "Firoz Khan", "க", "9842100091"),
    ("Kamala Textiles", "Kamalanathan", "க", "9842100092"),
    ("Clara Nursery", "Clara Josephine", "க", "9842100093"),
    ("Ibrahim Travels", "Ibrahim Sha", "க", "9842100094"),
    ("Malar Garments", "Malarvizhi", "க", "9842100095"),
    ("Benjamin Optics", "Benjamin", "க", "9842100096"),
    ("Jameel Fruits", "Jameel Ahmed", "க", "9842100097"),
    ("Sankar Iron Works", "Sankaran", "க", "9842100098"),
    ("Agnes Tailors", "Agnes Mary", "க", "9842100099"),
    ("Azeez Hardware", "Abdul Azeez", "க", "9842100100"),
]


def main() -> None:
    if engine is None or SessionLocal is None:
        raise SystemExit("DATABASE_URL is not configured.")

    db = SessionLocal()
    try:
        org = db.scalar(select(Organization).where(Organization.code == "SIVALINGAM"))
        if org is None:
            raise SystemExit("Organization 'SIVALINGAM' not found. Run scripts/seed_dev.py first.")

        agent = db.scalar(
            select(User).where(User.organization_id == org.id, User.email == "agent@sivalingam.local")
        )

        # Load existing (name, section) and existing codes once for fast in-memory generation
        existing_pairs = set(
            db.execute(
                select(Store.name, Store.section).where(Store.organization_id == org.id)
            ).all()
        )
        existing_codes = list(
            db.scalars(select(Store.store_code).where(Store.organization_id == org.id)).all()
        )
        max_by_prefix: dict[str, int] = {}
        for c in existing_codes:
            if "-" in c:
                prefix, suf = c.rsplit("-", 1)
                if suf.isdigit():
                    max_by_prefix[prefix] = max(max_by_prefix.get(prefix, 0), int(suf))

        def next_code(sec: str) -> str:
            prefix = sec.upper() if sec.isascii() else sec
            nxt = max_by_prefix.get(prefix, 0) + 1
            max_by_prefix[prefix] = nxt
            return f"{prefix}-{nxt:03d}"

        new_stores: list[Store] = []
        new_aliases: list[StoreAlias] = []
        new_assignments: list[StoreAssignment] = []

        for name, owner, section, mobile in SAMPLE_CUSTOMERS:
            if (name, section) in existing_pairs:
                continue

            store = Store(
                organization_id=org.id,
                store_code=next_code(section),
                name=name,
                section=section,
                owner_name=owner,
                mobile_number=mobile,
                address="Tamil Nadu",
                collection_frequency="daily",
            )
            db.add(store)
            new_stores.append(store)
            existing_pairs.add((name, section))

        db.flush()  # Assign UUIDs to all newly inserted stores in one batch

        for store in new_stores:
            # Generate aliases strictly from customer name (NOT owner name)
            generated = _validate_and_dedupe_aliases(_auto_generate_aliases(store.name))
            for raw_alias, norm in generated:
                new_aliases.append(
                    StoreAlias(
                        organization_id=org.id,
                        store_id=store.id,
                        alias=raw_alias,
                        normalized_alias=norm,
                    )
                )
            if agent is not None:
                new_assignments.append(
                    StoreAssignment(
                        organization_id=org.id,
                        store_id=store.id,
                        agent_id=agent.id,
                    )
                )

        if new_aliases:
            db.add_all(new_aliases)
        if new_assignments:
            db.add_all(new_assignments)

        db.commit()
        print(
            f"Seeded {len(new_stores)} new Tamil Nadu customers "
            f"({len(new_aliases)} auto-generated aliases) across groups A, B, C, D, அ, ஆ, இ, க."
        )
    finally:
        db.close()


if __name__ == "__main__":
    main()
