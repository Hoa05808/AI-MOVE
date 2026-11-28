"""Dubbing mode: keep the original picture, replace the original voices with natural Vietnamese ones.

Stage 3 (prepare): polish the translation into speakable Vietnamese that fits each line's timing, give every
speaker a voice, find burned-in original subtitles, and separate the original voices from music/effects.
Stage 4 (render): voice each line at its original time, mix over the music/effects track, cover the original
subtitle band, burn Vietnamese subtitles. Logos/watermarks are deliberately not touched.
"""
import json
import shutil
import sys
import wave
from array import array
from pathlib import Path

from app import gemini, store, tts, video

SR = video.SAMPLE_RATE
WORDS_PER_SEC = 4.6          # comfortable Vietnamese speaking pace for TTS
MAX_RATE_BOOST = 45          # Edge TTS rate % we are willing to add to fit a line
SYSTEM = "Bạn là biên tập viên lồng tiếng phim chuyên nghiệp người Việt. Chỉ trả JSON hợp lệ."


def _dir(pid: str) -> Path:
    return store.project_dir(pid)


# ------------------------------------------------------------------ polish
POLISH_PROMPT = """Đây là bản dịch thô lời thoại phim. Hãy BIÊN TẬP thành lời LỒNG TIẾNG tiếng Việt:
- Tự nhiên như người Việt nói ngoài đời, đúng xưng hô theo quan hệ nhân vật (anh/em, mẹ/con, chị/em...), đúng cảm xúc.
- Sửa câu dịch cứng, tối nghĩa, sai ngữ pháp; được thêm hoặc bớt vài chữ để người xem hiểu nhanh mạch truyện,
  câu thoại có hồn, kịch tính, hấp dẫn hơn — nhưng GIỮ NGUYÊN ý chính và diễn biến của từng câu.
- Câu phải VỪA THỜI LƯỢNG: không vượt quá "max_words" chữ (tiếng Việt, mỗi tiếng là một chữ). Ngắn gọn ưu tiên hơn dài.
- Giữ tên riêng nhất quán (đọc theo âm Hán-Việt nếu là tên Trung Quốc).
- Không thêm chú thích, không thêm tên người nói vào câu.
Bối cảnh phim: {context}
Các câu đã biên tập ngay trước đó (để nối mạch): {previous}
Trả JSON: {{"items": [{{"i": số thứ tự, "dub": "lời lồng tiếng"}}]}}
Cần biên tập: {items}"""


def _polish(p: dict, prog) -> int:
    segs = p["transcript"]
    a = p.get("analysis") or {}
    context = json.dumps({"tóm tắt": a.get("summary"), "nhân vật": a.get("characters")}, ensure_ascii=False)[:3500]
    batch = 40
    missing = [i for i, s in enumerate(segs) if not s.get("dub")]  # lines already polished (or hand-edited) are kept
    for start in range(0, len(segs), batch):
        chunk = [(start + k, s) for k, s in enumerate(segs[start:start + batch]) if not s.get("dub")]
        if not chunk:
            continue
        prog(5 + int(25 * start / len(segs)), f"Đang trau chuốt lời thoại {start + 1}-{min(start + batch, len(segs))}/{len(segs)}...")
        todo = [{"i": i, "speaker": s["speaker"], "translation": s.get("vi") or s["text"],
                 "max_words": max(3, round((s["end"] - s["start"]) * WORDS_PER_SEC) + 2)} for i, s in chunk]
        previous = [segs[i].get("dub", "") for i in range(max(0, start - 4), start)]
        for _attempt in range(2):
            out = gemini.generate_json(POLISH_PROMPT.format(context=context, previous=json.dumps(previous, ensure_ascii=False),
                                                            items=json.dumps(todo, ensure_ascii=False)), SYSTEM, temperature=0.6)
            for it in (out.get("items") if isinstance(out, dict) else out) or []:
                try:
                    i = int(it["i"])
                except (KeyError, TypeError, ValueError):
                    continue
                if 0 <= i < len(segs) and str(it.get("dub", "")).strip():
                    segs[i]["dub"] = " ".join(str(it["dub"]).split())
            todo = [t for t in todo if not segs[t["i"]].get("dub")]
            if not todo:
                break
        for i, s in chunk:  # anything the AI skipped keeps the plain translation
            if not s.get("dub"):
                s["dub"] = s.get("vi") or s["text"]
    return len(missing)


def _speaker_voices(p: dict) -> dict:
    labels = list(dict.fromkeys(s["speaker"] or "?" for s in p["transcript"]))
    chars = (p.get("analysis") or {}).get("characters", [])
    prompt = ("Cho danh sách nhãn người nói trong phim và danh sách nhân vật đã phân tích. Với mỗi nhãn, đoán giới tính và tuổi.\n"
              f"Nhân vật: {json.dumps(chars, ensure_ascii=False)[:3000]}\nNhãn: {json.dumps(labels, ensure_ascii=False)}\n"
              'Trả JSON: {"speakers": [{"label": "nhãn y nguyên", "gender": "nam|nữ", "age": số}]}')
    try:
        out = gemini.generate_json(prompt, SYSTEM, temperature=0.2)
        known = {str(x.get("label")): x for x in out.get("speakers", []) if isinstance(x, dict)}
    except Exception:
        known = {}
    people = [{"label": l, "gender": known.get(l, {}).get("gender", "nam"), "age": known.get(l, {}).get("age", 30)} for l in labels]
    tts.assign_voices(people)
    return {x["label"]: {"gender": x["gender"], "age": x["age"], **x["voice"]} for x in people}


HARDSUB_PROMPT = """Đây là {n} khung hình lấy từ một video, đúng lúc nhân vật đang nói.
Với TỪNG khung hình, cho biết có dòng PHỤ ĐỀ CHỮ (lời thoại, thường ở gần đáy khung hình, chữ Trung/Anh/Việt...) in cứng trên hình không.
Chỉ tính phụ đề lời thoại, KHÔNG tính logo, watermark, tên kênh, chữ trên đồ vật.
Ước lượng dải dọc chứa các dòng phụ đề theo % chiều cao khung hình (0 = mép trên, 100 = mép dưới), lấy rộng thêm một chút cho đủ 2 dòng.
Trả JSON: {{"frames": [true/false, ...], "top_pct": số, "bottom_pct": số}}"""


def _detect_hardsub(p: dict, src: Path, work: Path) -> dict:
    segs = p["transcript"]
    total = video.duration(src)
    picks = [segs[min(len(segs) - 1, int(len(segs) * f))] for f in (0.08, 0.2, 0.32, 0.44, 0.56, 0.68, 0.8, 0.92)] if segs else []
    frames = []
    for k, s in enumerate(picks):
        f = work / f"frame_{k}.jpg"
        at = max(0.0, min((s["start"] + s["end"]) / 2, total - 0.5))
        try:
            video.run(["ffmpeg", "-y", "-ss", f"{at:.2f}", "-i", str(src), "-frames:v", "1", "-update", "1",
                       "-vf", "scale=-2:720,format=yuvj420p", "-q:v", "3", str(f)])
            if f.exists():
                frames.append(f)
        except RuntimeError:
            continue  # one bad frame should not stop the whole stage
    if not frames:
        return {"present": False, "top": 0.80, "bottom": 0.93}
    try:
        out = gemini.generate_json(HARDSUB_PROMPT.format(n=len(frames)), SYSTEM, images=frames, temperature=0.1)
        flags = [bool(x) for x in (out.get("frames") or [])]
        present = sum(flags) >= max(2, len(frames) // 4)  # subtitles on at least a quarter of speaking frames
        top, bottom = float(out.get("top_pct", 82)) / 100, float(out.get("bottom_pct", 95)) / 100
        top, bottom = max(0.0, min(top, 0.97)), max(0.03, min(bottom, 1.0))
        if bottom - top < 0.08:  # make room for two lines
            mid = (top + bottom) / 2
            top, bottom = max(0.0, mid - 0.05), min(1.0, mid + 0.05)
        return {"present": present, "top": round(top, 3), "bottom": round(bottom, 3), "frames_with_subs": f"{sum(flags)}/{len(frames)}"}
    except Exception:
        return {"present": False, "top": 0.80, "bottom": 0.93}
    finally:
        for f in frames:
            f.unlink(missing_ok=True)


def _separate(src: Path, work: Path, prog) -> Path:
    """Demucs two-stem split; the 'no_vocals' stem keeps music and sound effects."""
    out = work / "nen_khong_loi.wav"
    if out.exists() and out.stat().st_mtime > src.stat().st_mtime:
        return out
    audio = work / "audio_goc.wav"
    video.run(["ffmpeg", "-y", "-i", str(src), "-vn", "-ac", "2", "-ar", str(SR), "-c:a", "pcm_s16le", str(audio)])
    mins = video.duration(audio) * 2.2 / 60
    prog(40, f"Đang tách giọng nói gốc khỏi nhạc nền (máy bạn mất khoảng {max(1, round(mins))} phút)...")
    tmp = work / "demucs"
    shutil.rmtree(tmp, ignore_errors=True)
    video.run([sys.executable, "-m", "demucs", "--two-stems=vocals", "-n", "htdemucs", "-o", str(tmp), str(audio)], timeout=6 * 3600)
    stem = tmp / "htdemucs" / audio.stem / "no_vocals.wav"
    if not stem.exists():
        raise RuntimeError("Tách giọng thất bại: không thấy file nhạc nền sau khi tách.")
    stem.replace(out)
    voc = tmp / "htdemucs" / audio.stem / "vocals.wav"
    if voc.exists():
        voc.replace(work / "giong_goc.wav")  # used to find exactly when each line is spoken
    shutil.rmtree(tmp, ignore_errors=True)
    audio.unlink(missing_ok=True)
    return out


VAD_SR = 16000


def _mono16k(src: Path, out: Path) -> "np.ndarray":
    import numpy as np
    video.run(["ffmpeg", "-y", "-i", str(src), "-vn", "-ac", "1", "-ar", str(VAD_SR), "-c:a", "pcm_s16le", str(out)])
    with wave.open(str(out), "rb") as w:
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    out.unlink(missing_ok=True)
    return data


def _vocals(src: Path, work: Path) -> "np.ndarray":
    """Original voices only: demucs' vocal stem, or (for older projects) original mix minus the music stem."""
    import numpy as np
    stem = work / "giong_goc.wav"
    if stem.exists():
        return _mono16k(stem, work / "_v16.wav")
    mix = _mono16k(src, work / "_m16.wav")
    bg = _mono16k(work / "nen_khong_loi.wav", work / "_b16.wav")
    n = min(len(mix), len(bg))
    return np.clip(mix[:n] - bg[:n], -1, 1)


def _speech_intervals(voc) -> list[tuple[float, float]]:
    import numpy as np
    hop = VAD_SR // 100  # 10 ms frames
    n = len(voc) // hop
    if n < 10:
        return []
    e = np.sqrt(np.mean(voc[: n * hop].reshape(n, hop) ** 2, axis=1))
    e = np.convolve(e, np.ones(5) / 5, mode="same")
    # geometric mid-point between the quiet floor and loud speech adapts to clean stems and noisy estimates alike
    thr = max(float(np.sqrt(np.percentile(e, 15) * np.percentile(e, 90))), float(e.max()) * 0.02, 1e-3)
    voiced = e > thr
    out, start, gap = [], None, 0
    for i, v in enumerate(voiced):
        if v:
            if start is None:
                start = i
            gap = 0
        elif start is not None:
            gap += 1
            if gap > 25:  # silence longer than 0.25 s closes the run
                end = i - gap
                if end - start >= 15:
                    out.append((start / 100, end / 100))
                start, gap = None, 0
    if start is not None and n - start >= 15:
        out.append((start / 100, n / 100))
    return out


def _align(segs: list[dict], intervals: list[tuple[float, float]], total: float) -> int:
    """Move each line onto the nearest real speech onset (within 1.6 s), keeping order. Returns lines moved."""
    onsets = [a for a, _ in intervals]
    prev, moved = -1.0, 0
    for s in segs:
        cands = [o for o in onsets if abs(o - s["start"]) <= 1.6 and o >= prev + 0.2]
        if cands:
            new = min(cands, key=lambda o: abs(o - s["start"]))
            delta = new - s["start"]
            if abs(delta) > 0.05:
                moved += 1
            s["start"] = round(new, 2)
            s["end"] = round(min(total, max(s["end"] + delta, new + 0.3)), 2)
        prev = s["start"]
    return moved


def prepare(pid: str, prog, **_):
    p = store.get(pid)
    if not p.get("analysis"):
        raise RuntimeError("Hãy chạy bước 1 trước.")
    if not p["transcript"]:
        raise RuntimeError("Video không có lời thoại để lồng tiếng.")
    if not any(s.get("vi") for s in p["transcript"]):
        raise RuntimeError("Hãy chạy bước 2 (dịch) trước.")
    if not video.available():
        raise RuntimeError("Cần cài FFmpeg (ffmpeg và ffprobe) và thêm vào PATH.")
    folder = _dir(pid)
    src = folder / p["source"]["file"]
    work = folder / "work"; work.mkdir(exist_ok=True)

    from app.pipeline import fix_timestamps
    p["transcript"], ts_note = fix_timestamps(p["transcript"], video.duration(src))  # repairs projects recognized earlier
    n = _polish(p, prog)
    prog(32, "Đang chọn giọng cho từng nhân vật...")
    voices = _speaker_voices(p)
    prog(36, "Đang tìm phụ đề chữ in cứng trên video gốc...")
    band = _detect_hardsub(p, src, work)

    def save_text(pr):
        pr["transcript"] = p["transcript"]
        old = pr.get("dub") or {}
        pr["dub"] = {"voices": voices, "band": band, "bg_volume": old.get("bg_volume", 1.0), "at": store.now()}
    store.update(pid, save_text)

    _separate(src, work, prog)
    prog(92, "Đang nghe giọng gốc để khớp đúng thời điểm từng câu...")
    try:
        moved = _align(p["transcript"], _speech_intervals(_vocals(src, work)), video.duration(src))
    except Exception as exc:  # timing stays as the AI gave it
        moved, ts_note = 0, (ts_note + "; " if ts_note else "") + f"không khớp được thời điểm: {exc}"

    def save_bg(pr):
        pr["transcript"] = p["transcript"]
        pr["dub"].update(background="work/nen_khong_loi.wav")
    store.update(pid, save_bg)
    kept = len(p["transcript"]) - n
    return (f"Đã trau chuốt {n} câu lồng tiếng" + (f" (giữ {kept} câu đã có)" if kept else "")
            + f", chọn giọng cho {len(voices)} người nói, tách giọng gốc, "
            f"khớp lại thời điểm {moved} câu theo giọng gốc. "
            + ("Phát hiện phụ đề chữ in cứng: sẽ che và thay bằng phụ đề Việt." if band["present"] else "Không thấy phụ đề in cứng.")
            + (f" ({ts_note})" if ts_note else ""))


# ------------------------------------------------------------------ render
def _read_wav(path: Path) -> array:
    with wave.open(str(path), "rb") as w:
        if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != SR:
            raise RuntimeError(f"Định dạng âm thanh không đúng: {path.name}")
        return array("h", w.readframes(w.getnframes()))


def _fit_line(text: str, voice: dict, window: float, folder: Path) -> Path:
    """Synthesize, then speed up just enough (TTS rate first, atempo last) to end before the next line."""
    from app.pipeline import _line_audio, _wav_seconds
    wav = _line_audio(text, voice, folder)
    dur = _wav_seconds(wav)
    if dur <= window or window <= 0.3:
        return wav
    boost = min(MAX_RATE_BOOST, int((dur / window - 1) * 100) + 4)
    faster = dict(voice, rate=max(-50, min(80, int(voice.get("rate", 0)) + boost)))
    wav = _line_audio(text, faster, folder)
    dur = _wav_seconds(wav)
    if dur <= window:
        return wav
    tempo = min(1.3, dur / window)
    out = wav.with_name(wav.stem + f"_t{int(tempo * 100)}.wav")
    if not out.exists():
        video.run(["ffmpeg", "-y", "-i", str(wav), "-filter:a", f"atempo={tempo:.3f}", "-ar", str(SR), "-ac", "1", "-c:a", "pcm_s16le", str(out)])
    return out


def _ass(cues: list[dict], w: int, h: int, band: dict | None, path: Path):
    size = max(26, int(min(w, h) * 0.058))
    margin = int(h * (1 - band["bottom"]) + h * 0.012) if band else int(h * (0.2 if h > w else 0.07))
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Talk,Arial,{size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,{max(2, size // 16)},1,2,{int(w * 0.05)},{int(w * 0.05)},{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def t(x):
        cs = int(round(max(0.0, x) * 100))
        hh, cs = divmod(cs, 360000); mm, cs = divmod(cs, 6000); ss, cs = divmod(cs, 100)
        return f"{hh}:{mm:02}:{ss:02}.{cs:02}"
    rows = [f"Dialogue: 0,{t(c['start'])},{t(c['end'])},Talk,,0,0,0,,{c['text'].replace('{', '').replace('}', '').replace(chr(92), '')}" for c in cues]
    path.write_text(head + "\n".join(rows) + "\n", encoding="utf-8-sig")


def render(pid: str, prog, **_):
    from app.pipeline import write_srt
    p = store.get(pid)
    d = p.get("dub") or {}
    if not d.get("background"):
        raise RuntimeError("Hãy chạy bước 3 (trau chuốt & tách giọng) trước.")
    if not p["options"].get("rights_confirmed"):
        raise RuntimeError("Chế độ lồng tiếng video gốc cần bạn xác nhận có quyền sử dụng video (tab Tuỳ chọn).")
    folder = _dir(pid)
    src = folder / p["source"]["file"]
    bg = folder / d["background"]
    root = folder / "render"; aud = root / "audio"
    aud.mkdir(parents=True, exist_ok=True)
    total = video.duration(src)
    w, h = video.video_size(src)
    segs = [s for s in p["transcript"] if (s.get("dub") or s.get("vi"))]
    voices = d.get("voices") or {}

    track = array("h", bytes(2 * int(total * SR + SR)))
    cues = []
    for k, s in enumerate(segs):
        prog(5 + int(70 * k / max(1, len(segs))), f"Lồng tiếng câu {k + 1}/{len(segs)}...")
        text = s.get("dub") or s["vi"]
        nxt = segs[k + 1]["start"] if k + 1 < len(segs) else total
        window = max(0.4, nxt - s["start"] - 0.08)
        v = voices.get(s["speaker"] or "?") or {"voice": tts.MALE, "rate": 0, "pitch": 0}
        wav = _fit_line(text, v, window, aud)
        samples = _read_wav(wav)
        at = int(s["start"] * SR)
        end = min(len(track), at + len(samples))
        track[at:end] = samples[: end - at]
        cues.append({"start": s["start"], "end": s["start"] + (end - at) / SR, "text": text})

    voice_wav = aud / "giong_viet.wav"
    with wave.open(str(voice_wav), "wb") as out:
        out.setnchannels(1); out.setsampwidth(2); out.setframerate(SR)
        out.writeframes(track.tobytes())

    band = d.get("band") or {}
    use_band = band if band.get("present") else None
    write_srt(cues, root / "phu_de_vi.srt")
    _ass(cues, w, h, use_band, root / "subs.ass")

    prog(80, "Đang ghép giọng Việt với nhạc nền gốc, che phụ đề cũ và gắn phụ đề Việt...")
    vf = "[0:v]"
    chain = []
    if use_band:
        y0 = int(h * band["top"]) // 2 * 2
        bh = max(8, int(h * (band["bottom"] - band["top"])) // 2 * 2)
        r = max(2, min(20, bh // 6))
        chain.append(f"[0:v]split[base][cut];[cut]crop={w}:{bh}:0:{y0},boxblur={r}:3,eq=brightness=-0.06[blur];"
                     f"[base][blur]overlay=0:{y0}[vb]")
        vf = "[vb]"
    chain.append(f"{vf}ass=subs.ass[v]")
    vol = float(d.get("bg_volume", 1.0))
    chain.append(f"[1:a]volume={vol:.2f}[bgm];[2:a]aformat=channel_layouts=stereo,volume=1.15[voc];"
                 f"[bgm][voc]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
    video.run(["ffmpeg", "-y", "-i", str(src), "-i", str(bg), "-i", str(voice_wav), "-filter_complex", ";".join(chain),
               "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", "-t", f"{total:.3f}", "video_final.mp4"], cwd=root)
    final = root / "video_final.mp4"

    def apply(pr):
        pr["render"] = {"video": "render/video_final.mp4", "srt": "render/phu_de_vi.srt", "duration": round(video.duration(final), 1),
                        "size": f"{w}x{h}", "mode": "dub", "source": "original", "scene_images": [], "shots": [],
                        "providers": ["Edge TTS", "demucs"], "at": store.now()}
    store.update(pid, apply)
    return f"Đã lồng tiếng {len(cues)} câu tiếng Việt trên video gốc ({video.duration(final):.0f} giây)" + (", đã che phụ đề cũ." if use_band else ".")
