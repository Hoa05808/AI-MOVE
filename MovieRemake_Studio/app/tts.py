"""Vietnamese voices via Microsoft Edge TTS (free, online)."""
import asyncio
import time
from pathlib import Path

import edge_tts

VOICES = {
    "vi-VN-HoaiMyNeural": "Hoài My (nữ)",
    "vi-VN-NamMinhNeural": "Nam Minh (nam)",
}
FEMALE, MALE = "vi-VN-HoaiMyNeural", "vi-VN-NamMinhNeural"

# Distinct timbres when several characters share one base voice.
VARIANTS = [(0, 0), (-6, -8), (6, 10), (-3, 5), (4, -5), (-8, 14)]


def _fmt_rate(v: int) -> str:
    return f"{int(v):+d}%"


def _fmt_pitch(v: int) -> str:
    return f"{int(v):+d}Hz"


def assign_voices(characters: list[dict]):
    """Fill character['voice'] = {voice, rate, pitch} based on gender/age, spreading variants."""
    used = {FEMALE: 0, MALE: 0}
    for c in characters:
        if isinstance(c.get("voice"), dict) and c["voice"].get("voice") in VOICES:
            continue
        g = str(c.get("gender", "")).lower()
        base = FEMALE if g.startswith(("f", "nữ", "nu", "female", "woman", "girl")) else MALE
        rate, pitch = VARIANTS[used[base] % len(VARIANTS)]
        used[base] += 1
        try:
            age = int(str(c.get("age", "")).split()[0])
        except (ValueError, IndexError):
            age = 30
        if age < 15:
            pitch += 18; rate += 5
        elif age > 55:
            pitch -= 10; rate -= 8
        c["voice"] = {"voice": base, "rate": max(-30, min(30, rate)), "pitch": max(-30, min(30, pitch))}


def synthesize(text: str, voice: str, rate: int, pitch: int, out: Path):
    """The Edge service intermittently answers 'No audio was received'; a later retry almost always succeeds."""
    last = None
    for attempt in range(7):
        out.unlink(missing_ok=True)
        try:
            asyncio.run(edge_tts.Communicate(text, voice, rate=_fmt_rate(rate), pitch=_fmt_pitch(pitch)).save(str(out)))
            if out.exists() and out.stat().st_size > 500:
                return
            last = RuntimeError("file rỗng")
        except Exception as exc:
            last = exc
        time.sleep(min(20, 2 + attempt * 3))
    out.unlink(missing_ok=True)
    raise RuntimeError(f"Edge TTS lỗi sau nhiều lần thử (cần Internet): {last}")
