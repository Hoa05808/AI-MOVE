from types import SimpleNamespace
from datetime import date, timedelta
from pathlib import Path
import tempfile
from app.core.security import rights_check

def project(workflow="licensed_dubbing", licenses=None):
    return SimpleNamespace(workflow_type=workflow, licenses=licenses or [])

def license(**kw):
    document = Path(tempfile.gettempdir()) / "mtv2_test_license.txt"
    document.write_text("test evidence")
    defaults=dict(id=1,verification_status="approved",commercial_use=True,translation_allowed=True,editing_allowed=True,voiceover_allowed=True,allowed_platforms="facebook,youtube",territories="Vietnam",document_path=str(document),start_date="",expiry_date="")
    defaults.update(kw)
    return SimpleNamespace(**defaults)

def test_no_license_blocked():
    assert rights_check(project())["allowed"] is False

def test_valid_license_allowed():
    assert rights_check(project(licenses=[license()]))["allowed"] is True

def test_platform_restricted():
    assert rights_check(project(licenses=[license()]), "tiktok")["allowed"] is False

def test_missing_voiceover_blocked():
    assert rights_check(project(licenses=[license(voiceover_allowed=False)]))["allowed"] is False

def test_expired_blocked():
    expiry=(date.today()-timedelta(days=1)).isoformat()
    assert rights_check(project(licenses=[license(expiry_date=expiry)]))["allowed"] is False

def test_original_routes_to_asset_review():
    result=rights_check(project("original_creation"))
    assert result["allowed"] is True and result["gate"] == "asset_review"
