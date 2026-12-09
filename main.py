import os, shutil, subprocess, tempfile
from pathlib import Path
import edge_tts
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

APP_ORIGIN = os.getenv("APP_ORIGIN", "https://oscarquis.github.io")
MAX_VIDEO_BYTES = 35 * 1024 * 1024
app = FastAPI(title="TikTok Voice API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=[APP_ORIGIN], allow_credentials=False,
                   allow_methods=["GET", "POST"], allow_headers=["*"])

@app.get("/")
def health():
    return {"status": "ok", "service": "tiktok-voz-api"}

@app.post("/generar")
async def generar(video: UploadFile = File(...), texto: str = Form(...)):
    texto = texto.strip()
    if not texto or len(texto) > 1200:
        raise HTTPException(400, "El texto debe tener entre 1 y 1200 caracteres.")
    if video.content_type not in ("video/webm", "video/mp4", "application/octet-stream"):
        raise HTTPException(415, "Formato no admitido. Envía WebM.")
    data = await video.read(MAX_VIDEO_BYTES + 1)
    if len(data) > MAX_VIDEO_BYTES:
        raise HTTPException(413, "El video supera 35 MB.")
    if len(data) < 1000:
        raise HTTPException(400, "El video está vacío o incompleto.")
    work = Path(tempfile.mkdtemp(prefix="tiktokvoz-"))
    src, audio, out = work/"entrada.webm", work/"voz.mp3", work/"cotizacion.mp4"
    src.write_bytes(data)
    try:
        await edge_tts.Communicate(texto, voice="es-BO-MarceloNeural").save(str(audio))
        cmd = ["ffmpeg","-y","-i",str(src),"-i",str(audio),"-map","0:v:0","-map","1:a:0",
               "-c:v","libx264","-preset","veryfast","-pix_fmt","yuv420p",
               "-c:a","aac","-b:a","128k","-shortest","-movflags","+faststart",str(out)]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if result.returncode or not out.exists():
            raise RuntimeError(result.stderr[-2000:])
        return FileResponse(out, media_type="video/mp4", filename="cotizacion-con-voz.mp4",
                            background=BackgroundTask(lambda: shutil.rmtree(work, ignore_errors=True)))
    except Exception as e:
        shutil.rmtree(work, ignore_errors=True)
        if isinstance(e, HTTPException): raise
        raise HTTPException(500, f"No se pudo generar el video: {str(e)[:400]}")
