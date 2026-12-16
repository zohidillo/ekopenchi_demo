"""Default calculator models (CalcTemplate) and material lines (CalcComponent).

Each table is filled only while it is empty, so running this again (or after the admin changed the rows) adds
nothing. The materials are created inactive and without a price: the admin sets each price on
"Sayt -> Kalkulyator -> Materiallar" and turns the line on. Sizes are in millimetres."""
from django.db import migrations

ALL = ["window", "door", "balcony"]
DOOR_KINDS = ["door", "balcony"]


def leaf(open_, fill="glass"):
    return {"t": "leaf", "open": open_, "fill": fill}


def split(direction, sizes, items):
    return {"t": "split", "dir": direction, "sizes": sizes, "items": items}


def construction(kind, width, height, root):
    return {"v": 1, "kind": kind, "width": width, "height": height, "qty": 1, "root": root}


TEMPLATES = [
    ("window", "Deraza 1 tabaqali", construction("window", 700, 1200, leaf("tilt_turn_right"))),
    ("window", "Deraza 2 tabaqali", construction(
        "window", 1300, 1400, split("v", [650, 650], [leaf("fixed"), leaf("tilt_turn_right")]))),
    ("window", "Deraza 3 tabaqali", construction(
        "window", 2000, 1400,
        split("v", [650, 700, 650], [leaf("tilt_turn_left"), leaf("fixed"), leaf("tilt_turn_right")]))),
    ("window", "Fortochkali deraza", construction(
        "window", 1300, 1400,
        split("v", [650, 650], [leaf("fixed"), split("h", [450, 950], [leaf("tilt"), leaf("fixed")])]))),
    ("door", "Eshik 1 tabaqali", construction("door", 900, 2000, leaf("door_left"))),
    ("door", "Eshik pastki qismi panelli", construction("door", 900, 2000, leaf("door_left", "half_panel"))),
    ("door", "Eshik 2 tabaqali", construction(
        "door", 1400, 2000, split("v", [700, 700], [leaf("door_left"), leaf("door_right")]))),
    ("balcony", "Balkon bloki", construction(
        "balcony", 1600, 2100,
        split("v", [700, 900], [leaf("door_left", "half_panel"),
                                split("h", [1400, 700], [leaf("tilt_turn_right"), leaf("fixed", "panel")])]))),
]

# (name, group, quantity_key, factor, kinds, unit_length_m)
COMPONENTS = [
    ("Rom profili", "profile", "frame_length_m", "1", ALL, "6"),
    ("Impost", "profile", "impost_length_m", "1", ALL, "6"),
    ("Deraza tabaqasi profili", "profile", "window_sash_length_m", "1", ["window", "balcony"], "6"),
    ("Eshik profili", "profile", "door_sash_length_m", "1", DOOR_KINDS, "6"),
    ("Armatura", "profile", "profile_total_length_m", "1", ALL, None),
    ("Oyna (steklopaket)", "glass", "glass_area_m2", "1", ALL, None),
    ("Sendvich panel", "glass", "panel_area_m2", "1", DOOR_KINDS, None),
    ("Rezina", "other", "seal_length_m", "1", ALL, None),
    ("Shtapik", "other", "bead_length_m", "1", ALL, None),
    ("Deraza furniturasi", "fittings", "turn_sash_count", "1", ALL, None),
    ("Fortochka furniturasi", "fittings", "tilt_sash_count", "1", ALL, None),
    ("Eshik furniturasi (tutqich, qulf, oshiq-moshiq)", "fittings", "door_leaf_count", "1", DOOR_KINDS, None),
    ("Porog", "fittings", "door_leaf_count", "1", DOOR_KINDS, None),
]


def create_defaults(apps, schema_editor):
    CalcTemplate = apps.get_model("core", "CalcTemplate")
    CalcComponent = apps.get_model("core", "CalcComponent")
    if not CalcTemplate.objects.exists():
        positions = {}
        for kind, name, structure in TEMPLATES:
            positions[kind] = positions.get(kind, 0) + 1
            CalcTemplate.objects.create(kind=kind, name=name, structure=structure, is_active=True,
                                        position=positions[kind])
    if not CalcComponent.objects.exists():
        for position, (name, group, key, factor, kinds, unit_length) in enumerate(COMPONENTS, start=1):
            CalcComponent.objects.create(
                name=name, group=group, quantity_key=key, factor=factor, kinds=kinds, unit_length_m=unit_length,
                price_source="manual", manual_price=None, waste_percent=0, is_active=False, position=position)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0021_calculator"),
    ]

    operations = [
        migrations.RunPython(create_defaults, migrations.RunPython.noop),
    ]
