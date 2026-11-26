@echo off
chcp 65001 >nul
where python
python --version
where ffmpeg
ffmpeg -version
where ffprobe
ffprobe -version
curl -s http://127.0.0.1:11434/api/tags
echo Neu Ollama khong tra ket qua, hay mo Ollama va chay ollama pull qwen2.5:3b.
pause
