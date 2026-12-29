from __future__ import annotations

import json
import os
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field


app = FastAPI(title="PatternMate AI Service", version="1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

COMFY_BASE_URL = os.getenv("COMFY_BASE_URL", "http://127.0.0.1:8188").rstrip("/")
VLLM_BASE_URL = os.getenv("VLLM_BASE_URL", "http://127.0.0.1:8801/v1").rstrip("/")
RESULT_DIR = Path(os.getenv("AI_RESULT_DIR", Path(__file__).resolve().parent / ".results"))
RESULT_DIR.mkdir(parents=True, exist_ok=True)
GPU_LOCK_PATH = Path(os.getenv("PATTERNMATE_GPU_LOCK", "/tmp/patternmate-gpu.lock"))
COMFY_MODEL_DIR = Path(os.getenv("COMFY_MODEL_DIR", "./ComfyUI/models"))


class PrintJobRequest(BaseModel):
    prompt: str = Field(min_length=2, max_length=1200)
    negative_prompt: str = Field(default="text, letters, watermark, logo, mockup, garment, frame", max_length=600)
    mode: Literal["motif", "seamless"] = "motif"
    width: int = Field(default=1024, ge=512, le=1536)
    height: int = Field(default=1024, ge=512, le=1536)
    seed: Optional[int] = None


@dataclass
class PrintJob:
    id: str
    request: PrintJobRequest
    status: str = "queued"
    progress: int = 0
    stage: str = "queued"
    result_urls: list[str] = field(default_factory=list)
    error: Optional[str] = None
    cancelled: threading.Event = field(default_factory=threading.Event)


JOBS: dict[str, PrintJob] = {}
JOB_QUEUE: queue.Queue[str] = queue.Queue()
JOBS_LOCK = threading.Lock()


class gpu_lock:
    def __enter__(self):
        GPU_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
        self.handle = GPU_LOCK_PATH.open("a+")
        try:
            import fcntl

            fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX)
        except ImportError:
            pass
        return self

    def __exit__(self, *_args):
        try:
            import fcntl

            fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        except ImportError:
            pass
        self.handle.close()


def _json_request(url: str, payload: dict[str, Any] | None = None, timeout: float = 10) -> dict[str, Any]:
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _available(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=1).close()
        return True
    except OSError:
        return False


def _chat_ready() -> bool:
    try:
        return bool(_json_request(f"{VLLM_BASE_URL}/models", timeout=2).get("data"))
    except OSError:
        return False


def _print_ready() -> bool:
    required = (
        (COMFY_MODEL_DIR / "diffusion_models" / os.getenv("QWEN_IMAGE_UNET", "qwen_image_2512_fp8_e4m3fn.safetensors"), 18_000_000_000),
        (COMFY_MODEL_DIR / "text_encoders" / os.getenv("QWEN_IMAGE_CLIP", "qwen_2.5_vl_7b_fp8_scaled.safetensors"), 8_000_000_000),
        (COMFY_MODEL_DIR / "vae" / os.getenv("QWEN_IMAGE_VAE", "qwen_image_vae.safetensors"), 200_000_000),
    )
    return _available(f"{COMFY_BASE_URL}/system_stats") and all(path.is_file() and path.stat().st_size >= minimum for path, minimum in required)


def _workflow(request: PrintJobRequest, seed: int) -> dict[str, Any]:
    positive = request.prompt.strip()
    if request.mode == "motif":
        positive += ", isolated single textile motif, clean plain background, centered, no typography"
    else:
        positive += ", seamless repeating textile pattern, tileable edges, flat print artwork, no typography"
    return {
        "6": {"class_type": "UNETLoader", "inputs": {"unet_name": os.getenv("QWEN_IMAGE_UNET", "qwen_image_2512_fp8_e4m3fn.safetensors"), "weight_dtype": "default"}},
        "7": {"class_type": "CLIPLoader", "inputs": {"clip_name": os.getenv("QWEN_IMAGE_CLIP", "qwen_2.5_vl_7b_fp8_scaled.safetensors"), "type": "qwen_image", "device": "default"}},
        "8": {"class_type": "VAELoader", "inputs": {"vae_name": os.getenv("QWEN_IMAGE_VAE", "qwen_image_vae.safetensors")}},
        "9": {"class_type": "CLIPTextEncode", "inputs": {"text": positive, "clip": ["7", 0]}},
        "10": {"class_type": "CLIPTextEncode", "inputs": {"text": request.negative_prompt, "clip": ["7", 0]}},
        "11": {"class_type": "EmptySD3LatentImage", "inputs": {"width": request.width, "height": request.height, "batch_size": 1}},
        "12": {"class_type": "ModelSamplingAuraFlow", "inputs": {"shift": 3.1, "model": ["6", 0]}},
        "13": {"class_type": "KSampler", "inputs": {"seed": seed, "steps": 28, "cfg": 4.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0, "model": ["12", 0], "positive": ["9", 0], "negative": ["10", 0], "latent_image": ["11", 0]}},
        "14": {"class_type": "VAEDecode", "inputs": {"samples": ["13", 0], "vae": ["8", 0]}},
        "15": {"class_type": "SaveImage", "inputs": {"filename_prefix": "PatternMate", "images": ["14", 0]}},
    }


def _copy_output(image: dict[str, Any], job_id: str, index: int) -> str:
    query = urllib.parse.urlencode({"filename": image["filename"], "subfolder": image.get("subfolder", ""), "type": image.get("type", "output")})
    suffix = Path(str(image["filename"])).suffix or ".png"
    target = RESULT_DIR / f"{job_id}-{index}{suffix}"
    with urllib.request.urlopen(f"{COMFY_BASE_URL}/view?{query}", timeout=30) as response:
        target.write_bytes(response.read())
    return f"/results/{target.name}"


def _run_print_job(job: PrintJob) -> None:
    seed = job.request.seed if job.request.seed is not None else int.from_bytes(os.urandom(6), "big")
    with gpu_lock():
        job.status, job.stage, job.progress = "running", "model_loading", 8
        for candidate in range(2):
            submitted = _json_request(f"{COMFY_BASE_URL}/prompt", {"prompt": _workflow(job.request, seed + candidate)}, timeout=30)
            prompt_id = str(submitted["prompt_id"])
            started = time.time()
            while not job.cancelled.is_set():
                history = _json_request(f"{COMFY_BASE_URL}/history/{prompt_id}", timeout=10)
                record = history.get(prompt_id)
                if record:
                    images = [image for node in record.get("outputs", {}).values() for image in node.get("images", [])]
                    if not images:
                        raise RuntimeError("Qwen-Image completed without an image output")
                    job.result_urls.append(_copy_output(images[0], job.id, candidate))
                    break
                job.stage = f"generating_{candidate + 1}_of_2"
                job.progress = min(88, 10 + candidate * 40 + int((time.time() - started) / 4))
                time.sleep(2)
        if not job.cancelled.is_set():
            job.status, job.stage, job.progress = "succeeded", "completed", 100
            return
        job.status, job.stage = "cancelled", "cancelled"


def _worker() -> None:
    while True:
        job_id = JOB_QUEUE.get()
        job = JOBS.get(job_id)
        if not job:
            continue
        try:
            _run_print_job(job)
        except Exception as exc:
            job.status, job.stage, job.error = "failed", "failed", str(exc)
        finally:
            JOB_QUEUE.task_done()


threading.Thread(target=_worker, daemon=True, name="patternmate-qwen-image").start()


def _job_dict(job: PrintJob) -> dict[str, Any]:
    return {"job_id": job.id, "status": job.status, "progress": job.progress, "stage": job.stage, "result_urls": job.result_urls, "error": job.error}


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "service_build": "qwen-multimodal-v1", "chat_ready": _chat_ready(), "print_ready": _print_ready(), "queue_depth": JOB_QUEUE.qsize()}


@app.post("/print/jobs", status_code=202)
def create_print_job(request: PrintJobRequest) -> dict[str, Any]:
    if not _print_ready():
        raise HTTPException(status_code=503, detail="Qwen-Image service is not ready")
    job = PrintJob(id=uuid.uuid4().hex, request=request)
    with JOBS_LOCK:
        JOBS[job.id] = job
    JOB_QUEUE.put(job.id)
    return _job_dict(job)


@app.get("/print/jobs/{job_id}")
def get_print_job(job_id: str) -> dict[str, Any]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Print job not found")
    return _job_dict(job)


@app.delete("/print/jobs/{job_id}")
def cancel_print_job(job_id: str) -> dict[str, Any]:
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Print job not found")
    job.cancelled.set()
    return _job_dict(job)


@app.get("/results/{filename}")
def result(filename: str):
    path = RESULT_DIR / Path(filename).name
    if not path.exists():
        raise HTTPException(status_code=404, detail="Result not found")
    return FileResponse(path)


@app.post("/v1/chat/completions")
async def chat_proxy(request: Request):
    payload = await request.body()
    headers = {"Content-Type": "application/json", "Authorization": request.headers.get("authorization", "Bearer local")}
    try:
        with gpu_lock():
            upstream = urllib.request.Request(f"{VLLM_BASE_URL}/chat/completions", data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(upstream, timeout=600) as response:
                return JSONResponse(json.loads(response.read().decode("utf-8")), status_code=response.status)
    except urllib.error.HTTPError as exc:
        return JSONResponse(json.loads(exc.read().decode("utf-8")), status_code=exc.code)
    except OSError as exc:
        raise HTTPException(status_code=503, detail=f"Qwen3-VL is not ready: {exc}") from exc
