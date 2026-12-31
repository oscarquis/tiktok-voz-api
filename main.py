import os
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import edge_tts
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

APP_ORIGIN = os.getenv("APP_ORIGIN", "https://oscarquis.github.io")
MAX_VIDEO_BYTES = 35 * 1024 * 1024
MAX_DURATION = 30

app = FastAPI(title="TikTok Voice API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[APP_ORIGIN],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"]
)

@app.get("/")
def health():
    return {"status": "ok", "service": "tiktok-voz-api"}
class Cotizacion(BaseModel):
    compra: str
    venta: str

@app.post("/voz")
async def generar_voz(datos: Cotizacion):
    compra = datos.compra.strip()
    venta = datos.venta.strip()

    if not compra or not venta:
        raise HTTPException(400, "Compra y venta son obligatorias.")

    work = Path(tempfile.mkdtemp(prefix="tiktokvoz-audio-"))
    audio = work / "voz.mp3"

    try:
        fecha = datetime.now(timezone(timedelta(hours=-4)))

        meses = [
            "enero", "febrero", "marzo", "abril",
            "mayo", "junio", "julio", "agosto",
            "septiembre", "octubre", "noviembre", "diciembre"
        ]

        fecha_texto = (
            f"{fecha.day} de {meses[fecha.month - 1]} de {fecha.year}"
        )

        compra_txt = compra
        venta_txt = venta

        guion = (
            f"Hoy, {fecha_texto}, presentamos la cotización del peso argentino "
            "frente al boliviano. "
            f"El precio de compra es de {compra_txt} bolivianos. "
            f"El precio de venta es de {venta_txt} bolivianos. "
            "Estos son los valores informados para hoy. "
            "También se realizan transferencias. "
            "Síguenos para conocer las próximas actualizaciones."
        )

        await edge_tts.Communicate(
            guion,
            voice="es-BO-MarceloNeural"
        ).save(str(audio))

        return FileResponse(
            audio,
            media_type="audio/mpeg",
            filename="voz.mp3",
            background=BackgroundTask(
                lambda: shutil.rmtree(work, ignore_errors=True)
            )
        )

    except Exception as e:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(500, str(e)[:400])



@app.post("/generar")
async def generar(
    video: UploadFile = File(...),
    texto: str = Form(...)
):
    texto = texto.strip()

    if not texto or len(texto) > 1200:
        raise HTTPException(400, "Texto inválido.")

    if video.content_type not in (
        "video/webm", "video/mp4", "application/octet-stream"
    ):
        raise HTTPException(415, "Formato de video no admitido.")

    data = await video.read(MAX_VIDEO_BYTES + 1)

    if len(data) > MAX_VIDEO_BYTES:
        raise HTTPException(413, "El video supera 35 MB.")

    if len(data) < 1000:
        raise HTTPException(400, "Video vacío.")

    work = Path(tempfile.mkdtemp(prefix="tiktokvoz-"))
    src = work / "entrada.webm"
    audio = work / "voz.mp3"
    out = work / "cotizacion.mp4"

    src.write_bytes(data)

    try:
        await edge_tts.Communicate(
            texto,
            voice="es-BO-MarceloNeural"
        ).save(str(audio))

        probe = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(audio)
            ],
            capture_output=True,
            text=True,
            check=True
        )

        duration = float(probe.stdout.strip())

        if duration > MAX_DURATION:
            raise HTTPException(
                422,
                "La narración supera los 30 segundos. Reduce el texto."
            )

        cmd = [
            "ffmpeg", "-y",
            "-stream_loop", "-1", "-i", str(src),
            "-i", str(audio),
            "-map", "0:v:0",
            "-map", "1:a:0",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "128k",
            "-t", str(MAX_DURATION),
            "-shortest",
            "-movflags", "+faststart",
            str(out)
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=180
        )

        if result.returncode != 0 or not out.exists():
            raise RuntimeError(result.stderr[-2000:])

        return FileResponse(
            out,
            media_type="video/mp4",
            filename="cotizacion-con-voz.mp4",
            background=BackgroundTask(
                lambda: shutil.rmtree(work, ignore_errors=True)
            )
        )

    except HTTPException:
        shutil.rmtree(work, ignore_errors=True)
        raise

    except Exception as e:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(500, str(e)[:400])


@app.post("/convertir")
async def convertir_video(video: UploadFile = File(...)):
    if video.content_type not in (
        "video/webm",
        "video/mp4",
        "application/octet-stream"
    ):
        raise HTTPException(415, "Formato de video no admitido.")

    data = await video.read(MAX_VIDEO_BYTES + 1)

    if len(data) > MAX_VIDEO_BYTES:
        raise HTTPException(413, "El video supera 35 MB.")

    if len(data) < 1000:
        raise HTTPException(400, "Video vacío.")

    work = Path(tempfile.mkdtemp(prefix="tiktok-convertir-"))
    src = work / "entrada.webm"
    out = work / "cotizacion.mp4"
    src.write_bytes(data)

    try:
        cmd = [
            "ffmpeg", "-y",
            "-i", str(src),
            "-map", "0:v:0",
            "-map", "0:a:0?",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "128k",
            "-movflags", "+faststart",
            "-t", str(MAX_DURATION),
            str(out)
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=180
        )

        if result.returncode != 0 or not out.exists():
            raise RuntimeError(result.stderr[-2000:])

        return FileResponse(
            out,
            media_type="video/mp4",
            filename="cotizacion-tiktok.mp4",
            background=BackgroundTask(
                lambda: shutil.rmtree(work, ignore_errors=True)
            )
        )

    except Exception as e:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(500, str(e)[:400])

