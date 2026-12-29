import base64
import os
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any

import torch
import uvicorn
from fastapi import FastAPI
from pydantic import BaseModel
from qwen_vl_utils import process_vision_info
from transformers import AutoProcessor, Qwen2_5_VLForConditionalGeneration


MODEL_PATH = os.environ.get("QWEN_VL_MODEL_PATH", "/root/models/Qwen2.5-VL-7B-Instruct")
HOST = os.environ.get("QWEN_VL_HOST", "127.0.0.1")
PORT = int(os.environ.get("QWEN_VL_PORT", "18089"))
MAX_NEW_TOKENS = int(os.environ.get("QWEN_VL_MAX_NEW_TOKENS", "4096"))
MIN_PIXELS = int(os.environ.get("QWEN_VL_MIN_PIXELS", str(256 * 28 * 28)))
MAX_PIXELS = int(os.environ.get("QWEN_VL_MAX_PIXELS", str(768 * 28 * 28)))

app = FastAPI(title="Qwen2.5-VL OpenAI-compatible server")
model = None
processor = None


class ChatRequest(BaseModel):
    model: str | None = None
    messages: list[dict[str, Any]]
    temperature: float | None = 0.1
    max_tokens: int | None = None


def load_model() -> None:
    global model, processor
    if model is not None:
        return
    print(f"Loading Qwen2.5-VL from {MODEL_PATH}", flush=True)
    model = Qwen2_5_VLForConditionalGeneration.from_pretrained(
        MODEL_PATH,
        torch_dtype=torch.bfloat16 if torch.cuda.is_available() else torch.float32,
        device_map="auto",
        attn_implementation=os.environ.get("QWEN_VL_ATTN", "sdpa")
    )
    processor = AutoProcessor.from_pretrained(MODEL_PATH, min_pixels=MIN_PIXELS, max_pixels=MAX_PIXELS)
    print("Qwen2.5-VL loaded", flush=True)


def data_url_to_file(url: str) -> str:
    header, encoded = url.split(",", 1)
    suffix = ".jpg"
    if "png" in header:
        suffix = ".png"
    elif "webp" in header:
        suffix = ".webp"
    path = Path(tempfile.gettempdir()) / f"qwen_vl_{uuid.uuid4().hex}{suffix}"
    path.write_bytes(base64.b64decode(encoded))
    return str(path)


def normalize_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for msg in messages:
        content = msg.get("content", "")
        role = msg.get("role", "user")
        if isinstance(content, str):
            normalized.append({"role": role, "content": [{"type": "text", "text": content}]})
            continue
        parts = []
        for part in content:
            typ = part.get("type")
            if typ == "text":
                parts.append({"type": "text", "text": part.get("text", "")})
            elif typ == "image_url":
                image_url = part.get("image_url", {})
                url = image_url.get("url", "") if isinstance(image_url, dict) else str(image_url)
                if url.startswith("data:"):
                    parts.append({"type": "image", "image": data_url_to_file(url)})
                else:
                    parts.append({"type": "image", "image": url})
            elif typ == "image":
                parts.append({"type": "image", "image": part.get("image")})
        normalized.append({"role": role, "content": parts})
    return normalized


@app.get("/health")
def health() -> dict[str, Any]:
    return {"ok": True, "model_loaded": model is not None, "model_path": MODEL_PATH, "max_new_tokens": MAX_NEW_TOKENS, "max_pixels": MAX_PIXELS}


@app.get("/v1/models")
def models() -> dict[str, Any]:
    return {"object": "list", "data": [{"id": "qwen2.5-vl", "object": "model", "owned_by": "local"}]}


@app.post("/v1/chat/completions")
def chat_completions(req: ChatRequest) -> dict[str, Any]:
    load_model()
    qwen_messages = normalize_messages(req.messages)
    text = processor.apply_chat_template(qwen_messages, tokenize=False, add_generation_prompt=True)
    image_inputs, video_inputs = process_vision_info(qwen_messages)
    inputs = processor(
        text=[text],
        images=image_inputs,
        videos=video_inputs,
        padding=True,
        return_tensors="pt"
    )
    inputs = inputs.to(model.device)
    generation_kwargs = {
        "max_new_tokens": min(req.max_tokens or MAX_NEW_TOKENS, MAX_NEW_TOKENS),
        "do_sample": False
    }
    try:
        with torch.inference_mode():
            generated_ids = model.generate(**inputs, **generation_kwargs)
        generated_ids_trimmed = [
            out_ids[len(in_ids):] for in_ids, out_ids in zip(inputs.input_ids, generated_ids)
        ]
        output_text = processor.batch_decode(
            generated_ids_trimmed,
            skip_special_tokens=True,
            clean_up_tokenization_spaces=False
        )[0]
        return {
            "id": f"chatcmpl-{uuid.uuid4().hex}",
            "object": "chat.completion",
            "created": int(time.time()),
            "model": req.model or "qwen2.5-vl",
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": output_text},
                    "finish_reason": "stop"
                }
            ]
        }
    finally:
        # 分批推理后主动回收碎片，降低连续大请求 OOM 概率。
        del inputs
        if "generated_ids" in locals():
            del generated_ids
        if torch.cuda.is_available():
            torch.cuda.empty_cache()


if __name__ == "__main__":
    uvicorn.run(app, host=HOST, port=PORT)
