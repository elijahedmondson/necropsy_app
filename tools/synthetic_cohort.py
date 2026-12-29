"""Generate a synthetic cohort for the public demonstration site.

The group structure and sample sizes come from the study design, which is
public. Every animal is invented: no real date of birth, cage card, family or
litter identifier from the live study appears here.

Seeded, so the same cohort is produced every time and the demo site does not
churn in version control.
"""
from __future__ import annotations

import datetime
import random
from dataclasses import dataclass

SEED = 20260729

# Group code -> (male n, female n). Study design, from the scope of work.
GROUP_SIZES: dict[str, tuple[int, int]] = {
    "\u03b3-75": (110, 110),
    "\u03b3-150": (100, 100),
    "\u03b3-300": (100, 100),
    "GCR-45": (135, 135),
    "GCR-75": (100, 100),
    "GCR-150": (120, 120),
    "Fe-10": (100, 100),
    "Fe-20": (100, 105),
    "Fe-40": (105, 100),
    "CTRL-\u00d8": (100, 110),
}

COATS = ["CB"] * 42 + ["B"] * 40 + ["W"] * 13 + ["G"] * 3 + ["LB"] * 2
EARS = [""] * 55 + ["R"] * 30 + ["L"] * 12 + ["2R"] * 2 + ["2L"]

# A handful of animals off study, so the data quality page has something to
# show. Invented, but of the kinds that really occur.
OFF_STUDY = [
    ("found dead", "FD, no gross lesions noted", True),
    ("found dead", "FD on arrival check", True),
    ("euthanized - other", "euthanized, hydrocephalus", True),
    ("accident", "died, cage flood", True),
    ("found dead", "EXCLUDE FROM STUDY, runt", False),
]


@dataclass
class DemoAnimal:
    mouse_id: int | None
    sex: str
    group: str
    dob: datetime.date
    family: str
    generation: str
    coat: str
    ear: str
    cage_card: str
    crate: str
    compartment: str
    status: str
    death_date: datetime.date | None
    death_type: str
    comments: str
    source_row: str


def build_cohort() -> list[DemoAnimal]:
    rng = random.Random(SEED)
    first_dob = datetime.date(2026, 7, 30)

    # Interleave the groups the way a real shipment does, rather than
    # emitting them in blocks, so the registry looks plausible.
    plan: list[tuple[str, str]] = []
    for code, (males, females) in GROUP_SIZES.items():
        plan += [(code, "Male")] * males
        plan += [(code, "Female")] * females
    rng.shuffle(plan)

    male_ids = iter(range(1, 1071))
    female_ids = iter(range(1101, 2181))
    animals: list[DemoAnimal] = []
    # Deliberately far from the live study's cage card range, so no number here
    # can be mistaken for a real one.
    cage = 90001
    per_cage = 0

    for index, (code, sex) in enumerate(plan):
        mouse_id = next(male_ids) if sex == "Male" else next(female_ids)
        per_cage += 1
        if per_cage > 5:
            cage += 1
            per_cage = 1
        generation = "114" if rng.random() < 0.13 else "115"
        family = (f"F{rng.randint(1, 30)}" if generation == "114"
                  else f"{rng.randint(1, 40)}-{rng.randint(1, 9)}")
        animals.append(DemoAnimal(
            mouse_id=mouse_id,
            sex=sex,
            group=code,
            dob=first_dob + datetime.timedelta(days=rng.randint(0, 32)),
            family=family,
            generation=generation,
            coat=rng.choice(COATS),
            ear=rng.choice(EARS),
            cage_card=str(cage),
            crate=str(1 + index // 110),
            compartment=str(1 + (index // 10) % 11),
            status="alive",
            death_date=None,
            death_type="",
            comments="",
            source_row=f"DEMO!{index + 2}",
        ))

    animals.sort(key=lambda a: (a.sex, a.mouse_id or 0))

    # Take a few off study.
    for offset, (death_type, comment, has_date) in enumerate(OFF_STUDY):
        victim = animals[rng.randrange(len(animals))]
        victim.death_type = death_type
        victim.comments = comment
        victim.status = ("excluded" if "EXCLUDE" in comment
                         else "euthanized" if death_type.startswith("euthanized")
                         else "dead")
        if has_date and "EXCLUDE" not in comment:
            victim.death_date = victim.dob + datetime.timedelta(days=rng.randint(20, 60))

    # One animal whose tattoo was never read, mirroring the real study, so the
    # handling of an unidentified animal is visible in the demo.
    orphan = animals[rng.randrange(len(animals))]
    orphan.mouse_id = None
    orphan.status = "dead"
    orphan.death_type = "found dead"
    orphan.comments = "FD, tattoo unreadable"
    orphan.death_date = orphan.dob + datetime.timedelta(days=31)

    return animals


if __name__ == "__main__":
    herd = build_cohort()
    alive = sum(1 for a in herd if a.status == "alive")
    print(f"{len(herd)} synthetic animals")
    print(f"  {sum(1 for a in herd if a.sex == 'Male')} male, "
          f"{sum(1 for a in herd if a.sex == 'Female')} female")
    print(f"  {alive} alive, {len(herd) - alive} off study")
    print(f"  {sum(1 for a in herd if a.mouse_id is None)} without a mouse ID")
