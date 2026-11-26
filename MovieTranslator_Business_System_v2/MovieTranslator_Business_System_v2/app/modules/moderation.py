import json, re
from datetime import date
from app.core.security import rights_check

SENSITIVE_TERMS = ["tự sát", "tự tử", "hướng dẫn chế tạo bom", "xâm hại trẻ em"]

def moderate_project(project, platform: str | None = None):
    findings=[]; score=100
    gate = rights_check(project, platform)
    if project.workflow_type == "licensed_dubbing" and not gate["allowed"]:
        findings.append({"category":"rights", "severity":"critical", "message":gate["reason"]}); score=0
    elif project.workflow_type == "original_creation" and not getattr(project, "asset_rights_confirmed", False):
        findings.append({"category":"assets", "severity":"review", "message":"Cần người duyệt xác nhận quyền sử dụng từng ảnh, video, nhạc, font và giọng đọc."}); score -= 5
    else:
        findings.append({"category":"rights", "severity":"pass", "message":gate["reason"]})
    if not project.title.strip():
        findings.append({"category":"metadata", "severity":"warning", "message":"Thiếu tiêu đề."}); score -= 5
    if project.workflow_type == "original_creation" and not project.scripts:
        findings.append({"category":"script", "severity":"warning", "message":"Chưa có kịch bản."}); score -= 15
    # This is a simple keyword flag, not a definitive safety classifier.
    text = " ".join([project.description or ""] + [s.content for s in project.scripts])
    for term in SENSITIVE_TERMS:
        if term in text.lower():
            findings.append({"category":"safety", "severity":"review", "message":f"Cần người kiểm tra ngữ cảnh từ khóa: {term}"}); score -= 10
    score=max(0, min(100, score))
    critical=any(x["severity"]=="critical" for x in findings)
    review=any(x["severity"] in ("review", "warning") for x in findings)
    decision="REJECT" if critical else ("REVIEW" if review or score < 85 else "PASS")
    return {"score":score, "decision":decision, "findings":findings, "rights_gate":gate, "disclaimer":"Kết quả tự động chỉ hỗ trợ sàng lọc; không phải kết luận pháp lý hoặc bảo đảm đủ điều kiện kiếm tiền."}
