import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.pipeline import fix_timestamps  # noqa: E402


def seg(a, b):
    return {"start": a, "end": b, "text": "x"}


def test_correct_seconds_untouched():
    out, note = fix_timestamps([seg(0, 2), seg(85.5, 88)], 120)
    assert note == "" and out[1]["start"] == 85.5


def test_minute_second_glued_numbers_repaired():
    # 1:25.5 written as 125.5, 6:38.5 as 638.5, and the odd 360.5 (= 3:60.5 = 4:00.5) / 60.0 (= 1:00)
    out, note = fix_timestamps([seg(0, 2.9), seg(60.0, 101.8), seg(125.5, 127.2), seg(355.5, 360.5), seg(627, 638.5)], 399)
    assert "phút-giây" in note
    assert [(s["start"], s["end"]) for s in out] == [(0, 2.9), (60, 61.8), (85.5, 87.2), (235.5, 240.5), (387, 398.5)]


def test_unknown_scale_is_rescaled_and_clamped():
    out, note = fix_timestamps([seg(0, 10), seg(150, 199), seg(190, 260)], 100)
    assert note and max(s["end"] for s in out) <= 100
