"""FFmpeg helpers. Commands run with cwd set to the working folder so Windows paths never need escaping."""
import shutil
import subprocess
from pathlib import Path

VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".flv"}
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg"}
FPS = 25
SAMPLE_RATE = 44100


def available() -> bool:
    return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))


def run(cmd: list[str], cwd: Path | None = None, timeout: int = 7200):
    """Runs a tool and registers it with the job system so the Stop button can kill it mid-way."""
    from app import jobs
    proc = subprocess.Popen(cmd, cwd=str(cwd) if cwd else None, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, encoding="utf-8", errors="replace")
    jobs.register_proc(proc)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise RuntimeError(f"{Path(cmd[0]).name} chạy quá lâu, đã dừng.")
    finally:
        jobs.unregister_proc(proc)
    jobs.check()  # killed by the Stop button → report as a stop, not as an error
    if proc.returncode != 0:
        raise RuntimeError(f"Lỗi khi chạy {Path(cmd[0]).name}: {(err or '')[-1500:]}")
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def duration(path: Path) -> float:
    p = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)])
    return float(p.stdout.strip())


def has_audio(path: Path) -> bool:
    p = run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", str(path)])
    return bool(p.stdout.strip())


def video_size(path: Path) -> tuple[int, int]:
    p = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0:s=x", str(path)])
    w, h = p.stdout.strip().split("x")[:2]
    return int(w), int(h)


def prepare_for_upload(src: Path, dst: Path):
    """Small low-res copy for Gemini (it samples ~1 fps anyway); speeds up the upload a lot."""
    run(["ffmpeg", "-y", "-i", str(src),
         "-vf", "scale='if(gt(iw,ih),-2,480)':'if(gt(iw,ih),480,-2)'", "-r", "8",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "32",
         "-c:a", "aac", "-b:a", "64k", "-ac", "1", str(dst)])


def to_wav(src: Path, dst: Path):
    run(["ffmpeg", "-y", "-i", str(src), "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(dst)])


def silence(dst: Path, seconds: float):
    run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=mono", "-t", f"{seconds:.3f}",
         "-c:a", "pcm_s16le", str(dst)])


def concat_files(files: list[Path], dst: Path, folder: Path, copy=True):
    """Concat demuxer; every file must live in `folder` and share codec parameters."""
    listing = folder / f"{dst.stem}_list.txt"
    listing.write_text("".join(f"file '{f.name}'\n" for f in files), encoding="utf-8")
    cmd = ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", listing.name]
    cmd += ["-c", "copy"] if copy else []
    run(cmd + [dst.name], cwd=folder)
    listing.unlink(missing_ok=True)


def _motion(index: int, frames: int, w: int, h: int) -> str:
    """Slow Ken Burns move; alternates between zoom-in, zoom-out, pan right, pan left."""
    kind = index % 4
    if kind == 0:
        z, x, y = "min(1.0+0.12*on/{f},1.12)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif kind == 1:
        z, x, y = "max(1.12-0.12*on/{f},1.0)", "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    elif kind == 2:
        z, x, y = "1.12", "(iw-iw/zoom)*on/{f}", "ih/2-(ih/zoom/2)"
    else:
        z, x, y = "1.12", "(iw-iw/zoom)*(1-on/{f})", "ih/2-(ih/zoom/2)"
    z, x = z.format(f=frames), x.format(f=frames)
    # Drop the bottom 7% first: free image services stamp their logo there; nothing of value is lost.
    return (f"crop=iw:trunc(ih*0.93/2)*2:0:0,"
            f"scale={w * 2}:{h * 2}:force_original_aspect_ratio=increase,crop={w * 2}:{h * 2},"
            f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={w}x{h}:fps={FPS}")


def scene_clip(image: Path, audio: Path, out: Path, index: int, w: int, h: int):
    dur = duration(audio)
    frames = max(1, int(round(dur * FPS)))
    fade_out = max(0.0, dur - 0.4)
    vf = _motion(index, frames, w, h) + f",fade=t=in:st=0:d=0.4,fade=t=out:st={fade_out:.3f}:d=0.4,format=yuv420p"
    run(["ffmpeg", "-y", "-loop", "1", "-i", str(image), "-i", str(audio),
         "-filter_complex", f"[0:v]{vf}[v]", "-map", "[v]", "-map", "1:a",
         "-t", f"{dur:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-c:a", "aac", "-b:a", "160k", "-ar", str(SAMPLE_RATE), "-ac", "2", str(out)])
    return dur


def stock_segment(src: Path, out: Path, seconds: float, w: int, h: int, start: float = 0.0):
    """One shot cut from a stock clip: filled to the frame, silent, looped if the clip is shorter than needed."""
    run(["ffmpeg", "-y", "-stream_loop", "-1", "-ss", f"{start:.2f}", "-i", str(src), "-t", f"{seconds:.3f}",
         "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},fps={FPS},format=yuv420p",
         "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", str(out)])


def mux(video_path: Path, audio: Path, out: Path, seconds: float):
    """Joins a scene's picture and voice; the last frame is held if rounding left the picture a few frames short."""
    run(["ffmpeg", "-y", "-i", str(video_path), "-i", str(audio),
         "-filter_complex", "[0:v]tpad=stop_mode=clone:stop_duration=2[v]", "-map", "[v]", "-map", "1:a",
         "-t", f"{seconds:.3f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-c:a", "aac", "-b:a", "160k", "-ar", str(SAMPLE_RATE), "-ac", "2", str(out)])


def thumbnail(src: Path, out: Path, at: float):
    out.parent.mkdir(parents=True, exist_ok=True)
    run(["ffmpeg", "-y", "-ss", f"{at:.2f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=240:-2", str(out)])


def finalize(video_rel: str, ass_name: str, out_name: str, folder: Path, bgm: Path | None, bgm_volume: float):
    cmd = ["ffmpeg", "-y", "-i", video_rel]
    if bgm:
        cmd += ["-stream_loop", "-1", "-i", str(bgm)]
        fc = (f"[0:v]ass={ass_name}[v];"
              f"[1:a]volume={bgm_volume:.2f},aformat=sample_rates={SAMPLE_RATE}:channel_layouts=stereo[m];"
              f"[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[a]")
        cmd += ["-filter_complex", fc, "-map", "[v]", "-map", "[a]"]
    else:
        cmd += ["-vf", f"ass={ass_name}", "-map", "0:v", "-map", "0:a"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", out_name]
    run(cmd, cwd=folder)
