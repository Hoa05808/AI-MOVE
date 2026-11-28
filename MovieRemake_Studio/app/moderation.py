"""Stage 5: automatic screening. It only supports the human decision; a person must still approve."""
import difflib
import json
from pathlib import Path

from app import gemini, video

SENSITIVE = ["tự sát", "tự tử", "ma túy", "ma tuý", "chế tạo bom", "súng", "giết", "máu me", "khỏa thân", "khoả thân",
             "tình dục", "cờ bạc", "cá độ", "lừa đảo đầu tư", "xâm hại", "bạo hành trẻ em"]


def _lines(script: dict) -> list[str]:
    return [l["text"] for s in script.get("scenes", []) for l in s.get("lines", [])]


def originality(p: dict) -> tuple[list[dict], float]:
    findings = []
    new = _lines(p.get("script") or {})
    orig = [s.get("vi") or "" for s in p.get("transcript") or [] if (s.get("vi") or "").strip()]
    worst = 0.0
    if orig and new:
        copied = []
        for line in new:
            best = max(difflib.SequenceMatcher(None, line.lower(), o.lower()).ratio() for o in orig)
            worst = max(worst, best)
            if best >= 0.75 and len(line) > 12:
                copied.append(line)
        if copied:
            findings.append({"severity": "review", "category": "nguyên bản",
                             "message": f"{len(copied)} câu thoại gần giống lời thoại bản gốc, nên viết lại: " + " | ".join(copied[:3])})
    old_names = [str(c.get("name", "")).strip() for c in (p.get("analysis") or {}).get("characters", [])]
    text = " ".join(new + [c.get("name", "") for c in (p.get("script") or {}).get("characters", [])]).lower()
    reused = [n for n in old_names if len(n) >= 2 and not n.lower().startswith(("cô", "anh", "chị", "ông", "bà", "người", "nhân vật", "cậu")) and n.lower() in text]
    if reused:
        findings.append({"severity": "review", "category": "nguyên bản", "message": "Kịch bản dùng lại tên nhân vật gốc: " + ", ".join(reused)})
    if not findings:
        findings.append({"severity": "pass", "category": "nguyên bản",
                         "message": f"Không có câu thoại trùng bản gốc (độ giống cao nhất {worst:.0%})."})
    return findings, worst


def technical(p: dict, folder: Path) -> list[dict]:
    r = p.get("render") or {}
    f = folder / r.get("video", "")
    if not r.get("video") or not f.exists():
        return [{"severity": "critical", "category": "kỹ thuật", "message": "Không tìm thấy video đã dựng."}]
    out = []
    dur = video.duration(f)
    w, h = video.video_size(f)
    if r.get("mode") == "dub":
        out.append({"severity": "pass", "category": "kỹ thuật", "message": f"Video {w}x{h}, dài {dur:.0f} giây; hình gốc, giọng gốc đã tách bỏ, lồng tiếng Việt + phụ đề Việt."})
    else:
        origin = ("cảnh quay thật từ thư viện video miễn phí bản quyền (" + ", ".join(r.get("providers") or ["stock"]) + ")"
                  if r.get("source") == "pexels" else "khung hình do AI vẽ mới")
        out.append({"severity": "pass", "category": "kỹ thuật", "message": f"Video {w}x{h}, dài {dur:.0f} giây; {origin}, không dùng cảnh của video gốc."})
    if not video.has_audio(f):
        out.append({"severity": "critical", "category": "kỹ thuật", "message": "Video không có âm thanh."})
    if dur < 10:
        out.append({"severity": "review", "category": "kỹ thuật", "message": "Video ngắn dưới 10 giây."})
    if dur > 600:
        out.append({"severity": "review", "category": "kỹ thuật", "message": "Video dài hơn 10 phút; TikTok có thể giới hạn với một số tài khoản."})
    return out


def keywords(p: dict) -> list[dict]:
    text = " ".join(_lines(p.get("script") or {})).lower()
    hits = [k for k in SENSITIVE if k in text]
    if hits:
        return [{"severity": "review", "category": "nội dung", "message": "Có từ khóa nhạy cảm cần xem lại ngữ cảnh: " + ", ".join(hits)}]
    return [{"severity": "pass", "category": "nội dung", "message": "Không có từ khóa nhạy cảm trong danh sách."}]


def ai_review(p: dict) -> tuple[list[dict], int | None]:
    if not gemini.has_key():
        return [{"severity": "info", "category": "AI", "message": "Chưa có Gemini key nên bỏ qua kiểm duyệt AI."}], None
    s = p["script"]
    payload = {"title": s.get("title"), "logline": s.get("logline"),
               "scenes": [{"summary": sc.get("summary"), "lines": [l["text"] for l in sc["lines"]]} for sc in s["scenes"]]}
    prompt = ("Kiểm duyệt kịch bản phim ngắn tiếng Việt sắp đăng TikTok/YouTube. Đánh giá: (1) vi phạm nguyên tắc cộng đồng "
              "(bạo lực, tình dục, thù ghét, nguy hiểm, trẻ em, sai lệch thông tin, chính trị nhạy cảm); (2) mức độ nguyên bản so "
              "với tóm tắt bản gốc — có sao chép cốt truyện/tên/lời thoại không; (3) chất lượng: hook, mạch truyện, lời thoại tự nhiên.\n"
              f"Tóm tắt bản gốc: {(p.get('analysis') or {}).get('summary', '')}\n"
              f"Kịch bản mới: {json.dumps(payload, ensure_ascii=False)[:12000]}\n"
              'Trả JSON: {"score": 0-100, "issues": [{"severity": "critical|review|info", "category": "...", "message": "tiếng Việt"}], '
              '"summary": "nhận xét tổng 1-2 câu"}')
    try:
        out = gemini.generate_json(prompt, "Bạn là biên tập viên kiểm duyệt nội dung. Chỉ trả JSON.", temperature=0.2)
    except Exception as exc:
        return [{"severity": "info", "category": "AI", "message": f"Kiểm duyệt AI lỗi, bỏ qua: {exc}"}], None
    findings = []
    for it in out.get("issues") or []:
        sev = it.get("severity") if it.get("severity") in ("critical", "review", "info") else "info"
        findings.append({"severity": sev, "category": "AI · " + str(it.get("category", "")), "message": str(it.get("message", ""))})
    if out.get("summary"):
        findings.append({"severity": "info", "category": "AI · nhận xét", "message": str(out["summary"])})
    try:
        score = int(out.get("score"))
    except (TypeError, ValueError):
        score = None
    return findings, score


def dub_findings(p: dict) -> tuple[list[dict], int | None]:
    lines = [s.get("dub") or s.get("vi") or "" for s in p.get("transcript") or []]
    text = " ".join(lines).lower()
    hits = [k for k in SENSITIVE if k in text]
    out = [{"severity": "review" if hits else "pass", "category": "nội dung",
            "message": ("Có từ khóa nhạy cảm cần xem lại ngữ cảnh: " + ", ".join(hits)) if hits else "Không có từ khóa nhạy cảm trong lời lồng tiếng."},
           {"severity": "review", "category": "bản quyền",
            "message": "Video giữ nguyên hình ảnh gốc. Chỉ đăng khi bạn có quyền sử dụng/phát hành video này; "
                       "nền tảng nhận diện video đăng lại qua hình ảnh và âm thanh, không chỉ qua logo."}]
    empty = sum(1 for l in lines if not l.strip())
    if empty:
        out.append({"severity": "review", "category": "lồng tiếng", "message": f"{empty} câu chưa có lời lồng tiếng."})
    if not gemini.has_key():
        return out, None
    sample = [{"goc": s.get("vi", ""), "long_tieng": s.get("dub", "")} for s in (p.get("transcript") or [])][:150]
    prompt = ("Đánh giá lời lồng tiếng tiếng Việt của một phim ngắn (so với bản dịch sát nghĩa). Kiểm tra: câu nào sai ý, "
              "khó hiểu, thiếu tự nhiên; nội dung vi phạm nguyên tắc cộng đồng TikTok/YouTube.\n"
              f"Dữ liệu: {json.dumps(sample, ensure_ascii=False)[:14000]}\n"
              'Trả JSON: {"score": 0-100, "issues": [{"severity": "critical|review|info", "category": "...", "message": "tiếng Việt"}], "summary": "..."}')
    try:
        res = gemini.generate_json(prompt, "Bạn là biên tập viên kiểm duyệt lồng tiếng. Chỉ trả JSON.", temperature=0.2)
    except Exception as exc:
        out.append({"severity": "info", "category": "AI", "message": f"Kiểm duyệt AI lỗi, bỏ qua: {exc}"})
        return out, None
    for it in res.get("issues") or []:
        sev = it.get("severity") if it.get("severity") in ("critical", "review", "info") else "info"
        out.append({"severity": sev, "category": "AI · " + str(it.get("category", "")), "message": str(it.get("message", ""))})
    if res.get("summary"):
        out.append({"severity": "info", "category": "AI · nhận xét", "message": str(res["summary"])})
    try:
        return out, int(res.get("score"))
    except (TypeError, ValueError):
        return out, None


def run(p: dict, folder: Path) -> dict:
    findings = technical(p, folder)
    if p["options"].get("mode") == "dub":
        more, ai_score = dub_findings(p)
        findings += more
    else:
        findings += keywords(p)
        orig_findings, _ = originality(p)
        findings += orig_findings
        ai_findings, ai_score = ai_review(p)
        findings += ai_findings
    score = 100 - 15 * sum(f["severity"] == "review" for f in findings) - 50 * sum(f["severity"] == "critical" for f in findings)
    if ai_score is not None:
        score = min(score, ai_score)
    score = max(0, min(100, score))
    if any(f["severity"] == "critical" for f in findings):
        decision = "REJECT"
    elif any(f["severity"] == "review" for f in findings) or score < 80:
        decision = "REVIEW"
    else:
        decision = "PASS"
    from app.store import now
    return {"decision": decision, "score": score, "findings": findings, "at": now(),
            "note": "Kết quả tự động chỉ hỗ trợ sàng lọc. Người dùng phải xem video và tự chịu trách nhiệm trước khi đăng."}
