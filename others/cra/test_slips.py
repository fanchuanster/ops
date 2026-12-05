from slips import MASKED, mask_sin, slip_link


def test_slips_link_is_found_by_its_text():
    links = [("#/ind/overview", "Overview"), ("#/ind/tax-returns/slips", "Tax information slips (T4, T5 and other slips)")]
    assert slip_link(links) == "#/ind/tax-returns/slips"


def test_no_slips_link_gives_none():
    assert slip_link([("#/ind/overview", "Overview")]) is None


def test_full_sin_is_masked_but_reference_numbers_stay():
    assert mask_sin("SIN 123 456 789, box 13 1234567") == f"SIN {MASKED}, box 13 1234567"
