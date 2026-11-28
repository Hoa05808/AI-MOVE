"""The five stages: recognize → translate → new script → render → review."""
import hashlib
import json
import re
import shutil
import wave
from pathlib import Path

from app import dub, gemini, images, moderation, stock, store, tts, video

STYLE_EN = {
    "Điện ảnh chân thực": "photorealistic cinematic film still, 35mm, natural lighting, detailed environment",
    "Phim truyền hình Việt": "realistic Vietnamese TV drama still, soft natural light, true-to-life colors",
    "Cổ trang Việt Nam": "cinematic historical Vietnamese period drama, traditional costumes and architecture, dramatic lighting",
    "Hoạt hình 3D": "stylized 3D animated movie frame, soft global illumination, expressive characters",
    "Anime": "high quality anime illustration, cel shading, detailed background",
    "Tranh màu nước": "delicate watercolor illustration, soft paper texture",
}
SIZES = images.SIZES
LEAD, GAP, TAIL = 0.5, 0.35, 0.8

SYSTEM_ANALYST = ("Bạn là chuyên viên phụ đề và biên kịch phân tích phim. Trả lời CHỈ bằng JSON hợp lệ theo đúng cấu trúc yêu cầu.")
SYSTEM_WRITER = ("Bạn là biên kịch Việt Nam giàu kinh nghiệm viết phim ngắn cho TikTok/YouTube. Bạn sáng tác câu chuyện "
                 "MỚI HOÀN TOÀN, chỉ lấy cảm hứng ở mức ý tưởng/motif, tuyệt đối không sao chép tên, lời thoại hay "
                 "chuỗi sự kiện của tác phẩm gốc. Trả lời CHỈ bằng JSON hợp lệ.")


def _dir(pid: str) -> Path:
    return store.project_dir(pid)


def _seconds(v) -> float:
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", ".")
    try:
        parts = [float(x) for x in s.split(":")]
    except ValueError:
        return 0.0
    total = 0.0
    for x in parts:
        total = total * 60 + x
    return total


def fix_timestamps(segments: list[dict], duration: float) -> tuple[list[dict], str]:
    """The AI sometimes writes 6:38.5 as 638.5 (minutes and seconds glued together). Detect and repair that;
    as a last resort rescale, and always clamp to the real video length."""
    if not segments or duration <= 0:
        return segments, ""
    limit = duration * 1.03 + 1.0
    values = [v for s in segments for v in (s["start"], s["end"])]
    note = ""
    if max(values) > limit:
        # mostly "mmss.s" numbers; the odd 360.5 (= 3:60.5 = 4:00.5) still converts correctly with the same formula
        if sum((v % 100) < 60 for v in values) >= 0.75 * len(values):
            def conv(v):
                return int(v // 100) * 60 + (v % 100)
            fixed = [dict(s, start=round(conv(s["start"]), 2), end=round(conv(s["end"]), 2)) for s in segments]
            starts = [s["start"] for s in fixed]
            in_order = all(a <= b + 0.5 for a, b in zip(starts, starts[1:]))
            if in_order and max(max(s["start"], s["end"]) for s in fixed) <= limit:
                segments, note = fixed, "đã sửa mốc thời gian AI ghi kiểu phút-giây"
        if not note:
            factor = duration / max(values)
            segments = [dict(s, start=round(s["start"] * factor, 2), end=round(s["end"] * factor, 2)) for s in segments]
            note = "đã co giãn mốc thời gian cho khớp độ dài video"
    for s in segments:
        s["start"] = max(0.0, min(s["start"], duration - 0.2))
        s["end"] = max(s["start"] + 0.3, min(s["end"], duration))
    segments.sort(key=lambda x: x["start"])
    return segments, note


def srt_time(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000); m, ms = divmod(ms, 60_000); s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def write_srt(cues: list[dict], path: Path, key: str = "text"):
    blocks = []
    for i, c in enumerate(cues, 1):
        blocks.append(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c.get(key, '')}\n")
    path.write_text("\n".join(blocks), encoding="utf-8-sig")


# ---------------------------------------------------------------- 1. recognize
RECOGNIZE_PROMPT = """Hãy XEM và NGHE toàn bộ video này rồi trả về JSON đúng cấu trúc:
{
  "language": "mã ngôn ngữ lời thoại chính, ví dụ zh, en, ko",
  "segments": [
    {"start": 12.4, "end": 15.1, "speaker": "nhãn người nói, ví dụ 'Cô gái áo trắng' hoặc tên nếu được gọi", "text": "lời thoại NGUYÊN VĂN bằng ngôn ngữ gốc"}
  ],
  "analysis": {
    "summary": "tóm tắt cốt truyện bằng tiếng Việt, 6-12 câu",
    "genre": "thể loại", "tone": "không khí/giọng điệu",
    "characters": [{"name": "tên hoặc nhãn trong phim", "gender": "nam/nữ", "age": "ước lượng", "role": "vai trò trong truyện", "appearance": "ngoại hình", "personality": "tính cách"}],
    "scenes": [{"start": 0, "end": 30, "location": "bối cảnh", "description": "diễn biến chính"}],
    "plot_beats": ["mở đầu", "xung đột", "cao trào", "kết thúc"],
    "themes": ["chủ đề chính"]
  }
}
Quy tắc: video dài {duration:.1f} giây. start/end là SỐ GIÂY tính từ đầu video (từ 0 đến {duration:.1f}),
ví dụ 1 phút 25,5 giây phải ghi là 85.5 — KHÔNG ghi 125.5 hay "1:25". Ghi đủ mọi câu thoại và lời dẫn nghe được, theo thứ tự thời gian.
Bỏ qua nhạc nền không lời. Nếu video không có lời thoại, để segments rỗng và mô tả kỹ hình ảnh trong analysis.
Mọi trường trong analysis viết bằng tiếng Việt."""


def recognize(pid: str, prog, **_):
    p = store.get(pid)
    if not p.get("source"):
        raise RuntimeError("Chưa có video nguồn.")
    if not video.available():
        raise RuntimeError("Cần cài FFmpeg (ffmpeg và ffprobe) và thêm vào PATH.")
    folder = _dir(pid)
    src = folder / p["source"]["file"]
    work = folder / "work"; work.mkdir(exist_ok=True)
    small = work / "upload_small.mp4"
    prog(5, "Đang nén video bản nhẹ để gửi cho AI...")
    video.prepare_for_upload(src, small)
    prog(15, "Đang tải video lên Gemini...")
    file_ref = gemini.upload_file(small, "video/mp4", progress=lambda m: prog(25, m))
    prog(35, "Gemini đang nghe lời thoại và xem diễn biến (có thể mất vài phút)...")
    src_duration = video.duration(src)
    prompt = RECOGNIZE_PROMPT.replace("{duration:.1f}", f"{src_duration:.1f}")
    data = gemini.generate_json(prompt, SYSTEM_ANALYST, files=[file_ref], temperature=0.2)
    segments = []
    for s in data.get("segments") or []:
        text = str(s.get("text", "")).strip()
        if not text:
            continue
        start, end = _seconds(s.get("start", 0)), _seconds(s.get("end", 0))
        segments.append({"start": start, "end": max(end, start + 0.5), "speaker": str(s.get("speaker", "")).strip(), "text": text, "vi": ""})
    segments, ts_note = fix_timestamps(segments, src_duration)
    analysis = data.get("analysis") or {}
    if not analysis.get("summary"):
        raise RuntimeError("AI không phân tích được nội dung video. Thử lại hoặc dùng video rõ tiếng hơn.")

    def apply(pr):
        pr["transcript"] = segments
        pr["analysis"] = analysis
        pr["source"]["language"] = data.get("language", "")
        pr["source"]["duration"] = round(src_duration, 1)
    store.update(pid, apply)
    small.unlink(missing_ok=True)
    return (f"Nhận dạng {len(segments)} câu thoại ({data.get('language', '?')}), {len(analysis.get('characters', []))} nhân vật, "
            f"{len(analysis.get('scenes', []))} phân cảnh." + (f" ({ts_note})" if ts_note else ""))


# ---------------------------------------------------------------- 2. translate
def translate(pid: str, prog, **_):
    p = store.get(pid)
    segs = p.get("transcript") or []
    if not p.get("analysis"):
        raise RuntimeError("Hãy chạy bước 1 (nhận dạng) trước.")
    if not segs:
        return "Video không có lời thoại; bỏ qua bước dịch."
    a = p["analysis"]
    context = json.dumps({"summary": a.get("summary"), "characters": a.get("characters")}, ensure_ascii=False)[:4000]
    batch = 50
    for start in range(0, len(segs), batch):
        chunk = segs[start:start + batch]
        prog(5 + int(90 * start / len(segs)), f"Đang dịch câu {start + 1}-{start + len(chunk)}/{len(segs)}...")
        todo = [{"i": start + i, "speaker": s["speaker"], "text": s["text"]} for i, s in enumerate(chunk)]
        for _attempt in range(2):
            prompt = ("Dịch các câu thoại phim sau sang tiếng Việt tự nhiên như phụ đề chuyên nghiệp: ngắn gọn, đúng ngữ cảnh, "
                      "xưng hô hợp quan hệ nhân vật, giữ tên riêng nhất quán.\n"
                      f"Bối cảnh phim: {context}\n"
                      'Trả JSON: {"items": [{"i": số thứ tự, "vi": "bản dịch"}]}\n'
                      f"Câu cần dịch: {json.dumps(todo, ensure_ascii=False)}")
            out = gemini.generate_json(prompt, SYSTEM_ANALYST, temperature=0.3)
            items = out.get("items", out) if isinstance(out, dict) else out
            for it in items or []:
                try:
                    idx = int(it["i"])
                except (KeyError, TypeError, ValueError):
                    continue
                if 0 <= idx < len(segs) and str(it.get("vi", "")).strip():
                    segs[idx]["vi"] = str(it["vi"]).strip()
            todo = [t for t in todo if not segs[t["i"]]["vi"]]
            if not todo:
                break
    missing = sum(1 for s in segs if not s["vi"])
    write_srt(segs, _dir(pid) / "work" / "ban_dich_goc_vi.srt", key="vi")

    def apply(pr):
        pr["transcript"] = segs
    store.update(pid, apply)
    return f"Đã dịch {len(segs) - missing}/{len(segs)} câu." + (f" Còn {missing} câu trống, có thể sửa tay." if missing else "")


# ---------------------------------------------------------------- 3. new script
def _script_prompt(p: dict) -> str:
    o = p["options"]
    a = p["analysis"]
    dialog = "\n".join(f"- {s['speaker']}: {s['vi'] or s['text']}" for s in p.get("transcript") or [])[:9000]
    return f"""TƯ LIỆU THAM KHẢO (chỉ để lấy cảm hứng, KHÔNG sao chép):
Tóm tắt: {a.get('summary')}
Thể loại: {a.get('genre')} — Không khí: {a.get('tone')}
Các nút truyện: {json.dumps(a.get('plot_beats', []), ensure_ascii=False)}
Chủ đề: {json.dumps(a.get('themes', []), ensure_ascii=False)}
Nhân vật gốc: {json.dumps([{k: c.get(k) for k in ('name', 'role', 'personality')} for c in a.get('characters', [])], ensure_ascii=False)}
Trích lời thoại (đã dịch):
{dialog}

YÊU CẦU SÁNG TÁC:
- Viết một câu chuyện MỚI, chân thật, hấp dẫn, giữ được sức hút cảm xúc/chủ đề của tư liệu nhưng thay đổi: tên nhân vật (tên Việt mới), nghề nghiệp/hoàn cảnh, bối cảnh, chuỗi sự kiện, chi tiết và cái kết. Không dịch lại hay diễn đạt lại lời thoại gốc.
- Bối cảnh: {o['setting']} (địa điểm cụ thể, có thật hoặc chân thực ở Việt Nam).
- Phong cách hình ảnh: {o['style']}.
- Đúng {o['scenes']} cảnh. Mỗi cảnh 2-6 câu; mỗi câu tối đa 30 từ, tiếng Việt tự nhiên, đời thường, có cảm xúc.
- Cảnh 1 phải có "hook" gây tò mò trong 3 giây đầu; cảnh cuối có cú twist hoặc kết mở cuốn hút.
- Có thể dùng "narrator" (người dẫn chuyện) cho câu dẫn.
- visual_en: mỗi cảnh một góc máy khác nhau (toàn cảnh, trung cảnh, hai người, cận cảnh đồ vật...), phải thấy rõ bối cảnh và hành động, không cảnh nào chỉ là cận mặt một người; viết hành động cụ thể ở đầu câu.
- Nội dung an toàn cho TikTok: không bạo lực máu me, không tình dục, không xúc phạm, không hành vi nguy hiểm, không trẻ em trong tình huống nguy hại, không thông tin sai lệch.
- Ghi chú thêm của người dùng: {o.get('direction') or '(không có)'}

Trả JSON đúng cấu trúc:
{{
  "title": "tên phim mới",
  "logline": "1-2 câu giới thiệu",
  "inspiration_note": "đã lấy cảm hứng gì và đã thay đổi những gì so với bản gốc",
  "characters": [{{"id": "c1", "name": "tên Việt", "gender": "nam|nữ", "age": 28, "role": "vai trò", "personality": "tính cách",
                   "appearance": "ngoại hình (tiếng Việt)",
                   "appearance_en": "fixed English visual description used for every image: Vietnamese ethnicity, age, face, hairstyle, outfit with colors"}}],
  "scenes": [{{"id": "s1", "location": "địa điểm cụ thể", "time_of_day": "sáng/chiều/tối/đêm", "summary": "diễn biến cảnh",
               "visual_en": "English cinematic shot description: camera angle, composition, action, mood, lighting; describe the Vietnamese environment in detail; no text on screen",
               "characters": ["c1"],
               "lines": [{{"speaker": "c1 hoặc narrator", "text": "lời thoại tiếng Việt", "emotion": "cảm xúc",
                           "shot_en": "3-6 English words to search stock footage for what is SEEN during this line, e.g. 'asian woman opening wooden door'"}}]}}]
}}"""


def normalize_script(script: dict, narrator_voice: str) -> dict:
    chars = script.get("characters") or []
    for i, c in enumerate(chars, 1):
        c["id"] = str(c.get("id") or f"c{i}")
        c.setdefault("appearance_en", c.get("appearance", ""))
    ids = {c["id"] for c in chars}
    scenes = []
    for i, s in enumerate(script.get("scenes") or [], 1):
        lines = []
        for ln in s.get("lines") or []:
            text = str(ln.get("text", "")).strip()
            if not text:
                continue
            spk = str(ln.get("speaker", "narrator")).strip()
            lines.append({"speaker": spk if spk in ids else "narrator", "text": text, "emotion": str(ln.get("emotion", "")),
                          "shot_en": " ".join(str(ln.get("shot_en", "")).split())[:80]})
        s["id"] = f"s{i}"
        s["lines"] = lines
        s["characters"] = [c for c in s.get("characters") or [] if c in ids]
        scenes.append(s)
    script["characters"] = chars
    script["scenes"] = scenes
    tts.assign_voices(chars)
    script.setdefault("narrator", {"voice": narrator_voice, "rate": -4, "pitch": 0})
    return script


def write_script(pid: str, prog, **_):
    p = store.get(pid)
    if not p.get("analysis"):
        raise RuntimeError("Hãy chạy bước 1 trước.")
    prog(20, "Biên kịch AI đang sáng tác câu chuyện mới...")
    script = gemini.generate_json(_script_prompt(p), SYSTEM_WRITER, temperature=0.95)
    if not isinstance(script, dict) or not script.get("scenes"):
        raise RuntimeError("AI chưa tạo được kịch bản hợp lệ, hãy chạy lại.")
    script = normalize_script(script, p["options"].get("narrator_voice") or tts.MALE)
    if not any(s["lines"] for s in script["scenes"]):
        raise RuntimeError("Kịch bản không có lời thoại nào, hãy chạy lại.")
    _save_script_text(pid, script)

    def apply(pr):
        pr["script"] = script
    store.update(pid, apply)
    n_lines = sum(len(s["lines"]) for s in script["scenes"])
    return f"Kịch bản “{script.get('title', '')}”: {len(script['characters'])} nhân vật, {len(script['scenes'])} cảnh, {n_lines} câu thoại."


def _save_script_text(pid: str, script: dict):
    names = {c["id"]: c["name"] for c in script.get("characters", [])}
    out = [f"# {script.get('title', '')}", "", script.get("logline", ""), "", "## Nhân vật"]
    out += [f"- {c['name']} ({c.get('gender', '')}, {c.get('age', '')}): {c.get('role', '')}. {c.get('appearance', '')}" for c in script.get("characters", [])]
    for i, s in enumerate(script.get("scenes", []), 1):
        out += ["", f"## Cảnh {i} — {s.get('location', '')} ({s.get('time_of_day', '')})", s.get("summary", "")]
        out += [f"**{names.get(l['speaker'], 'Người dẫn chuyện')}**: {l['text']}" for l in s["lines"]]
    work = _dir(pid) / "work"; work.mkdir(exist_ok=True)
    (work / "kich_ban_moi.md").write_text("\n".join(out), encoding="utf-8")


# ---------------------------------------------------------------- 4. render
def _short(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0]


def _scene_prompt(script: dict, scene: dict, options: dict) -> str:
    """Scene action first, then who/where, style last: image models weight the start of the prompt most,
    and long style-first prompts made every scene come out as the same generic portrait."""
    style = STYLE_EN.get(options["style"], options["style"])
    chars = {c["id"]: c for c in script["characters"]}
    visual = scene.get("visual_en", "")
    for c in chars.values():  # names mean nothing to the image model; describe people instead
        words = str(c.get("name", "")).split()
        if not words:
            continue
        person = "the " + ("woman" if str(c.get("gender", "")).lower().startswith(("nữ", "nu", "f")) else "man")
        for form in dict.fromkeys([" ".join(words), " ".join(words[-2:]), words[-1]]):
            if len(form) > 2:
                visual = re.sub(rf"\b{re.escape(form)}\b", person, visual)
    who = "; ".join(_short(chars[c]["appearance_en"].replace("Vietnamese ethnicity, ", "Vietnamese "), 140)
                    for c in scene.get("characters", [])[:3] if c in chars)
    return (f"{_short(visual, 420)}. Place: {scene.get('location', '')}, Vietnam, {scene.get('time_of_day', '')}."
            + (f" People: {who}." if who else "") + f" {style}")


def _portrait_prompt(c: dict, options: dict) -> str:
    style = STYLE_EN.get(options["style"], options["style"])
    return f"{style}. Character portrait, upper body, facing camera, plain soft background. {c.get('appearance_en', '')}"


def _seed(text: str) -> int:
    return int(hashlib.sha1(text.encode()).hexdigest()[:7], 16)


def _prompts_file(folder: Path) -> Path:
    return folder / "prompts.json"


def _cached_image(stem: Path, prompt: str) -> Path | None:
    """Reuse an image only if it was drawn from exactly the same prompt (script edits trigger a redraw)."""
    f = _prompts_file(stem.parent)
    known = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    hit = images.find(stem)
    return hit if hit and known.get(stem.name) == prompt else None


def _draw(stem: Path, prompt: str, aspect: str, seed, refs=None, wait_note=None) -> tuple[Path, str]:
    path, used = images.make_image(prompt, aspect, stem, seed=seed, refs=refs, wait_note=wait_note)
    f = _prompts_file(stem.parent)
    known = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    known[stem.name] = prompt
    f.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
    return path, used


def scene_image(pid: str, index: int, fresh: bool = False, wait_note=None) -> tuple[Path, str]:
    p = store.get(pid)
    script, o = p["script"], p["options"]
    folder = _dir(pid) / "render" / "images"; folder.mkdir(parents=True, exist_ok=True)
    stem = folder / f"scene_{index + 1:02d}"
    scene = script["scenes"][index]
    prompt = _scene_prompt(script, scene, o)
    if not fresh:
        hit = _cached_image(stem, prompt)
        if hit:
            return hit, "cache"
    refs = []
    for cid in scene.get("characters", [])[:3]:
        r = images.find(folder / f"portrait_{cid}")
        if r:
            refs.append(r)
    seed = None if fresh else _seed(pid + scene["id"])
    return _draw(stem, prompt, o["aspect"], seed, refs, wait_note)


def _wav_seconds(path: Path) -> float:
    with wave.open(str(path), "rb") as w:
        return w.getnframes() / float(w.getframerate())


def _voice_for(script: dict, speaker: str) -> dict:
    for c in script["characters"]:
        if c["id"] == speaker:
            return c["voice"]
    return script.get("narrator") or {"voice": tts.MALE, "rate": -4, "pitch": 0}


def _line_audio(text: str, v: dict, folder: Path) -> Path:
    key = hashlib.sha1(f"{text}|{v['voice']}|{v['rate']}|{v['pitch']}".encode()).hexdigest()[:16]
    wav = folder / f"line_{key}.wav"
    if not wav.exists():
        mp3 = folder / f"line_{key}.mp3"
        tts.synthesize(text, v["voice"], int(v["rate"]), int(v["pitch"]), mp3)
        video.to_wav(mp3, wav)
        mp3.unlink(missing_ok=True)
    return wav


def _ass(cues: list[dict], w: int, h: int, path: Path):
    vertical = h > w
    size, margin = (46, 250) if vertical else (44, 50)
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Talk,Arial,{size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,-1,0,0,0,100,100,0,0,1,3,1,2,40,40,{margin},1
Style: Narr,Arial,{size},&H0080F0FF,&H000000FF,&H00000000,&H80000000,-1,-1,0,0,100,100,0,0,1,3,1,2,40,40,{margin},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

    def t(x):
        cs = int(round(max(0.0, x) * 100))
        hh, cs = divmod(cs, 360000); mm, cs = divmod(cs, 6000); ss, cs = divmod(cs, 100)
        return f"{hh}:{mm:02}:{ss:02}.{cs:02}"
    rows = []
    for c in cues:
        text = re.sub(r"[{}\\]", "", c["text"]).replace("\n", " ")
        rows.append(f"Dialogue: 0,{t(c['start'])},{t(c['end'])},{'Narr' if c['narrator'] else 'Talk'},,0,0,0,,{text}")
    path.write_text(head + "\n".join(rows) + "\n", encoding="utf-8-sig")


SHOT_PROMPT = """Với MỖI câu thoại dưới đây, viết 1 từ khoá tìm video trên thư viện video stock (Pexels) bằng TIẾNG ANH,
3-6 từ, mô tả hình ảnh nên xuất hiện trên màn hình khi câu đó được nói: người (giới tính, độ tuổi, dùng từ 'asian'),
hành động cụ thể, nơi chốn. Ví dụ: "asian woman opening wooden door", "dog sitting on porch fog", "old man pouring herbal tea".
Không dùng tên riêng, không dùng từ trừu tượng (như 'betrayal', 'sadness' đứng một mình). Các câu liên tiếp nên có hình khác nhau
(đổi giữa người nói, người nghe, đồ vật, phong cảnh) để video sinh động.
Trả JSON: {"scenes": [{"scene": 1, "shots": ["...", "..."]}]} — số shots của mỗi cảnh đúng bằng số câu thoại của cảnh đó.
Dữ liệu: """


def ensure_shot_queries(pid: str):
    """Older scripts (or hand-added lines) lack per-line footage queries; ask the AI for all of them in one call."""
    s = store.get(pid)["script"]
    chars = {c["id"]: c for c in s["characters"]}

    def who(spk):
        c = chars.get(spk)
        return "người dẫn chuyện" if not c else f"{c.get('gender', '')} {c.get('age', '')} tuổi, {c.get('role', '')}"
    payload = [{"scene": i + 1, "location": sc.get("location"), "visual": sc.get("visual_en"),
                "lines": [{"speaker": who(l["speaker"]), "text": l["text"]} for l in sc["lines"]]}
               for i, sc in enumerate(s["scenes"])]
    out = gemini.generate_json(SHOT_PROMPT + json.dumps(payload, ensure_ascii=False), SYSTEM_ANALYST, temperature=0.4)
    mapping = {}
    for x in (out.get("scenes") if isinstance(out, dict) else out) or []:
        try:
            mapping[int(x["scene"])] = x.get("shots") or []
        except (KeyError, TypeError, ValueError):
            continue

    def apply(pr):
        for i, sc in enumerate(pr["script"]["scenes"]):
            shots = mapping.get(i + 1, [])
            for j, l in enumerate(sc["lines"]):
                if not l.get("shot_en"):
                    q = str(shots[j]).strip() if j < len(shots) else ""
                    l["shot_en"] = q or images.ascii_prompt(sc.get("visual_en") or sc.get("location", ""), 60)
    store.update(pid, apply)


def render(pid: str, prog, fresh_images: bool = False, **_):
    p = store.get(pid)
    script, o = p.get("script"), p["options"]
    if not script:
        raise RuntimeError("Hãy tạo kịch bản (bước 3) trước.")
    if not video.available():
        raise RuntimeError("Cần cài FFmpeg (ffmpeg và ffprobe) và thêm vào PATH.")
    w, h = SIZES.get(o["aspect"], SIZES["9:16"])
    root = _dir(pid) / "render"
    img_dir, aud_dir, clip_dir = root / "images", root / "audio", root / "clips"
    for d in (img_dir, aud_dir, clip_dir):
        d.mkdir(parents=True, exist_ok=True)
    providers = set()
    source = o.get("visual_source", "pexels")
    chars = script["characters"]

    if source == "pexels":
        stock._key()  # fail early with a clear message when the key is missing
        if any(not l.get("shot_en") for sc in script["scenes"] for l in sc["lines"]):
            prog(3, "AI đang chọn cảnh quay phù hợp cho từng câu thoại...")
            ensure_shot_queries(pid)
            script = store.get(pid)["script"]
        return _render_scenes(pid, p, script, prog, w, h, root, aud_dir, clip_dir, [], providers, source)

    # Portraits serve as identity references, which only Gemini can use; skip them on the free provider to save time.
    if images.provider() == "gemini":
        for i, c in enumerate(chars):
            if images.provider() != "gemini":
                break  # Gemini just hit its quota; portraits are useless to the free provider
            stem = img_dir / f"portrait_{c['id']}"
            prompt = _portrait_prompt(c, o)
            if not fresh_images and _cached_image(stem, prompt):
                continue
            prog(2 + int(10 * i / max(1, len(chars))), f"Đang vẽ chân dung nhân vật {c['name']}...")
            _, used = _draw(stem, prompt, o["aspect"], None if fresh_images else _seed(pid + c["id"]))
            providers.add(used)

    scenes = script["scenes"]
    scene_imgs = []
    for i in range(len(scenes)):
        pct = 12 + int(38 * i / len(scenes))
        prog(pct, f"Đang vẽ khung cảnh {i + 1}/{len(scenes)}...")
        note = lambda m, i=i, pct=pct: prog(pct, f"Cảnh {i + 1}/{len(scenes)}: {m}")
        path, used = scene_image(pid, i, fresh=fresh_images, wait_note=note)
        scene_imgs.append(path)
        if used != "cache":
            providers.add(used)
    return _render_scenes(pid, p, script, prog, w, h, root, aud_dir, clip_dir, scene_imgs, providers, source)


def _render_scenes(pid, p, script, prog, w, h, root, aud_dir, clip_dir, scene_imgs, providers, source):
    """Voices every line, then builds each scene either from its AI image (Ken Burns) or from one real
    stock clip per dialogue line, so the picture changes with what is being said."""
    o = p["options"]
    scenes = script["scenes"]
    img_dir = root / "images"
    chars = script["characters"]
    stock_dir, thumb_dir = root / "stock", root / "stock_thumbs"
    if source == "pexels":
        shutil.rmtree(thumb_dir, ignore_errors=True)
        thumb_dir.mkdir(parents=True)

    def rel(x: Path) -> str:
        return x.relative_to(_dir(pid)).as_posix()

    lead, gap, tail = aud_dir / "sil_lead.wav", aud_dir / "sil_gap.wav", aud_dir / "sil_tail.wav"
    for f, sec in ((lead, LEAD), (gap, GAP), (tail, TAIL)):
        if not f.exists():
            video.silence(f, sec)

    cues, clips, shots, used, offset = [], [], [], set(), 0.0
    base = 10 if source == "pexels" else 50
    for i, scene in enumerate(scenes):
        pct = base + int((90 - base) * i / len(scenes))
        prog(pct, f"Lồng tiếng cảnh {i + 1}/{len(scenes)}...")
        parts, cursor, seg_lens, seg_start = [lead], LEAD, [], 0.0
        for j, line in enumerate(scene["lines"]):
            wav = _line_audio(line["text"], _voice_for(script, line["speaker"]), aud_dir)
            d = _wav_seconds(wav)
            cues.append({"start": offset + cursor, "end": offset + cursor + d, "text": line["text"], "narrator": line["speaker"] == "narrator"})
            parts.append(wav); cursor += d
            if j < len(scene["lines"]) - 1:
                parts.append(gap); cursor += GAP
            seg_lens.append(cursor - seg_start); seg_start = cursor
        if not scene["lines"]:
            parts += [gap] * 6
        parts.append(tail)
        scene_wav = aud_dir / f"scene_{i + 1:02d}.wav"
        video.concat_files(parts, scene_wav, aud_dir)
        scene_dur = _wav_seconds(scene_wav)
        clip = clip_dir / f"clip_{i + 1:02d}.mp4"

        if source == "pexels":
            seg_lens = seg_lens or [scene_dur]
            seg_lens[-1] += scene_dur - sum(seg_lens)  # last shot also covers the tail silence
            segs = []
            for j, length in enumerate(seg_lens):
                line = scene["lines"][j] if j < len(scene["lines"]) else {}
                query = images.ascii_prompt(line.get("shot_en") or scene.get("visual_en") or scene.get("location", ""), 80)
                prog(pct, f"Cảnh {i + 1}/{len(scenes)} · câu {j + 1}: tìm video “{query}”...")
                item = stock.find_clip(query, w, h, used, length)
                used.add(item["id"])
                src = stock.download(item, stock_dir)
                seg = clip_dir / f"seg_{i + 1:02d}_{j + 1:02d}.mp4"
                video.stock_segment(src, seg, length, w, h, start=0.5 if item["duration"] > length + 1.5 else 0.0)
                thumb = thumb_dir / f"s{i + 1:02d}_{j + 1:02d}.jpg"
                video.thumbnail(seg, thumb, min(1.0, length / 2))
                segs.append(seg)
                shots.append({"scene": i, "line": j, "query": query, "page": item["page"], "author": item["author"],
                              "provider": item.get("provider", ""), "thumb": rel(thumb)})
                providers.add(item.get("provider", "stock"))
            scene_video = clip_dir / f"scene_{i + 1:02d}_video.mp4"
            video.concat_files(segs, scene_video, clip_dir)
            video.mux(scene_video, scene_wav, clip, scene_dur)
            for s in segs + [scene_video]:
                s.unlink(missing_ok=True)
            offset += scene_dur
        else:
            offset += video.scene_clip(scene_imgs[i], scene_wav, clip, i, w, h)
        clips.append(clip)

    prog(92, "Đang ghép các cảnh, gắn phụ đề và nhạc nền...")
    video.concat_files(clips, clip_dir / "joined.mp4", clip_dir)
    write_srt(cues, root / "phu_de_vi.srt")
    _ass(cues, w, h, root / "subs.ass")
    bgm = (_dir(pid) / p["bgm"]["file"]) if p.get("bgm") else None
    video.finalize("clips/joined.mp4", "subs.ass", "video_final.mp4", root, bgm, float(o.get("bgm_volume", 0.15)))
    (clip_dir / "joined.mp4").unlink(missing_ok=True)
    total = video.duration(root / "video_final.mp4")

    def apply(pr):
        pr["render"] = {
            "video": "render/video_final.mp4", "srt": "render/phu_de_vi.srt", "duration": round(total, 1),
            "size": f"{w}x{h}", "source": source, "scene_images": [rel(x) for x in scene_imgs], "shots": shots,
            "portraits": {c["id"]: rel(images.find(img_dir / f"portrait_{c['id']}")) for c in chars if images.find(img_dir / f"portrait_{c['id']}")},
            "providers": sorted(providers), "at": store.now(),
        }
    store.update(pid, apply)
    kind = f"{len(shots)} đoạn video thật" if source == "pexels" else "ảnh AI"
    return f"Đã dựng video {total:.0f} giây, {len(scenes)} cảnh, {len(cues)} câu lồng tiếng, hình: {kind}" + (f" ({', '.join(sorted(providers))})." if providers else ".")


# ---------------------------------------------------------------- 5. review
def review(pid: str, prog, **_):
    p = store.get(pid)
    if not (p.get("render") or {}).get("video"):
        raise RuntimeError("Hãy dựng video (bước 4) trước.")
    prog(30, "Đang kiểm duyệt kịch bản, độ nguyên bản và kỹ thuật video...")
    result = moderation.run(p, _dir(pid))

    def apply(pr):
        pr["review"] = result
        pr["approval"] = None
    store.update(pid, apply)
    return f"Kết quả: {result['decision']} — điểm {result['score']}/100. Cần bạn xem video và bấm duyệt."


def _by_mode(remake_fn, dub_fn):
    def run(pid: str, prog, **kw):
        return (dub_fn if store.get(pid)["options"].get("mode") == "dub" else remake_fn)(pid, prog, **kw)
    return run


STAGE_FUNCS = {"recognize": recognize, "translate": translate, "script": _by_mode(write_script, dub.prepare),
               "render": _by_mode(render, dub.render), "review": review}
