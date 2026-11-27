from pathlib import Path
from datetime import datetime
import json, shutil, subprocess, uuid
from fastapi import FastAPI, Depends, HTTPException, UploadFile, File, Form
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session
from sqlalchemy import desc
from app.config import APP_NAME, DATA_DIR, MAX_UPLOAD_MB, PIPER_EXE, PIPER_VOICE
from app.database import init_db, get_db, SessionLocal, Project, Source, License, Script, Job, ModerationReport, Channel, Publication, AnalyticsDaily, AuditLog
from app.core.queue import submit
from app.core.ollama import ollama_status, generate
from app.core.security import rights_check
from app.modules.media import ffmpeg_available, extract_audio, burn_subtitles, make_slideshow, VIDEO_EXTS
from app.modules.ai_media import transcribe_chinese, translate_segments, write_srt, generate_original_script
from app.modules.moderation import moderate_project
from app.modules.story_studio import analyze_episode, create_original_series_brief, write_original_episode
from app.modules.production_pipeline import run_production_pipeline

app = FastAPI(title=APP_NAME, version="2.0.0", docs_url="/api/docs")
app.mount("/static", StaticFiles(directory=Path(__file__).resolve().parent / "static"), name="static")

@app.on_event("startup")
def startup():
    init_db()
    # Jobs left running during a crash are reset to failed so the user can retry safely.
    db=SessionLocal()
    try:
        for job in db.query(Job).filter(Job.status.in_(["queued","running"])).all():
            job.status="failed"; job.message="Ứng dụng đã dừng trước khi tác vụ hoàn tất. Vui lòng chạy lại."; job.error=job.message
        db.commit()
    finally: db.close()

@app.get("/", response_class=HTMLResponse)
def home():
    return (Path(__file__).resolve().parent / "static" / "index.html").read_text(encoding="utf-8")

def audit(db, project_id, action, detail=""):
    db.add(AuditLog(project_id=project_id, action=action, detail=detail)); db.commit()

def project_dir(project):
    p=DATA_DIR / "projects" / project.code
    p.mkdir(parents=True, exist_ok=True)
    return p

def project_out(project):
    return {"id":project.id,"code":project.code,"title":project.title,"workflow_type":project.workflow_type,"description":project.description,"status":project.status,"rights_status":project.rights_status,"final_human_approval":project.final_human_approval,"asset_rights_confirmed":project.asset_rights_confirmed,"created_at":project.created_at.isoformat()}

def job_out(j):
    return {"id":j.id,"project_id":j.project_id,"job_type":j.job_type,"status":j.status,"progress":j.progress,"message":j.message,"result_path":j.result_path,"error":j.error,"created_at":j.created_at.isoformat()}

@app.get("/api/health")
def health():
    return {"app":"ok","database":"ok","ffmpeg":ffmpeg_available(),"ollama":ollama_status(),"piper_configured":bool(PIPER_EXE and PIPER_VOICE),"data_dir":str(DATA_DIR)}

@app.get("/api/dashboard")
def dashboard(db: Session=Depends(get_db)):
    return {"projects":db.query(Project).count(),"processing":db.query(Job).filter(Job.status.in_(["queued","running"])).count(),"review":db.query(Project).filter(Project.status=="human_review").count(),"published":db.query(Publication).filter(Publication.status=="published").count(),"channels":db.query(Channel).count()}

@app.get("/api/projects")
def list_projects(db: Session=Depends(get_db)):
    return [project_out(x) for x in db.query(Project).order_by(desc(Project.created_at)).all()]

@app.post("/api/projects")
def create_project(payload: dict, db: Session=Depends(get_db)):
    title=(payload.get("title") or "").strip(); workflow=payload.get("workflow_type")
    if not title: raise HTTPException(400,"Vui lòng nhập tên dự án.")
    if workflow not in ("licensed_dubbing","original_creation"): raise HTTPException(400,"workflow_type không hợp lệ.")
    code="PRJ_"+datetime.now().strftime("%Y%m%d")+"_"+uuid.uuid4().hex[:6].upper()
    p=Project(code=code,title=title,workflow_type=workflow,description=payload.get("description", ""),status="draft")
    db.add(p); db.commit(); db.refresh(p); project_dir(p); audit(db,p.id,"project_created",workflow)
    return project_out(p)

@app.get("/api/projects/{pid}")
def get_project(pid:int, db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    return {**project_out(p),"sources":[{"id":s.id,"platform":s.platform,"url":s.url,"creator":s.creator,"notes":s.notes,"local_file":s.local_file} for s in p.sources],"licenses":[{"id":l.id,"owner_name":l.owner_name,"verification_status":l.verification_status,"commercial_use":l.commercial_use,"translation_allowed":l.translation_allowed,"editing_allowed":l.editing_allowed,"voiceover_allowed":l.voiceover_allowed,"allowed_platforms":l.allowed_platforms,"expiry_date":l.expiry_date,"has_document":bool(l.document_path)} for l in p.licenses],"scripts":[{"id":s.id,"version":s.version,"content":s.content} for s in p.scripts],"reports":[{"id":r.id,"score":r.score,"decision":r.decision,"findings":json.loads(r.findings_json or "[]")} for r in p.reports],"jobs":[job_out(j) for j in p.jobs]}

@app.post("/api/projects/{pid}/source")
def add_source(pid:int, payload:dict, db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    s=Source(project_id=pid,platform=payload.get("platform","douyin"),url=payload.get("url",""),creator=payload.get("creator",""),notes=payload.get("notes",""))
    db.add(s); db.commit(); db.refresh(s); audit(db,pid,"source_added",s.url)
    return {"id":s.id,"platform":s.platform,"url":s.url}

@app.post("/api/projects/{pid}/license")
async def add_license(pid:int, owner_name:str=Form(...), commercial_use:bool=Form(False), translation_allowed:bool=Form(False), editing_allowed:bool=Form(False), voiceover_allowed:bool=Form(False), allowed_platforms:str=Form(""), territories:str=Form(""), start_date:str=Form(""), expiry_date:str=Form(""), file:UploadFile|None=File(None), db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    doc=""
    if file and file.filename:
        suffix=Path(file.filename).suffix.lower()
        if suffix not in {".pdf",".png",".jpg",".jpeg",".docx"}: raise HTTPException(400,"Chỉ nhận PDF, PNG, JPG hoặc DOCX.")
        folder=DATA_DIR/"license_documents"; folder.mkdir(parents=True,exist_ok=True)
        dest=folder/f"{p.code}_{uuid.uuid4().hex[:8]}{suffix}"
        dest.write_bytes(await file.read()); doc=str(dest)
    lic=License(project_id=pid,owner_name=owner_name,document_path=doc,commercial_use=commercial_use,translation_allowed=translation_allowed,editing_allowed=editing_allowed,voiceover_allowed=voiceover_allowed,allowed_platforms=allowed_platforms,territories=territories,start_date=start_date,expiry_date=expiry_date,verification_status="pending")
    db.add(lic); db.commit(); db.refresh(lic); p.rights_status="pending_review"; db.commit(); audit(db,pid,"license_submitted",f"license_id={lic.id}")
    return {"id":lic.id,"verification_status":lic.verification_status,"message":"Hồ sơ đã lưu. Người quản trị cần kiểm tra giấy tờ và xác minh quyền trước khi duyệt."}

@app.get("/api/licenses/{lid}/document")
def download_license_document(lid:int,db:Session=Depends(get_db)):
    lic=db.get(License,lid)
    if not lic or not lic.document_path or not Path(lic.document_path).exists(): raise HTTPException(404,"Không tìm thấy file giấy phép")
    return FileResponse(lic.document_path,filename=Path(lic.document_path).name)

@app.post("/api/licenses/{lid}/verify")
def verify_license(lid:int,payload:dict,db:Session=Depends(get_db)):
    lic=db.get(License,lid)
    if not lic: raise HTTPException(404,"Không tìm thấy giấy phép")
    decision=payload.get("decision")
    if decision == "approved" and (not lic.document_path or not Path(lic.document_path).exists()):
        raise HTTPException(400,"Đính kèm văn bản/giấy tờ quyền sử dụng trước khi xác minh hợp lệ.")
    if decision not in ("approved","rejected"): raise HTTPException(400,"decision phải là approved hoặc rejected")
    lic.verification_status=decision; lic.reviewer_notes=payload.get("notes","")
    p=db.get(Project,lic.project_id); p.rights_status="approved" if decision=="approved" else "rejected"
    db.commit(); audit(db,p.id,"license_verified",decision)
    return {"ok":True,"verification_status":decision}

@app.post("/api/projects/{pid}/upload-source")
async def upload_source(pid:int,file:UploadFile=File(...),db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    suffix=Path(file.filename or "").suffix.lower()
    if suffix not in VIDEO_EXTS: raise HTTPException(400,"Định dạng video không hỗ trợ.")
    folder=project_dir(p)/"source"; folder.mkdir(exist_ok=True)
    dest=folder/("source"+suffix)
    max_bytes=MAX_UPLOAD_MB*1024*1024; size=0
    with dest.open("wb") as out:
        while chunk:=await file.read(1024*1024):
            size+=len(chunk)
            if size>max_bytes: dest.unlink(missing_ok=True); raise HTTPException(413,f"File vượt quá {MAX_UPLOAD_MB} MB.")
            out.write(chunk)
    s=Source(project_id=pid,platform="uploaded_file",local_file=str(dest),notes=f"Tên file gốc: {file.filename}")
    db.add(s); db.commit(); audit(db,pid,"source_file_uploaded",str(dest))
    return {"ok":True,"path":str(dest),"source_id":s.id}

def update_job(job_id, status=None, progress=None, message=None, result_path=None, error=None):
    db=SessionLocal()
    try:
        j=db.get(Job,job_id)
        if not j:return
        if status is not None:j.status=status
        if progress is not None:j.progress=progress
        if message is not None:j.message=message
        if result_path is not None:j.result_path=result_path
        if error is not None:j.error=error
        db.commit()
    finally:db.close()

def licensed_process(job_id, pid, source_path):
    wav = None
    try:
        update_job(job_id,"running",3,"Kiểm tra quyền sử dụng...")
        db=SessionLocal(); p=db.get(Project,pid); gate=rights_check(p)
        db.close()
        if not gate["allowed"]: raise RuntimeError("Rights Gate: "+gate["reason"])
        if not ffmpeg_available(): raise RuntimeError("Chưa cài FFmpeg và chưa thêm vào PATH.")
        folder=Path(source_path).parent; wav=folder/"audio_16k.wav"
        update_job(job_id,progress=10,message="Đang tách âm thanh bằng FFmpeg..."); extract_audio(Path(source_path),wav)
        update_job(job_id,progress=25,message="Đang nhận dạng tiếng Trung bằng Whisper..."); rows,lang=transcribe_chinese(wav)
        if not rows: raise RuntimeError("Không nhận dạng được lời thoại.")
        update_job(job_id,progress=55,message=f"Đã nhận dạng {len(rows)} đoạn; đang dịch..."); rows=translate_segments(rows)
        srt=folder/"subtitle_vi.srt"; write_srt(rows,srt)
        (folder/"transcript.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf-8")
        (folder/"transcript_vi.txt").write_text("\n".join(x["vi"] for x in rows),encoding="utf-8-sig")
        update_job(job_id,"completed",100,f"Hoàn thành {len(rows)} đoạn; ngôn ngữ nhận dạng: {lang}.",str(srt))
    except Exception as exc:
        update_job(job_id,"failed",100,"Xử lý thất bại.",error=str(exc))
    finally:
        try:
            if wav: wav.unlink(missing_ok=True)
        except Exception: pass

@app.post("/api/projects/{pid}/transcribe-translate")
def start_transcription(pid:int,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="licensed_dubbing": raise HTTPException(400,"Chỉ Pipeline A mới dùng nhận dạng và dịch video nguồn.")
    gate=rights_check(p)
    if not gate["allowed"]: raise HTTPException(403,gate["reason"])
    src=next((s.local_file for s in reversed(p.sources) if s.local_file and Path(s.local_file).exists()),None)
    if not src: raise HTTPException(400,"Hãy tải file video vào dự án trước.")
    j=Job(project_id=pid,job_type="transcribe_translate",status="queued",message="Đang chờ worker")
    db.add(j); db.commit(); db.refresh(j); audit(db,pid,"transcription_queued",f"job={j.id}")
    submit(licensed_process,j.id,pid,src)
    return job_out(j)

@app.get("/api/projects/{pid}/subtitle")
def get_subtitle(pid:int,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    f=project_dir(p)/"source"/"subtitle_vi.srt"
    if not f.exists(): raise HTTPException(404,"Chưa có phụ đề SRT")
    return {"content":f.read_text(encoding="utf-8-sig")}

@app.put("/api/projects/{pid}/subtitle")
def update_subtitle(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="licensed_dubbing" or not rights_check(p)["allowed"]:
        raise HTTPException(403,"Chỉ sửa phụ đề dự án đã qua Rights Gate.")
    content=(payload.get("content") or "").strip()
    if not content or "-->" not in content: raise HTTPException(400,"Nội dung SRT không hợp lệ hoặc thiếu timestamp.")
    f=project_dir(p)/"source"/"subtitle_vi.srt";f.parent.mkdir(exist_ok=True)
    f.write_text(content,encoding="utf-8-sig")
    audit(db,pid,"subtitle_updated","Manual SRT edit")
    return {"ok":True,"path":str(f)}

@app.post("/api/projects/{pid}/generate-script")
def script_generate(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation": raise HTTPException(400,"Chỉ Pipeline B tạo kịch bản mới.")
    topic=(payload.get("topic") or p.description or p.title).strip()
    style=payload.get("style","kể chuyện hấp dẫn"); minutes=int(payload.get("duration_minutes",3)); extra=payload.get("extra","")
    try: content=generate_original_script(topic,style,max(1,min(minutes,30)),extra)
    except Exception as exc: raise HTTPException(503,f"Không tạo được kịch bản. Kiểm tra Ollama/model. Chi tiết: {exc}")
    version=(db.query(Script).filter_by(project_id=pid).count()+1)
    s=Script(project_id=pid,version=version,content=content); db.add(s); p.status="processing"; db.commit(); db.refresh(s); audit(db,pid,"script_generated",f"version={version}")
    return {"id":s.id,"version":s.version,"content":s.content}

@app.post("/api/projects/{pid}/scripts")
def save_script(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    content=(payload.get("content") or "").strip()
    if not content: raise HTTPException(400,"Kịch bản trống")
    s=Script(project_id=pid,version=db.query(Script).filter_by(project_id=pid).count()+1,content=content)
    db.add(s); db.commit(); db.refresh(s); audit(db,pid,"script_saved",f"version={s.version}")
    return {"id":s.id,"version":s.version}


@app.post("/api/projects/{pid}/tts")
def generate_tts(pid:int, payload:dict|None=None, db:Session=Depends(get_db)):
    from app.config import PIPER_EXE, PIPER_VOICE
    import os
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type=="licensed_dubbing" and not rights_check(p)["allowed"]:
        raise HTTPException(403,"Rights Gate chưa đạt.")
    if not PIPER_EXE or not PIPER_VOICE or not Path(PIPER_EXE).exists() or not Path(PIPER_VOICE).exists():
        raise HTTPException(503,"Chưa cấu hình Piper TTS. Xem docs/USER_GUIDE_VI.md để cài giọng tiếng Việt local.")
    folder=project_dir(p)
    text=(payload or {}).get("text","").strip()
    if not text and p.workflow_type=="licensed_dubbing":
        txt=folder/"source"/"transcript_vi.txt"
        if txt.exists(): text=txt.read_text(encoding="utf-8-sig")
    if not text and p.scripts: text=p.scripts[-1].content
    if not text: raise HTTPException(400,"Chưa có văn bản để tạo giọng đọc.")
    out=folder/"audio"/"voice_vi.wav";out.parent.mkdir(exist_ok=True)
    try:
        proc=subprocess.run([PIPER_EXE,"--model",PIPER_VOICE,"--output_file",str(out)],input=text,text=True,capture_output=True,timeout=900)
        if proc.returncode!=0: raise RuntimeError(proc.stderr[-1200:])
    except Exception as exc: raise HTTPException(500,f"Piper TTS lỗi: {exc}")
    audit(db,pid,"tts_generated",str(out))
    return {"ok":True,"path":str(out),"download_url":f"/api/projects/{pid}/files/voice"}

@app.get("/api/projects/{pid}/files/voice")
def download_voice(pid:int,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    f=project_dir(p)/"audio"/"voice_vi.wav"
    if not f.exists(): raise HTTPException(404,"Chưa có file giọng đọc")
    return FileResponse(f,filename="voice_vi.wav")

@app.post("/api/projects/{pid}/asset-rights")
def confirm_asset_rights(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation": raise HTTPException(400,"Chỉ áp dụng cho Pipeline B.")
    if payload.get("confirmed") is not True: raise HTTPException(400,"Cần confirmed=true để ghi nhận xác nhận.")
    p.asset_rights_confirmed=True; db.commit(); audit(db,pid,"asset_rights_confirmed",payload.get("notes","User confirmed rights for all assets"))
    return {"ok":True,"asset_rights_confirmed":True}

@app.post("/api/projects/{pid}/moderate")
def moderate(pid:int,payload:dict|None=None,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    result=moderate_project(p,(payload or {}).get("platform"))
    report=ModerationReport(project_id=pid,score=result["score"],decision=result["decision"],findings_json=json.dumps(result["findings"],ensure_ascii=False))
    db.add(report); p.status="human_review" if result["decision"] in ("PASS","REVIEW") else "rejected"; db.commit(); db.refresh(report); audit(db,pid,"moderation_completed",result["decision"])
    result["report_id"]=report.id
    return result

@app.post("/api/projects/{pid}/approve")
def approve_project(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if payload.get("approved") is not True: raise HTTPException(400,"Chỉ chấp nhận approved=true; dùng endpoint reject nếu từ chối.")
    if not p.reports: raise HTTPException(403,"Phải chạy kiểm duyệt trước.")
    latest=p.reports[-1]
    if latest.decision=="REJECT": raise HTTPException(403,"Báo cáo kiểm duyệt REJECT. Không thể duyệt.")
    if p.workflow_type=="licensed_dubbing" and not rights_check(p)["allowed"]: raise HTTPException(403,"Rights Gate chưa đạt.")
    if p.workflow_type=="original_creation" and not p.asset_rights_confirmed: raise HTTPException(403,"Pipeline B cần xác nhận quyền sử dụng mọi tài sản trước khi duyệt cuối.")
    p.final_human_approval=True; p.status="approved"; db.commit(); audit(db,pid,"human_approved",payload.get("notes",""))
    return {"ok":True,"status":p.status}

@app.post("/api/projects/{pid}/reject")
def reject_project(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    p.final_human_approval=False;p.status="rejected";db.commit();audit(db,pid,"human_rejected",payload.get("reason",""))
    return {"ok":True,"status":"rejected"}

@app.post("/api/projects/{pid}/render-licensed")
def render_licensed(pid:int,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="licensed_dubbing" or not p.final_human_approval: raise HTTPException(403,"Chỉ render xuất bản sau khi Pipeline A được duyệt cuối.")
    if not rights_check(p)["allowed"]: raise HTTPException(403,"Rights Gate chưa đạt.")
    folder=project_dir(p); src=next((s.local_file for s in reversed(p.sources) if s.local_file and Path(s.local_file).exists()),None)
    srt=folder/"source"/"subtitle_vi.srt"
    if not src or not srt.exists(): raise HTTPException(400,"Thiếu video nguồn hoặc subtitle_vi.srt.")
    out=folder/"render"/"video_vi_subtitled.mp4";out.parent.mkdir(exist_ok=True)
    j=Job(project_id=pid,job_type="render_licensed",status="queued",message="Đang chờ render");db.add(j);db.commit();db.refresh(j)
    def work():
        try:
            update_job(j.id,"running",10,"Đang render phụ đề...");burn_subtitles(Path(src),srt,out);update_job(j.id,"completed",100,"Render hoàn tất.",str(out))
        except Exception as e:update_job(j.id,"failed",100,"Render thất bại.",error=str(e))
    submit(work);return job_out(j)

@app.post("/api/projects/{pid}/assets")
async def upload_asset(pid:int,file:UploadFile=File(...),db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation": raise HTTPException(400,"Asset upload cho Pipeline B.")
    suffix=Path(file.filename or "").suffix.lower()
    if suffix not in {".png",".jpg",".jpeg",".webp",".wav",".mp3",".m4a"}: raise HTTPException(400,"Chỉ nhận ảnh hoặc âm thanh.")
    folder=project_dir(p)/"assets";folder.mkdir(exist_ok=True)
    dest=folder/f"{uuid.uuid4().hex[:8]}{suffix}";size=0;max_bytes=MAX_UPLOAD_MB*1024*1024
    with dest.open("wb") as out:
        while chunk:=await file.read(1024*1024):
            size+=len(chunk)
            if size>max_bytes:
                dest.unlink(missing_ok=True);raise HTTPException(413,f"File vượt quá {MAX_UPLOAD_MB} MB.")
            out.write(chunk)
    p.asset_rights_confirmed=False
    p.final_human_approval=False
    if p.status=="approved": p.status="draft"
    audit(db,pid,"asset_uploaded",str(dest));return {"ok":True,"path":str(dest),"filename":dest.name}

@app.post("/api/projects/{pid}/production/start")
def start_production_pipeline(pid:int,payload:dict|None=None,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation": raise HTTPException(400,"Quy trình sáng tác chỉ dùng trong Pipeline B.")
    references=[s.local_file for s in sorted(p.sources,key=lambda row:row.id) if s.platform=="reference_video" and s.local_file and Path(s.local_file).exists()]
    if not references: raise HTTPException(400,"Tải video tham khảo lên Studio trước.")
    assets=project_dir(p)/"assets"
    if not any(x.suffix.lower() in {".png",".jpg",".jpeg",".webp"} for x in assets.glob("*")):
        raise HTTPException(400,"Tải ảnh bối cảnh Việt Nam bạn có quyền sử dụng lên mục Tài sản Pipeline B trước.")
    if not ffmpeg_available() or not shutil.which("ffprobe"):
        raise HTTPException(503,"Cần cài FFmpeg và ffprobe, thêm cả hai vào PATH.")
    if not PIPER_EXE or not PIPER_VOICE or not Path(PIPER_EXE).exists() or not Path(PIPER_VOICE).exists():
        raise HTTPException(503,"Cần cấu hình Piper và model giọng Việt trước khi chạy lồng tiếng.")
    active=db.query(Job).filter(Job.project_id==pid,Job.job_type=="series_production",Job.status.in_(["queued","running"])).first()
    if active: raise HTTPException(409,"Quy trình đang chạy; hãy chờ tác vụ hiện tại hoàn tất.")
    data=payload or {}
    folder=project_dir(p)/"production"
    state=folder/"pipeline_status.json"
    initial={"status":"queued","current_stage":0,"message":"Đang chờ 5 agent","stages":[{"name":f"Agent {i} · {name}","status":"queued","message":"Chờ"} for i,name in enumerate(["Phân tích tham khảo","Sáng tác kịch bản nguyên bản","Đạo diễn phân cảnh","Lồng tiếng và dựng video nháp","Kiểm duyệt nội dung"],1)]}
    folder.mkdir(parents=True,exist_ok=True);state.write_text(json.dumps(initial,ensure_ascii=False,indent=2),encoding="utf-8")
    job=Job(project_id=pid,job_type="series_production",status="queued",message="Đang chờ 5 agent chạy lần lượt")
    p.final_human_approval=False;p.status="processing"
    db.add(job);db.commit();db.refresh(job)
    episode_number=max(1,min(int(data.get("episode_number",1)),100))
    brief_path=project_dir(p)/"inspiration"/"series_brief_vi.md"
    args=(p.id,job.id,references,folder,brief_path if brief_path.exists() else None,PIPER_EXE,PIPER_VOICE,update_job,(data.get("setting") or "Các địa điểm đẹp tại Việt Nam").strip(),(data.get("direction") or "").strip(),episode_number)
    submit(run_production_pipeline,*args)
    audit(db,pid,"series_production_queued",f"job={job.id}; references={len(references)}")
    return job_out(job)

@app.get("/api/jobs/{jid}/pipeline")
def get_pipeline_state(jid:int,db:Session=Depends(get_db)):
    job=db.get(Job,jid)
    if not job: raise HTTPException(404,"Không tìm thấy job")
    p=db.get(Project,job.project_id)
    state=project_dir(p)/"production"/"pipeline_status.json"
    if not state.exists(): raise HTTPException(404,"Không có trạng thái pipeline")
    result=json.loads(state.read_text(encoding="utf-8"))
    if job.status in ("failed","completed") and result.get("status") in ("queued","running"):
        result["status"]=job.status;result["message"]=job.message
        for stage in result.get("stages",[]):
            if stage.get("status")=="running": stage["status"]="failed";stage["message"]=job.message
    return result

@app.get("/api/jobs/{jid}/preview")
def preview_job_video(jid:int,db:Session=Depends(get_db)):
    job=db.get(Job,jid)
    if not job or not job.result_path or not Path(job.result_path).exists(): raise HTTPException(404,"Video xem trước chưa sẵn sàng")
    return FileResponse(job.result_path,media_type="video/mp4",filename=Path(job.result_path).name,content_disposition_type="inline")

@app.post("/api/projects/{pid}/inspiration/videos")
async def upload_inspiration_videos(pid:int, files:list[UploadFile]=File(...), db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation": raise HTTPException(400,"Video tham khảo chỉ dùng trong Pipeline B.")
    if not files or len(files)>20: raise HTTPException(400,"Hãy chọn từ 1 đến 20 tập video.")
    suffixes=[Path(file.filename or "").suffix.lower() for file in files]
    if any(suffix not in VIDEO_EXTS for suffix in suffixes): raise HTTPException(400,"Có tệp không phải định dạng video được hỗ trợ.")
    old_sources=[s for s in p.sources if s.platform=="reference_video"]
    old_paths=[Path(s.local_file) for s in old_sources if s.local_file]
    folder=project_dir(p)/"references"; folder.mkdir(exist_ok=True)
    saved=[]
    for index,(file,suffix) in enumerate(zip(files,suffixes),1):
        dest=folder/f"episode_{index:02d}_{uuid.uuid4().hex[:8]}{suffix}"
        size=0; max_bytes=MAX_UPLOAD_MB*1024*1024
        try:
            with dest.open("wb") as out:
                while chunk:=await file.read(1024*1024):
                    size+=len(chunk)
                    if size>max_bytes: raise HTTPException(413,f"Mỗi video tối đa {MAX_UPLOAD_MB} MB.")
                    out.write(chunk)
        except Exception:
            dest.unlink(missing_ok=True)
            for item in saved: item.unlink(missing_ok=True)
            raise
        saved.append(dest)
        db.add(Source(project_id=pid,platform="reference_video",local_file=str(dest),notes=f"Tập tham khảo {index}: {Path(file.filename or dest.name).name}"))
    for source in old_sources: db.delete(source)
    db.commit(); audit(db,pid,"inspiration_videos_uploaded",f"episodes={len(saved)}")
    for old_path in old_paths:
        if old_path.parent.resolve()==folder.resolve(): old_path.unlink(missing_ok=True)
    return {"ok":True,"episodes":len(saved),"message":"Đã lưu video tham khảo. Bước kế tiếp sẽ chỉ phân tích mô-típ và nhịp kể."}

@app.post("/api/projects/{pid}/inspiration/analyze")
def analyze_inspiration(pid:int, payload:dict|None=None, db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation": raise HTTPException(400,"Phân tích tham khảo chỉ dùng trong Pipeline B.")
    sources=[s.local_file for s in sorted(p.sources,key=lambda row:row.id) if s.platform=="reference_video" and s.local_file and Path(s.local_file).exists()]
    if not sources: raise HTTPException(400,"Tải ít nhất một video tham khảo lên trước.")
    if not ffmpeg_available(): raise HTTPException(503,"Cần cài FFmpeg và thêm vào PATH.")
    j=Job(project_id=pid,job_type="inspiration_analysis",status="queued",message=f"Đang chờ phân tích {len(sources)} tập")
    db.add(j); db.commit(); db.refresh(j); jid=j.id
    preferences=payload or {}
    setting=(preferences.get("setting") or "Các địa điểm đẹp tại Việt Nam").strip()
    direction=(preferences.get("direction") or "").strip()
    def work():
        dbw=SessionLocal()
        try:
            folder=project_dir(dbw.get(Project,pid)) / "inspiration"
            folder.mkdir(exist_ok=True)
            notes=[]
            for index,source in enumerate(sources,1):
                update_job(jid,"running",int((index-1)/len(sources)*90),f"Đang phân tích tập {index}/{len(sources)}...")
                notes.append(analyze_episode(Path(source),folder,index))
            brief=create_original_series_brief(notes,setting,direction)
            result=folder/"series_brief_vi.md"; result.write_text(brief,encoding="utf-8")
            update_job(jid,"completed",100,"Đã tạo hồ sơ series nguyên bản; hãy đọc và duyệt trước khi viết tập.",str(result))
            db2=SessionLocal()
            try: audit(db2,pid,"inspiration_analysis_completed",f"job={jid}; episodes={len(sources)}")
            finally: db2.close()
        except Exception as exc:
            update_job(jid,"failed",100,"Phân tích tham khảo thất bại.",error=str(exc))
        finally: dbw.close()
    submit(work)
    return job_out(j)

@app.get("/api/projects/{pid}/inspiration/brief")
def get_inspiration_brief(pid:int):
    db=SessionLocal()
    try:
        p=db.get(Project,pid)
        if not p: raise HTTPException(404,"Không tìm thấy dự án")
        f=project_dir(p)/"inspiration"/"series_brief_vi.md"
        if not f.exists(): raise HTTPException(404,"Chưa có hồ sơ series. Chạy phân tích video trước.")
        return {"content":f.read_text(encoding="utf-8")}
    finally: db.close()

@app.put("/api/projects/{pid}/inspiration/brief")
def save_inspiration_brief(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation": raise HTTPException(400,"Chỉ Pipeline B lưu hồ sơ sáng tác.")
    content=(payload.get("content") or "").strip()
    if not content: raise HTTPException(400,"Hồ sơ series đang trống.")
    folder=project_dir(p)/"inspiration";folder.mkdir(exist_ok=True)
    (folder/"series_brief_vi.md").write_text(content,encoding="utf-8")
    audit(db,pid,"inspiration_brief_edited","User saved edited original series brief")
    return {"ok":True,"message":"Đã lưu hồ sơ series đã biên tập."}

@app.post("/api/projects/{pid}/inspiration/episode")
def create_inspired_episode(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation": raise HTTPException(400,"Chỉ Pipeline B tạo tập nguyên bản.")
    number=max(1,min(int(payload.get("episode_number",1)),100))
    brief_path=project_dir(p)/"inspiration"/"series_brief_vi.md"
    if not brief_path.exists(): raise HTTPException(400,"Hãy phân tích video và tạo hồ sơ series trước.")
    j=Job(project_id=pid,job_type="original_episode_script",status="queued",message=f"Đang chờ viết tập {number}")
    db.add(j); db.commit(); db.refresh(j); jid=j.id
    def work():
        try:
            update_job(jid,"running",20,f"Đang viết tập {number}...")
            content=write_original_episode(brief_path.read_text(encoding="utf-8"),number,(payload.get("direction") or "").strip())
            db2=SessionLocal()
            try:
                p2=db2.get(Project,pid)
                script=Script(project_id=pid,version=db2.query(Script).filter_by(project_id=pid).count()+1,content=content)
                db2.add(script); db2.commit(); db2.refresh(script)
                result=project_dir(p2)/"inspiration"/f"episode_{number:02d}_script_vi.md"
                result.write_text(content,encoding="utf-8")
                audit(db2,pid,"original_episode_script_created",f"episode={number}")
                update_job(jid,"completed",100,f"Đã viết xong tập {number}; hãy biên tập và duyệt.",str(result))
            finally: db2.close()
        except Exception as exc:
            update_job(jid,"failed",100,"Tạo kịch bản thất bại.",error=str(exc))
    submit(work)
    return job_out(j)

@app.post("/api/projects/{pid}/render-original")
def render_original(pid:int,payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,pid)
    if not p: raise HTTPException(404,"Không tìm thấy dự án")
    if p.workflow_type!="original_creation" or not p.final_human_approval: raise HTTPException(403,"Cần kiểm duyệt và duyệt cuối trước khi render.")
    # Require a human asset-rights confirmation in request and store it in audit log.
    if payload.get("assets_rights_confirmed") is not True or not p.asset_rights_confirmed: raise HTTPException(403,"Cần xác nhận quyền sử dụng mọi ảnh, âm thanh, font và tài sản đầu vào trong Rights Manager.")
    folder=project_dir(p)/"assets";images=sorted([x for x in folder.glob("*") if x.suffix.lower() in {".png",".jpg",".jpeg",".webp"}])
    audio=next(iter([x for x in folder.glob("*") if x.suffix.lower() in {".wav",".mp3",".m4a"}]),None)
    if not images: raise HTTPException(400,"Hãy tải lên ít nhất một ảnh hợp lệ.")
    out=project_dir(p)/"render"/"original_slideshow.mp4";out.parent.mkdir(exist_ok=True)
    j=Job(project_id=pid,job_type="render_original",status="queued",message="Đang chờ render");db.add(j);db.commit();db.refresh(j)
    def work():
        try:update_job(j.id,"running",10,"Đang dựng slideshow...");make_slideshow(images,audio,out);update_job(j.id,"completed",100,"Video mới đã dựng xong.",str(out))
        except Exception as e:update_job(j.id,"failed",100,"Render thất bại.",error=str(e))
    submit(work);audit(db,pid,"original_assets_rights_confirmed","User confirmed assets rights");return job_out(j)

@app.get("/api/jobs")
def list_jobs(db:Session=Depends(get_db)):
    return [job_out(j) for j in db.query(Job).order_by(desc(Job.created_at)).limit(100).all()]
@app.get("/api/jobs/{jid}")
def get_job(jid:int,db:Session=Depends(get_db)):
    j=db.get(Job,jid)
    if not j:raise HTTPException(404,"Không tìm thấy job")
    return job_out(j)
@app.get("/api/jobs/{jid}/download")
def download_job(jid:int,db:Session=Depends(get_db)):
    j=db.get(Job,jid)
    if not j or not j.result_path or not Path(j.result_path).exists():raise HTTPException(404,"Chưa có file kết quả")
    return FileResponse(j.result_path,filename=Path(j.result_path).name)

@app.get("/api/channels")
def channels(db:Session=Depends(get_db)):
    return [{"id":c.id,"name":c.name,"platform":c.platform,"niche":c.niche,"status":c.status} for c in db.query(Channel).all()]
@app.post("/api/publications")
def add_publication(payload:dict,db:Session=Depends(get_db)):
    p=db.get(Project,int(payload.get("project_id",0)));c=db.get(Channel,int(payload.get("channel_id",0)))
    if not p or not c:raise HTTPException(404,"Không tìm thấy dự án hoặc kênh")
    if p.status!="approved" or not p.final_human_approval:raise HTTPException(403,"Dự án chưa được duyệt cuối.")
    if p.workflow_type=="licensed_dubbing" and not rights_check(p,c.platform)["allowed"]:raise HTTPException(403,"Giấy phép không bao gồm nền tảng này.")
    if p.workflow_type=="original_creation" and not p.asset_rights_confirmed:raise HTTPException(403,"Chưa xác nhận quyền sử dụng các tài sản Pipeline B.")
    pub=Publication(project_id=p.id,channel_id=c.id,status="planned",notes=payload.get("notes",""));db.add(pub);db.commit();db.refresh(pub);audit(db,p.id,"publication_planned",f"channel={c.name}")
    return {"id":pub.id,"status":pub.status,"message":"Đã tạo lịch đăng. Phiên bản này chưa tự động đăng; hãy đăng thủ công qua nền tảng hoặc tích hợp API chính thức sau."}
@app.get("/api/publications")
def publications(db:Session=Depends(get_db)):
    rows=db.query(Publication).order_by(desc(Publication.id)).all()
    return [{"id":x.id,"project_id":x.project_id,"channel_id":x.channel_id,"status":x.status,"post_url":x.post_url,"notes":x.notes} for x in rows]
@app.post("/api/analytics")
def add_analytics(payload:dict,db:Session=Depends(get_db)):
    pub=db.get(Publication,int(payload.get("publication_id",0)))
    if not pub:raise HTTPException(404,"Không tìm thấy publication")
    a=AnalyticsDaily(publication_id=pub.id,metric_date=payload.get("metric_date",date_today()),views=int(payload.get("views",0)),watch_seconds=float(payload.get("watch_seconds",0)),likes=int(payload.get("likes",0)),comments=int(payload.get("comments",0)),shares=int(payload.get("shares",0)),followers_gained=int(payload.get("followers_gained",0)),revenue_vnd=float(payload.get("revenue_vnd",0)))
    db.add(a);db.commit();return {"ok":True,"id":a.id}
@app.get("/api/analytics/summary")
def analytics_summary(db:Session=Depends(get_db)):
    rows=db.query(AnalyticsDaily).all()
    return {"views":sum(x.views for x in rows),"watch_seconds":sum(x.watch_seconds for x in rows),"followers_gained":sum(x.followers_gained for x in rows),"revenue_vnd":sum(x.revenue_vnd for x in rows),"records":len(rows)}

def date_today():return datetime.now().date().isoformat()
