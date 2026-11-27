from pathlib import Path
import subprocess, shutil

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v"}

def ffmpeg_available():
    return shutil.which("ffmpeg") is not None

def probe_video(path: Path):
    if not shutil.which("ffprobe"):
        return {"ok": False, "error": "Không tìm thấy ffprobe"}
    p = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", str(path)], capture_output=True, text=True)
    if p.returncode:
        return {"ok": False, "error": p.stderr[-1000:]}
    import json
    return json.loads(p.stdout)

def extract_audio(video_path: Path, wav_path: Path):
    cmd = ["ffmpeg", "-y", "-i", str(video_path), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav_path)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0 or not wav_path.exists():
        raise RuntimeError("FFmpeg không tách được âm thanh: " + p.stderr[-1200:])

def burn_subtitles(video_path: Path, srt_path: Path, output_path: Path):
    # FFmpeg subtitles filter needs escaped path; use relative paths from working folder.
    sub = str(srt_path.resolve()).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")
    cmd = ["ffmpeg", "-y", "-i", str(video_path), "-vf", f"subtitles='{sub}'", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "copy", str(output_path)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("Không render được video: " + p.stderr[-1500:])

def make_slideshow(image_paths: list[Path], audio_path: Path | None, output_path: Path, seconds_per_image: float | None = None):
    if not image_paths:
        raise ValueError("Cần ít nhất một ảnh do bạn sở hữu hoặc được cấp quyền.")
    # Build concat manifest; image assets are user's own/cleared materials.
    manifest = output_path.parent / "slideshow.txt"
    if audio_path and audio_path.exists() and seconds_per_image is None:
        probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(audio_path)], capture_output=True, text=True)
        if probe.returncode != 0:
            raise RuntimeError("Không đọc được thời lượng audio để căn video.")
        seconds_per_image = max(1.0, float(probe.stdout.strip()) / len(image_paths))
    if seconds_per_image is None:
        seconds_per_image = 5
    lines = []
    for img in image_paths:
        lines += [f"file '{img.resolve().as_posix()}'", f"duration {seconds_per_image:.3f}"]
    lines += [f"file '{image_paths[-1].resolve().as_posix()}'"]
    manifest.write_text("\n".join(lines), encoding="utf-8")
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(manifest)]
    if audio_path and audio_path.exists():
        cmd += ["-i", str(audio_path), "-shortest"]
    cmd += ["-vf", "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p", "-r", "25", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23"]
    if audio_path and audio_path.exists(): cmd += ["-c:a", "aac", "-b:a", "160k"]
    else: cmd += ["-an"]
    cmd += [str(output_path)]
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0: raise RuntimeError("Lỗi tạo slideshow: " + p.stderr[-1500:])
    return output_path
