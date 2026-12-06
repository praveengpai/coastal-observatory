from app import ids


def test_household_roundtrip_and_typo():
    c = ids.make_household(7, 45, 12, 234)
    assert len(c) == 15 and c.startswith("KL07045012")
    assert ids.parse_household(ids.display_household(c))["house"] == "0234"
    bad = c[:-3] + c[-2] + c[-3] + c[-1]          # swap two adjacent digits
    assert bad == c or ids.parse_household(bad) is None
    assert ids.parse_household("https://x.org/h/" + c)["code"] == c
    assert ids.household_kind("CVB-014") == "legacy"


def test_bottle_roundtrip():
    b = ids.make_bottle(26, 123)
    assert ids.display_bottle(b).startswith("W26-000123-")
    assert ids.parse_bottle(b) and ids.bottle_kind("WS-000123") == "legacy"
    assert ids.parse_bottle(b[:-1] + str((int(b[-1]) + 1) % 10)) is None
