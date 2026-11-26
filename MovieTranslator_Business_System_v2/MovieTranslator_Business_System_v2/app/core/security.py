from datetime import date
from pathlib import Path
from app.database import Project, License

REQUIRED_LICENSE_FIELDS = ("commercial_use", "translation_allowed", "editing_allowed", "voiceover_allowed")

def rights_check(project: Project, platform: str | None = None):
    if project.workflow_type == "original_creation":
        # Original projects still require a human asset-rights check at moderation.
        return {"allowed": True, "reason": "Original workflow; verify every asset separately.", "gate": "asset_review"}
    licenses = [x for x in project.licenses if x.verification_status == "approved"]
    if not licenses:
        return {"allowed": False, "reason": "Chưa có giấy phép được người quản trị xác minh.", "gate": "rights"}
    today = date.today().isoformat()
    for lic in licenses:
        if lic.start_date and lic.start_date > today:
            continue
        if lic.expiry_date and lic.expiry_date < today:
            continue
        if not all(getattr(lic, field) for field in REQUIRED_LICENSE_FIELDS):
            continue
        if not getattr(lic, "document_path", "") or not Path(lic.document_path).exists():
            continue
        if not getattr(lic, "territories", "").strip():
            continue
        allowed = [x.strip().lower() for x in lic.allowed_platforms.split(",") if x.strip()]
        if not allowed:
            continue
        if platform and platform.lower() not in allowed:
            continue
        return {"allowed": True, "reason": "Có hồ sơ được xác minh và quyền cần thiết.", "gate": "passed", "license_id": getattr(lic, "id", None)}
    return {"allowed": False, "reason": "Giấy phép chưa đủ quyền, hết hạn hoặc không bao gồm nền tảng yêu cầu.", "gate": "rights"}
