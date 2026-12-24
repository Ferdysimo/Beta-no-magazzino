import pytest

from app.services.vers_html import black_vers_numbers


RED = '<span style="color: #dc2626">'
BLACK = '<span style="color: #111827">'


@pytest.mark.parametrize(("value", "legacy", "expected"), [
    ("350", "", [350.0]),
    (f"3280+{RED}1000</span>", "", [3280.0]),
    (f"{RED}800+</span>3000", "", [3000.0]),
    (f"{RED}900</span>", "", []),
    (f"{RED}700+{BLACK}300</span></span>", "", [300.0]),
    ("300+200", "", [300.0, 200.0]),
    ("150,50", "", [150.5]),
    ("900", "red", []),
    (f"900+{BLACK}100</span>", "red", [100.0]),
    ("900", "black", [900.0]),
    ("0", "", []),
    ("", "", []),
    (None, "", []),
])
def test_only_black_numbers_count(value, legacy, expected):
    assert black_vers_numbers(value, legacy) == expected
