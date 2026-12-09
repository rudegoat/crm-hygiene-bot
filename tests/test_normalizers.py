from app.normalizers import normalize_country, normalize_phone, normalize_title


def test_title_expands_abbreviations():
    assert normalize_title("vp, sales") == ("VP Sales", "title_format")
    assert normalize_title("Sr. mktg mgr") == ("Senior Marketing Manager", "title_format")
    assert normalize_title("DIR of ops") == ("Director of Operations", "title_format")
    # "biz dev" is business development, not a developer.
    assert normalize_title("head of biz dev") == ("Head of Business Development", "title_format")


def test_title_keeps_clean_values_and_acronyms():
    assert normalize_title("VP Sales") == ("VP Sales", "")
    value, _ = normalize_title("SDR team lead")
    assert value.startswith("SDR")


def test_phone_formats():
    assert normalize_phone("(555) 123-4567") == ("+15551234567", "phone_format")
    assert normalize_phone("555.987.6543") == ("+15559876543", "phone_format")
    assert normalize_phone("+15552223333") == ("+15552223333", "")
    assert normalize_phone("") == ("", "")


def test_country_mapping():
    assert normalize_country("usa") == ("United States", "country_value")
    assert normalize_country("u.k.") == ("United Kingdom", "country_value")
    assert normalize_country("United States") == ("United States", "")
    assert normalize_country("") == ("", "")
