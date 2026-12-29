import base64
import hashlib
import io
import json
import mimetypes
import os
import queue
import re
import shutil
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parent
STATIC_ROOT = ROOT / "static"
DATA_ROOT = Path(os.environ.get("ANNOTATION_DATA_ROOT", ROOT / "annotation_data")).resolve()
CASES_ROOT = DATA_ROOT / "cases"
SCHEMA_PATH = ROOT / "schema.json"
DXF_UPLOAD_LOG_PATH = DATA_ROOT / "dxf-upload-log.json"
DXF_UPLOAD_LOG_LOCK = threading.Lock()
BATCH_PREANNOTATE_JOB: dict[str, Any] = {
    "running": False,
    "started_at": "",
    "finished_at": "",
    "total": 0,
    "done": 0,
    "failed": 0,
    "current": "",
    "errors": [],
}
BATCH_CAD_JOB: dict[str, Any] = {
    "running": False,
    "started_at": "",
    "finished_at": "",
    "total": 0,
    "done": 0,
    "failed": 0,
    "current": "",
    "parsed": 0,
    "auto_annotated": 0,
    "seam_candidates": 0,
    "errors": [],
}
HOST = os.environ.get("ANNOTATION_HOST", "127.0.0.1")
PORT = int(os.environ.get("ANNOTATION_PORT", "18088"))
DEFAULT_VLM_API_BASE = "http://127.0.0.1:18089/v1"
DEFAULT_GEMINI_BASE_URL = os.environ.get("GEMINI_BASE_URL", "https://128api.cn").rstrip("/")
VLM_MAX_CONCURRENCY = max(1, int(os.environ.get("VLM_MAX_CONCURRENCY", "1")))
# 内轮廓层一次喂太多实体会触发 CUDA OOM；按批推理再合并。
VLM_ENTITY_BATCH_SIZE = max(8, int(os.environ.get("VLM_ENTITY_BATCH_SIZE", "36")))
VLM_DEFAULT_LINE_LAYER = str(os.environ.get("VLM_DEFAULT_LINE_LAYER", "11"))
VLM_DEFAULT_PIECE_LAYER = str(os.environ.get("VLM_DEFAULT_PIECE_LAYER", "1"))


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # type: ignore

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl._create_unverified_context()


def resolve_vlm_endpoint() -> tuple[str, str, str]:
    """Return (api_base, api_key, model). Prefer Gemini when configured."""
    provider = (os.environ.get("VLM_PROVIDER") or "").strip().lower()
    gemini_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("VLM_API_KEY") or "").strip()
    explicit_base = (os.environ.get("VLM_API_BASE") or "").strip().rstrip("/")
    use_gemini = provider in {"gemini", "google"} or (
        not provider
        and (
            "128api" in explicit_base
            or "generativelanguage" in explicit_base
            or (bool(os.environ.get("GEMINI_API_KEY")) and not explicit_base)
            or explicit_base.startswith("https://")
        )
    )
    if use_gemini and (gemini_key or explicit_base):
        base = explicit_base or f"{DEFAULT_GEMINI_BASE_URL}/v1"
        if base.endswith("/chat/completions"):
            base = base[: -len("/chat/completions")]
        if not base.endswith("/v1"):
            base = f"{base.rstrip('/')}/v1"
        model = os.environ.get("VLM_MODEL") or os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash"
        key = gemini_key or (os.environ.get("VLM_API_KEY") or "")
        return base, key, model
    base = explicit_base or DEFAULT_VLM_API_BASE
    model = os.environ.get("VLM_MODEL", "qwen2.5-vl")
    key = os.environ.get("VLM_API_KEY", "")
    return base, key, model


def vlm_urlopen(req: urllib.request.Request, timeout: float):
    url = req.full_url if hasattr(req, "full_url") else str(req.get_full_url())
    if url.startswith("https://"):
        return urllib.request.urlopen(req, timeout=timeout, context=_ssl_context())
    return urllib.request.urlopen(req, timeout=timeout)
VLM_SEMAPHORE = threading.BoundedSemaphore(VLM_MAX_CONCURRENCY)
VLM_QUEUE_LOCK = threading.Lock()
VLM_QUEUE_STATE: dict[str, Any] = {
    "max_concurrency": VLM_MAX_CONCURRENCY,
    "waiting": 0,
    "running": 0,
    "completed": 0,
    "failed": 0,
    "last_started_at": "",
    "last_finished_at": "",
}
VLM_JOB_QUEUE: queue.Queue[str] = queue.Queue()
VLM_JOBS: dict[str, dict[str, Any]] = {}
VLM_QUEUE_SNAPSHOT_CACHE: dict[str, Any] = {"payload": None, "checked_at": 0.0}

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
PATTERN_GUIDE_IMAGE = ROOT / "assets" / "tshirt-piece-line-guide.png"
PATTERN_VISUAL_GUIDE = (
    "【纸样视觉判断标准·必须遵守；若同时提供了参考图，以参考图标注为准】"
    "1) 前后身片：比较领口下凹深度。领口更深/更大（领窝更明显）的大裁片=front_body前片；"
    "领口更浅/更小的大裁片=back_body后片。禁止按左右位置或排版顺序判断。"
    "2) 身片轮廓部位：顶部中段=领口线；领口两侧斜边=肩线；肩下侧弧=袖窿；左右竖边=侧缝；底边=下摆线。"
    "3) 前片上的袖窿=armhole_front前袖窿；后片上的袖窿=armhole_back后袖窿。"
    "4) 袖片：上方袖山弧连接衣身袖窿，通常一侧对应前袖窿、一侧对应后袖窿；两侧斜边=袖底缝；底边=袖口线。"
    "5) 领条/领罗纹：狭长条带或细长闭合框。"
    "6) 内部短直线：横向=construction_horizontal，纵向=construction_vertical；图层7纱向线不由VLM猜测。"
)
# 第三轮线条角色定义：写入提示词，降低部位线混标。
LINE_ROLE_DEFINITIONS = {
    "common": (
        "【线条角色定义·逐条对照；只能使用taxonomy.line_roles中的英文值】"
        "neckline领口线=身片顶部中段下凹的弧/折线，两端接肩线；前片领口更深更大，后片更浅。"
        "shoulder_line/shoulder_seam肩线=领口与袖窿之间的斜边（短边），不是侧缝。"
        "armhole_front前袖窿=前身片上肩线下方向下的弧形开口边，与袖片前侧对接；只标在前片上。"
        "armhole_back后袖窿=后身片上的袖窿弧；只标在后片上。禁止把前片袖窿标成armhole_back。"
        "side_seam侧缝=身片左右近似竖直的长边，上接袖窿下端、下接下摆；不是肩线，也不是袖底缝。"
        "hem_line下摆线=身片底边，近似水平的闭合底边；不要把袖口标成hem_line。"
        "sleeve_hem袖口线=袖片底边（远离袖山的那一端），近似水平；不要标成hem_line。"
        "sleeve_underarm_seam袖底缝=袖片两侧从袖山连到袖口的斜/直边；不是衣身侧缝。"
        "armhole_seam袖窿缝=泛化袖窿缝合边；T恤优先用armhole_front/armhole_back，能分前后就不要用armhole_seam。"
        "neck_binding_line领口包边线=领条/领罗纹上的长边（贴领口或外口），狭长条带上的主边。"
        "pattern_boundary裁片外轮廓=确认是轮廓边但无法判断具体部位时才用；只要能认出领口/袖窿/侧缝/下摆等就必须用更具体角色。"
        "unknown=内部短辅助线、文字框、微小方块或实在无法判断的边；不要把主体轮廓边偷懒标成unknown。"
        "禁止整圈裁片外轮廓标成同一种角色；必须沿闭合轮廓按部位分段命名。"
    ),
    "tshirt": (
        "【T恤第三轮重点】先识别前身/后身/袖片/领条，再逐边命名。"
        "前身片轮廓典型顺序：领口→肩线→前袖窿→侧缝→下摆→另一侧缝→另一前袖窿→另一肩线→回到领口。"
        "后身片同理，但领口更浅，袖窿用armhole_back。"
        "袖片典型：上方袖山弧（可按所连衣身标armhole_front或armhole_back相关边）→两侧袖底缝→底边袖口。"
        "领条：两条长边多为neck_binding_line，短端可unknown或pattern_boundary。"
        "常见错误：左右排版当前后；侧缝与袖底缝对调；整片外轮廓全标pattern_boundary；袖口标成hem_line。"
    ),
    "polo": (
        "【POLO第三轮】另需识别：placket_line门襟线=前中附近竖直/近竖直开口边；"
        "collar_attach_line领子装缝线=领子与衣身领口的接合边。"
        "其余领口/袖窿/肩/侧缝/下摆定义同T恤。"
    ),
    "shirt": (
        "【衬衫第三轮·必须按裁片类型分流】"
        "先根据第二轮piece_role或轮廓形状识别：前左/前右、后身、后育克、袖、领面/领座、克夫、门襟条、袖叉条、贴袋。"
        "【衣身主轮廓】neckline=领窝弧（前深后浅）；shoulder_seam=领口到袖窿的短斜边；"
        "armhole_front/armhole_back=前/后袖窿弧，禁止对调；side_seam=袖窿下到下摆的近竖直长边；hem_line=衣身底边。"
        "【前后中与门襟】center_front=前片中线附近近竖直边（常贴门襟内侧）；center_back=后片中线竖直边（可贯通育克）；"
        "placket_line=门襟止口/明线，通常为前中附近一条或一对近竖直平行短边，长度常短于侧缝；不要把门襟标成side_seam。"
        "【育克】yoke_cut=后育克与后身的分割线（多为横向或微弧）；yoke_seam=育克缝合边；后片有育克时顶部短横边优先考虑育克，不要一律标shoulder。"
        "【领】collar_attach_line=领座/领面与衣身领口的装缝长边；collar_roll_line=领翻折线（领片内部近平行于领外口的折线，不是外轮廓）。"
        "【袖与克夫】sleeve_hem袖口线=袖片底边（远离袖山的一端，近似水平），无克夫或先标袖片底边时用此值；"
        "cuff_attach_line袖克夫线=袖片与克夫的装缝边（常见于克夫上口或袖片装克夫边），有克夫时优先于把该接缝标成sleeve_hem；"
        "sleeve_underarm_seam袖底缝=袖片两侧从袖山连到袖口的斜/直边；sleeve_placket_line=袖叉开口边（袖片下部近竖直/斜短边）；"
        "sleeve_cap_front前袖山=袖片上与前袖窿对接的弧段；sleeve_cap_back后袖山=袖片上与后袖窿对接的弧段；能分前后必须用这两个，只标在袖片，勿与armhole_*对调。"
        "【褶】pleat_line褶裥线=衣身或袖片内部褶/裥位置线（常见后育克下箱型褶的成对短线/折线），不是外轮廓。"
        "【袋】pocket_position_line=胸袋定位线（前片内部短矩形/折线），不是轮廓边。"
        "常见错误：门襟/前中标成侧缝；育克分割标成下摆；领翻折线标成领口；"
        "cuff_attach_line与sleeve_hem对调；袖口线标成hem_line；前/后袖山与衣身袖窿对调；整圈外轮廓全标pattern_boundary。"
    ),
    "blouse": (
        "【女衬衫第三轮】dart省道=指向胸腰的短斜/折线；placket_line门襟；collar_attach_line领装缝；"
        "cuff_attach_line克夫装缝。轮廓边定义同衬衫/T恤。"
    ),
    "hoodie": (
        "【卫衣第三轮·必须按裁片类型分流】"
        "先识别：前身、后身、袖、帽片（左右帽/连帽）、袋鼠袋/袋布、罗纹袖口、罗纹下摆、拉链门襟条。"
        "【衣身】neckline=衣身与帽子连接的领窝弧（无帽时为圆领口）；shoulder_seam=领口到袖窿短斜边；"
        "armhole_front=前身袖窿弧；armhole_back=后身袖窿弧；能分前后必须用这两个，不要对调；"
        "只有实在分不清前后时才用armhole_seam袖窿缝；"
        "side_seam=衣身左右近竖直长边；下摆与罗纹相接的边用rib_hem_attach，不要标成普通hem_line（除非taxonomy无rib_hem_attach）。"
        "【帽子】hood_edge=帽口外缘（脸口弧/边，常为帽子最外侧长弧）；hood_center_seam=帽中缝"
        "（左右帽片相接的中线边，常为近对称的斜/直长边）；帽子与衣身相接边优先neckline或对应装缝，勿把帽中缝标成拉链。"
        "【拉链与抽绳】zipper_line=前门襟拉链止口，前中近竖直长边（可一对平行）；与center_front不同在于它是开口拉链位；"
        "drawstring_channel=帽口附近抽绳通道，多为帽口内侧近平行短线/双线，不要标成hood_edge。"
        "【口袋】pocket_opening=袋鼠袋袋口斜边/弧（前片中下部可见开口）；pocket_position_line=袋位辅助线（内部定位，非开口）。"
        "【罗纹】rib_cuff_attach=袖口与罗纹袖口的接缝（袖片底边或罗纹上口）；rib_hem_attach=衣身下摆与罗纹下摆接缝；"
        "sleeve_underarm_seam=袖底缝。罗纹条本身的短端可unknown/pattern_boundary。"
        "常见错误：帽口与帽中缝对调；拉链标成侧缝；袋口标成侧缝；罗纹接缝标成普通hem_line/sleeve_hem；"
        "整圈外轮廓全标pattern_boundary；把帽子当袖片。"
    ),
}


def line_role_definition_text(category: str) -> str:
    common = LINE_ROLE_DEFINITIONS.get("common", "")
    specific = LINE_ROLE_DEFINITIONS.get(category) or LINE_ROLE_DEFINITIONS.get("tshirt", "")
    return f"{common}{specific}"


# 第二轮裁片角色定义：按品类 label 强化视觉分流。
PIECE_ROLE_DEFINITIONS = {
    "shirt": (
        "【衬衫第二轮·裁片角色定义；只能用taxonomy.piece_roles中的英文值】"
        "front_body前片=未拆左右的整片前身，领口通常更深；front_left左前片/front_right右前片=沿门襟分开的前片。"
        "back_body后片=后身大片，领口更浅；back_yoke后过肩=后片上方较扁横条（育克）。"
        "sleeve_left左袖/sleeve_right右袖=带袖山弧的袖片；无法分左右时也必须标为sleeve_left或sleeve_right之一（勿用表外sleeve）。"
        "collar领面=领外片，常有翻折轮廓；collar_stand领座=更窄的弯角条，装在领口；collar_interlining领衬=领部衬片。"
        "front_placket门襟 / button_placket扣位条 / buttonhole_placket扣眼侧门襟=前中门襟相关条状片。"
        "cuff袖克夫=袖口狭长矩形小片；sleeve_placket袖叉 / sleeve_placket_extension袖叉加长片=袖口开口条。"
        "patch_pocket贴袋 / flap袋盖 / loop袢带=袋与袢类小片。"
        "判断顺序：先分衣身前后（领口深浅）→再分育克/袖/领/克夫/门襟/袋；主体闭合裁片禁止unknown。"
        "常见错误：育克当后片；领座当领面；克夫当门襟条；帽子形小片误标（衬衫无帽）；按排版左右当前后。"
    ),
    "hoodie": (
        "【卫衣第二轮·裁片角色定义；只能用taxonomy.piece_roles中的英文值】"
        "front_body前身=领口更深的大身；back_body后身=领口更浅的大身；sleeve袖片=带袖山弧的片。"
        "hood_left帽左片/hood_right帽右片=带脸口大弧的帽片；hood_lining帽里=帽内层片。"
        "kangaroo_pocket袋鼠袋=前片中下口袋形片；pocket_bag袋布=袋里布。"
        "rib_cuff袖口罗纹=袖口狭长罗纹条；rib_hem下摆罗纹=衣身下摆狭长罗纹条。"
        "zipper_placket拉链门襟=前中拉链门襟条；drawstring_channel帽绳通道=帽口抽绳通道小片/条。"
        "判断顺序：衣身前后→袖→帽（脸口弧）→袋→罗纹条→拉链条；主体闭合裁片禁止unknown。"
        "常见错误：帽子当袖片；罗纹条当衣身；袋鼠袋当前片整体；拉链条当侧缝片；按排版左右当前后。"
    ),
    "tshirt": (
        "【T恤第二轮】front_body/back_body按领口深浅；sleeve袖片；neck_binding领条或neck_rib领罗纹为狭长条。"
    ),
    "polo": (
        "【POLO第二轮】front_body/back_body/sleeve，另分collar领片、front_placket门襟、cuff袖口。"
    ),
    "blouse": (
        "【女衬衫第二轮】同衬衫主逻辑：前片可分左右，后片、袖、领面/领座、门襟、克夫、贴袋；有省道的片仍先定裁片角色。"
    ),
}


def piece_role_definition_text(category: str) -> str:
    return PIECE_ROLE_DEFINITIONS.get(category) or PIECE_ROLE_DEFINITIONS.get("tshirt", "")


PIECE_ROLE_ALIASES = {
    "前身": "front_body", "前身片": "front_body", "前片": "front_body", "front": "front_body",
    "后身": "back_body", "后身片": "back_body", "后片": "back_body", "back": "back_body",
    "袖": "sleeve", "袖片": "sleeve", "衣袖": "sleeve",
    "领条": "neck_binding", "领口条": "neck_binding", "领罗纹": "neck_rib", "领捆条": "neck_binding",
    "领": "neck_binding", "collar_band": "neck_binding", "neckband": "neck_binding",
}


def normalize_piece_role(role: Any, allowed: set[str] | None = None) -> str:
    text = str(role or "").strip()
    if not text or text == "unknown":
        return ""
    mapped = PIECE_ROLE_ALIASES.get(text) or PIECE_ROLE_ALIASES.get(text.lower()) or text
    if allowed and mapped not in allowed:
        return ""
    return mapped


def pattern_guide_data_url() -> str:
    if not PATTERN_GUIDE_IMAGE.exists():
        return ""
    try:
        encoded = base64.b64encode(PATTERN_GUIDE_IMAGE.read_bytes()).decode("ascii")
        return f"data:image/png;base64,{encoded}"
    except OSError:
        return ""


def ensure_dirs() -> None:
    CASES_ROOT.mkdir(parents=True, exist_ok=True)
    STATIC_ROOT.mkdir(parents=True, exist_ok=True)


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def queued_dxf_layer_vlm(data: dict[str, Any]) -> dict[str, Any]:
    """Accept concurrent requests while bounding actual GPU inference."""
    queued_at = time.monotonic()
    with VLM_QUEUE_LOCK:
        VLM_QUEUE_STATE["waiting"] += 1
    VLM_SEMAPHORE.acquire()
    with VLM_QUEUE_LOCK:
        VLM_QUEUE_STATE["waiting"] -= 1
        VLM_QUEUE_STATE["running"] += 1
        VLM_QUEUE_STATE["last_started_at"] = now_iso()
    try:
        result = call_dxf_layer_vlm_batched(data)
        with VLM_QUEUE_LOCK:
            VLM_QUEUE_STATE["completed"] += 1
        if isinstance(result, dict):
            result["queue"] = {
                "wait_seconds": round(time.monotonic() - queued_at, 3),
                "max_concurrency": VLM_MAX_CONCURRENCY,
            }
        return result
    except Exception:
        with VLM_QUEUE_LOCK:
            VLM_QUEUE_STATE["failed"] += 1
        raise
    finally:
        with VLM_QUEUE_LOCK:
            VLM_QUEUE_STATE["running"] -= 1
            VLM_QUEUE_STATE["last_finished_at"] = now_iso()
        VLM_SEMAPHORE.release()


def vlm_job_worker() -> None:
    while True:
        job_id = VLM_JOB_QUEUE.get()
        with VLM_QUEUE_LOCK:
            job = VLM_JOBS.get(job_id)
            if not job or job.get("status") == "cancelled" or not job.get("payload"):
                try:
                    VLM_JOB_QUEUE.task_done()
                except ValueError:
                    pass
                continue
            job["status"] = "running"
            job["started_at"] = now_iso()
            payload = job.get("payload") or {}
        try:
            result = queued_dxf_layer_vlm(payload)
            with VLM_QUEUE_LOCK:
                if job.get("status") == "cancelled":
                    job["message"] = job.get("message") or "cancelled_after_start"
                else:
                    job["status"] = "completed"
                    job["result"] = result
                job["finished_at"] = now_iso()
                job.pop("payload", None)
        except Exception as exc:
            traceback.print_exc()
            with VLM_QUEUE_LOCK:
                job["status"] = "failed"
                job["error"] = "dxf_vlm_failed"
                job["message"] = str(exc)
                job["finished_at"] = now_iso()
                job.pop("payload", None)
        finally:
            VLM_JOB_QUEUE.task_done()


def enqueue_vlm_job(data: dict[str, Any]) -> dict[str, Any]:
    dedupe_key = "|".join([
        str(data.get("case_id") or ""),
        str(data.get("layer") or ""),
        str(data.get("task_mode") or "piece_roles"),
    ])
    with VLM_QUEUE_LOCK:
        for existing in VLM_JOBS.values():
            if existing.get("status") not in {"queued", "running"}:
                continue
            payload = existing.get("payload") or {}
            existing_key = "|".join([
                str(payload.get("case_id") or ""),
                str(payload.get("layer") or ""),
                str(payload.get("task_mode") or "piece_roles"),
            ])
            if dedupe_key == existing_key:
                return {
                    "job_id": existing["job_id"],
                    "status": existing["status"],
                    "queue_position": VLM_JOB_QUEUE.qsize(),
                    "deduplicated": True,
                }
    job_id = uuid.uuid4().hex
    job = {"job_id": job_id, "status": "queued", "created_at": now_iso(), "payload": data}
    with VLM_QUEUE_LOCK:
        VLM_JOBS[job_id] = job
        completed = [key for key, value in VLM_JOBS.items() if value.get("status") in {"completed", "failed", "cancelled"}]
        for old_id in completed[:-200]:
            VLM_JOBS.pop(old_id, None)
    VLM_JOB_QUEUE.put(job_id)
    return {"job_id": job_id, "status": "queued", "queue_position": VLM_JOB_QUEUE.qsize()}


def clear_vlm_queue(*, cancel_running: bool = False) -> dict[str, Any]:
    """Drop pending VLM jobs so the GPU queue returns to idle."""
    cancelled = 0
    drained = 0
    with VLM_QUEUE_LOCK:
        while True:
            try:
                job_id = VLM_JOB_QUEUE.get_nowait()
            except queue.Empty:
                break
            drained += 1
            job = VLM_JOBS.get(job_id)
            if job and job.get("status") in {"queued", "running"}:
                job["status"] = "cancelled"
                job["finished_at"] = now_iso()
                job["message"] = "queue_cleared"
                job.pop("payload", None)
                cancelled += 1
            try:
                VLM_JOB_QUEUE.task_done()
            except ValueError:
                pass
        for job in VLM_JOBS.values():
            if job.get("status") == "queued":
                job["status"] = "cancelled"
                job["finished_at"] = now_iso()
                job["message"] = "queue_cleared"
                job.pop("payload", None)
                cancelled += 1
            elif cancel_running and job.get("status") == "running":
                job["status"] = "cancelled"
                job["finished_at"] = now_iso()
                job["message"] = "queue_cleared_running"
                job.pop("payload", None)
                cancelled += 1
        waiting = int(VLM_QUEUE_STATE.get("waiting") or 0)
        running = int(VLM_QUEUE_STATE.get("running") or 0)
        VLM_QUEUE_STATE["waiting"] = 0
        return {
            "ok": True,
            "drained": drained,
            "cancelled": cancelled,
            "queued": VLM_JOB_QUEUE.qsize(),
            "waiting_before": waiting,
            "running": running,
            "busy": bool(running and not cancel_running),
        }

def read_json(path: Path, fallback: Any = None) -> Any:
    if not path.exists():
        return fallback
    with path.open("r", encoding="utf-8") as f:
        text = f.read()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # Salvage common case.json corruption from interrupted/concurrent writes:
        # 1) truncated mid-key like `"sourc,`
        # 2) smashed key like `"p"piece_role"`
        # 3) valid JSON followed by trailing "Extra data"
        salvaged = re.sub(
            r'^(\s*)"sourc,\s*$',
            r'\1"source": "insert:repaired",\n\1"layer": "3",',
            text,
            count=20,
            flags=re.M,
        )
        salvaged = salvaged.replace('"p"piece_role"', '"piece_role"').replace('"p"iece_role"', '"piece_role"')
        try:
            data, _idx = json.JSONDecoder().raw_decode(salvaged.lstrip())
            return data
        except Exception:
            if fallback is not None:
                return fallback
            raise


_CASE_JSON_LOCKS: dict[str, threading.Lock] = {}
_CASE_JSON_LOCKS_GUARD = threading.Lock()


def _path_write_lock(path: Path) -> threading.Lock:
    key = str(path.resolve())
    with _CASE_JSON_LOCKS_GUARD:
        lock = _CASE_JSON_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _CASE_JSON_LOCKS[key] = lock
        return lock


def write_json(path: Path, data: Any) -> None:
    """Atomically write JSON.

    Uses a unique temp file + fsync + os.replace, and a per-path lock so concurrent
    ThreadingHTTPServer handlers cannot interleave into the same ``*.tmp`` (the root
    cause of smashed keys like ``\"p\"piece_role\"`` / truncated ``\"sourc,``).
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = _path_write_lock(path)
    with lock:
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.{time.time_ns()}.tmp")
        try:
            with tmp.open("w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                try:
                    tmp.unlink()
                except OSError:
                    pass


def persist_generated_artifacts(case_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    case_id = safe_name(case_id).upper()
    if not (case_path(case_id) / "case.json").exists():
        raise FileNotFoundError(case_id)
    encoded = str(payload.get("dxf_base64") or "")
    if not encoded:
        raise ValueError("dxf_base64_required")
    try:
        dxf_bytes = base64.b64decode(encoded, validate=True)
    except Exception as exc:
        raise ValueError("invalid_dxf_base64") from exc
    if len(dxf_bytes) < 32 or b"SECTION" not in dxf_bytes[:10000].upper() or b"ENTITIES" not in dxf_bytes.upper():
        raise ValueError("invalid_generated_dxf")
    if len(dxf_bytes) > 100 * 1024 * 1024:
        raise ValueError("generated_dxf_too_large")

    pattern_ir = payload.get("pattern_ir") if isinstance(payload.get("pattern_ir"), dict) else {}
    process_sheet = payload.get("process_sheet") if isinstance(payload.get("process_sheet"), dict) else {}
    dxf_sha256 = hashlib.sha256(dxf_bytes).hexdigest()
    claimed_sha256 = str((payload.get("artifact") or {}).get("sha256") or "")
    if claimed_sha256 and claimed_sha256 != dxf_sha256:
        raise ValueError("generated_dxf_sha256_mismatch")
    bundle_material = dxf_bytes + json.dumps(pattern_ir, ensure_ascii=False, sort_keys=True).encode("utf-8") + json.dumps(process_sheet, ensure_ascii=False, sort_keys=True).encode("utf-8")
    bundle_sha256 = hashlib.sha256(bundle_material).hexdigest()
    root = case_path(case_id) / "generated-artifacts"
    index_path = root / "index.json"
    index = read_json(index_path, {"case_id": case_id, "versions": []}) or {"case_id": case_id, "versions": []}
    for existing in index.get("versions", []):
        if existing.get("bundle_sha256") == bundle_sha256:
            return {"ok": True, "stored": True, "deduplicated": True, **existing}

    version = f"{time.strftime('%Y%m%dT%H%M%S')}-{bundle_sha256[:12]}"
    version_dir = root / version
    version_dir.mkdir(parents=True, exist_ok=False)
    dxf_name = f"{case_id}.annotated.dxf"
    ir_name = f"{case_id}.pattern-ir.json"
    sheet_name = f"{case_id}.manufacturing-process-sheet.json"
    (version_dir / dxf_name).write_bytes(dxf_bytes)
    write_json(version_dir / ir_name, pattern_ir)
    write_json(version_dir / sheet_name, process_sheet)
    manifest = {
        "case_id": case_id,
        "version": version,
        "stored_at": now_iso(),
        "generated_at": payload.get("generated_at") or now_iso(),
        "bundle_sha256": bundle_sha256,
        "dxf_sha256": dxf_sha256,
        "dxf_byte_size": len(dxf_bytes),
        "source_origin": payload.get("source_origin") or "unknown",
        "verification": payload.get("verification") or {},
        "artifact": payload.get("artifact") or {},
        "files": {
            "annotated_dxf": dxf_name,
            "pattern_ir": ir_name,
            "process_sheet": sheet_name,
        },
        "storage_path": str(version_dir),
    }
    write_json(version_dir / "manifest.json", manifest)
    index["versions"] = [manifest, *(index.get("versions") or [])][:100]
    index["latest_version"] = version
    write_json(index_path, index)
    write_json(root / "latest.json", manifest)
    return {"ok": True, "stored": True, "deduplicated": False, **manifest}


def append_dxf_upload_log(entry: dict[str, Any]) -> None:
    with DXF_UPLOAD_LOG_LOCK:
        entries = read_json(DXF_UPLOAD_LOG_PATH, [])
        if not isinstance(entries, list):
            entries = []
        entries.append(entry)
        write_json(DXF_UPLOAD_LOG_PATH, entries[-2000:])


def recent_dxf_uploads(limit: int = 100) -> list[dict[str, Any]]:
    entries = read_json(DXF_UPLOAD_LOG_PATH, [])
    if not isinstance(entries, list):
        return []
    safe_limit = min(500, max(1, int(limit or 100)))
    return list(reversed(entries[-safe_limit:]))


def safe_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._\-\u4e00-\u9fff]+", "_", name).strip("._")
    return cleaned or "file"


def case_path(case_id: str) -> Path:
    return CASES_ROOT / safe_name(case_id)


def load_schema() -> dict[str, Any]:
    return read_json(SCHEMA_PATH, {})


def default_annotations() -> dict[str, Any]:
    return {
        "sample": {
            "collector": "unknown",
            "collection_channel": "unknown",
            "category": "unknown",
            "target_gender": "unknown",
            "size_group": "unknown",
            "source": "manual_collection",
            "notes": ""
        },
        "scene": {"usage": [], "review": "pending"},
        "visual_style": {"style_tags": [], "review": "pending"},
        "body_culture": {
            "coverage": "unknown",
            "fit": "unknown",
            "activity": "unknown",
            "visual_focus": "unknown",
            "body_preference": "unknown",
            "fabric_skin_friendliness": "unknown",
            "review": "pending"
        },
        "body_type": {
            "sex_system": "unknown",
            "male_shape": "unknown",
            "female_shape": "unknown",
            "bust_waist_difference_cm": "unknown",
            "review": "pending"
        },
        "silhouette": {"shape": "unknown", "review": "pending"},
        "pattern": {
            "collar_family": "other",
            "shirt_collar": "other",
            "tshirt_collar": "other",
            "sleeve_family": "other",
            "shirt_cuff": "other",
            "tshirt_cuff": "other",
            "front_panel": "other",
            "back_panel": "other",
            "placket": "other",
            "sleeve_piece": "other",
            "hem": "other",
            "review": "pending"
        },
        "fabric": {
            "base_comfort": "unknown",
            "sports_function": "unknown",
            "structure": "unknown",
            "drape": "other",
            "lightness": "unknown",
            "elasticity": "unknown",
            "wrinkle_resistance": "unknown",
            "review": "pending"
        },
        "craft": {"processes": [], "review": "pending"},
        "manufacturing": {
            "seam_allowance_cm": "",
            "cut_quantity_notes": "",
            "construction_notes": "",
            "review": "pending"
        }
    }


def merge_annotations(base: dict[str, Any], update: dict[str, Any]) -> dict[str, Any]:
    for key, value in update.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            merge_annotations(base[key], value)
        else:
            base[key] = value
    return base


def normalize_annotations(annotations: dict[str, Any], schema: dict[str, Any]) -> dict[str, Any]:
    fields = schema.get("fields", {})
    multi_keys = {"usage", "style_tags", "processes"}
    for section, section_fields in fields.items():
        if section == "cad_line" or section not in annotations:
            continue
        if not isinstance(annotations.get(section), dict):
            continue
        for key in section_fields:
            if key not in annotations[section]:
                continue
            value = annotations[section][key]
            if key in multi_keys:
                if value in ("", None, "unknown"):
                    annotations[section][key] = []
                elif not isinstance(value, list):
                    annotations[section][key] = [value]
            else:
                if isinstance(value, list):
                    annotations[section][key] = value[0] if value else "unknown"
    return annotations


def annotation_to_prompt_lines(annotations: dict[str, Any]) -> str:
    lines: list[str] = []
    for section, values in annotations.items():
        if not isinstance(values, dict):
            continue
        for key, value in values.items():
            if key == "review" or value in ("", None, "unknown", "other"):
                continue
            if isinstance(value, list) and not value:
                continue
            lines.append(f"{section}.{key}: {value}")
    return "\n".join(lines)


def is_probably_image(filename: str, content_type: str, content: bytes) -> bool:
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXTS:
        return True
    if content_type.startswith("image/"):
        return True
    return (
        content.startswith(b"\xff\xd8\xff")
        or content.startswith(b"\x89PNG\r\n\x1a\n")
        or content.startswith(b"RIFF")
    )


def file_head(path: Path, limit: int = 16) -> bytes:
    try:
        with path.open("rb") as f:
            return f.read(limit)
    except Exception:
        return b""


def parse_dxf_groups(text: str) -> list[tuple[str, str]]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    groups: list[tuple[str, str]] = []
    i = 0
    while i + 1 < len(lines):
        code = lines[i].strip()
        value = lines[i + 1].strip()
        groups.append((code, value))
        i += 2
    return groups


def grouped_values(tags: list[tuple[str, str]]) -> dict[str, list[str]]:
    values: dict[str, list[str]] = {}
    for code, value in tags:
        values.setdefault(code, []).append(value)
    return values


def first(values: dict[str, list[str]], code: str, default_value: str = "") -> str:
    return values.get(code, [default_value])[0]


def all_floats(values: dict[str, list[str]], code: str) -> list[float]:
    return [to_float(v) for v in values.get(code, [])]


def split_dxf_sections(groups: list[tuple[str, str]]) -> dict[str, list[tuple[str, str]]]:
    sections: dict[str, list[tuple[str, str]]] = {}
    current_name = ""
    current_tags: list[tuple[str, str]] = []
    i = 0
    while i < len(groups):
        code, value = groups[i]
        if code == "0" and value == "SECTION":
            current_name = ""
            current_tags = []
            if i + 1 < len(groups) and groups[i + 1][0] == "2":
                current_name = groups[i + 1][1]
                i += 2
                continue
        if code == "0" and value == "ENDSEC":
            if current_name:
                sections.setdefault(current_name, []).extend(current_tags)
            current_name = ""
            current_tags = []
            i += 1
            continue
        if current_name:
            current_tags.append((code, value))
        i += 1
    return sections


def parse_header(tags: list[tuple[str, str]]) -> dict[str, Any]:
    header: dict[str, Any] = {}
    i = 0
    while i < len(tags):
        code, value = tags[i]
        if code == "9" and value.startswith("$"):
            vals: list[dict[str, str]] = []
            j = i + 1
            while j < len(tags) and tags[j][0] != "9":
                vals.append({"code": tags[j][0], "value": tags[j][1]})
                j += 1
            header[value] = vals[0]["value"] if len(vals) == 1 else vals
            i = j
            continue
        i += 1
    return header


def parse_tables(tags: list[tuple[str, str]]) -> dict[str, Any]:
    tables: dict[str, Any] = {"layers": {}, "linetypes": {}, "styles": {}}
    current_table = ""
    current_record: list[tuple[str, str]] = []

    def flush_record(record_type: str, record_tags: list[tuple[str, str]]) -> None:
        if not record_type or not record_tags:
            return
        values = grouped_values(record_tags)
        name = first(values, "2", "")
        if record_type == "LAYER" and name:
            tables["layers"][name] = {
                "name": name,
                "flags": first(values, "70", ""),
                "color": first(values, "62", ""),
                "true_color": first(values, "420", ""),
                "linetype": first(values, "6", ""),
                "lineweight": first(values, "370", ""),
                "plot_style": first(values, "390", ""),
            }
        elif record_type == "LTYPE" and name:
            tables["linetypes"][name] = {
                "name": name,
                "description": first(values, "3", ""),
                "pattern_length": first(values, "40", ""),
                "elements": values.get("49", []),
            }
        elif record_type == "STYLE" and name:
            tables["styles"][name] = {
                "name": name,
                "font": first(values, "3", ""),
                "bigfont": first(values, "4", ""),
                "height": first(values, "40", ""),
                "width_factor": first(values, "41", ""),
            }

    record_type = ""
    for code, value in tags:
        if code == "0" and value == "TABLE":
            current_table = ""
            current_record = []
            record_type = ""
            continue
        if code == "2" and current_table == "":
            current_table = value
            continue
        if code == "0" and value == "ENDTAB":
            flush_record(record_type, current_record)
            current_table = ""
            current_record = []
            record_type = ""
            continue
        if code == "0" and value in {"LAYER", "LTYPE", "STYLE"}:
            flush_record(record_type, current_record)
            record_type = value
            current_record = [("0", value)]
            continue
        if record_type:
            current_record.append((code, value))
    return tables


def entity_base(values: dict[str, list[str]], typ: str, entity_id: str) -> dict[str, Any]:
    layer = first(values, "8", "0")
    color = first(values, "62", "")
    ltype = first(values, "6", "")
    return {
        "id": entity_id,
        "handle": first(values, "5", ""),
        "entity_type": typ,
        "layer": layer,
        "color": color,
        "true_color": first(values, "420", ""),
        "linetype": ltype,
        "lineweight": first(values, "370", ""),
        "space": first(values, "67", "0"),
        "owner": first(values, "330", ""),
        "semantic": guess_line_semantic(layer, color, ltype, typ),
        "review": "pending",
    }


def tags_to_entity(typ: str, tags: list[tuple[str, str]], entity_id: str, source: str = "modelspace") -> dict[str, Any] | None:
    values = grouped_values(tags)
    item = entity_base(values, typ, entity_id)
    item["source"] = source
    item["raw"] = {k: v[:24] for k, v in values.items() if k not in {"10", "20", "30", "11", "21", "31"}}
    if typ == "LINE":
        item["points"] = [
            [to_float(first(values, "10", "0")), to_float(first(values, "20", "0"))],
            [to_float(first(values, "11", "0")), to_float(first(values, "21", "0"))],
        ]
    elif typ == "LWPOLYLINE":
        xs = all_floats(values, "10")
        ys = all_floats(values, "20")
        bulges = all_floats(values, "42")
        item["points"] = [[x, y] for x, y in zip(xs, ys)]
        item["bulges"] = bulges
        item["widths"] = {"start": all_floats(values, "40"), "end": all_floats(values, "41")}
        item["closed"] = bool(int(first(values, "70", "0") or "0") & 1)
        item["vertex_count"] = int(first(values, "90", str(len(item["points"]))) or len(item["points"]))
    elif typ == "POLYLINE":
        item["points"] = []
        item["closed"] = bool(int(first(values, "70", "0") or "0") & 1)
        item["polyline_flags"] = first(values, "70", "")
    elif typ == "VERTEX":
        item["points"] = [[to_float(first(values, "10", "0")), to_float(first(values, "20", "0"))]]
        item["vertex_flags"] = first(values, "70", "")
        item["bulge"] = to_float(first(values, "42", "0"))
    elif typ in {"CIRCLE", "ARC"}:
        item["center"] = [to_float(first(values, "10", "0")), to_float(first(values, "20", "0"))]
        item["radius"] = to_float(first(values, "40", "0"))
        if typ == "ARC":
            item["start_angle"] = to_float(first(values, "50", "0"))
            item["end_angle"] = to_float(first(values, "51", "0"))
    elif typ == "ELLIPSE":
        item["center"] = [to_float(first(values, "10", "0")), to_float(first(values, "20", "0"))]
        item["major_axis"] = [to_float(first(values, "11", "0")), to_float(first(values, "21", "0"))]
        item["ratio"] = to_float(first(values, "40", "0"))
        item["start_param"] = to_float(first(values, "41", "0"))
        item["end_param"] = to_float(first(values, "42", "0"))
    elif typ in {"TEXT", "MTEXT"}:
        item["position"] = [to_float(first(values, "10", "0")), to_float(first(values, "20", "0"))]
        item["text"] = "\n".join(values.get("1", []) + values.get("3", []))
        item["height"] = to_float(first(values, "40", "0"))
        item["rotation"] = to_float(first(values, "50", "0"))
        item["style"] = first(values, "7", "")
        item["semantic"]["line_type"] = "text"
    elif typ == "SPLINE":
        xs = all_floats(values, "10")
        ys = all_floats(values, "20")
        item["points"] = [[x, y] for x, y in zip(xs, ys)]
        item["degree"] = first(values, "71", "")
        item["spline_flags"] = first(values, "70", "")
        item["knots"] = all_floats(values, "40")
        item["weights"] = all_floats(values, "41")
    elif typ == "INSERT":
        item["block_name"] = first(values, "2", "")
        item["position"] = [to_float(first(values, "10", "0")), to_float(first(values, "20", "0"))]
        item["scale"] = [to_float(first(values, "41", "1"), 1), to_float(first(values, "42", "1"), 1)]
        item["rotation"] = to_float(first(values, "50", "0"))
        item["semantic"]["line_type"] = "auxiliary"
    elif typ == "POINT":
        item["position"] = [to_float(first(values, "10", "0")), to_float(first(values, "20", "0"))]
        item["semantic"]["line_type"] = "drill_hole"
    elif typ in {"HATCH", "SOLID", "TRACE", "3DFACE"}:
        xs = all_floats(values, "10")
        ys = all_floats(values, "20")
        item["points"] = [[x, y] for x, y in zip(xs, ys)]
        item["pattern_name"] = first(values, "2", "")
        item["semantic"]["line_type"] = "internal_structure"
    elif typ in {"DIMENSION", "LEADER", "MLEADER"}:
        item["position"] = [to_float(first(values, "10", "0")), to_float(first(values, "20", "0"))]
        item["text"] = first(values, "1", "")
        item["dimension_type"] = first(values, "70", "")
        item["semantic"]["line_type"] = "auxiliary"
    else:
        xs = all_floats(values, "10")
        ys = all_floats(values, "20")
        if xs and ys:
            item["points"] = [[x, y] for x, y in zip(xs, ys)]
        item["semantic"]["line_type"] = "auxiliary"
    return item


def parse_entity_stream(tags: list[tuple[str, str]], source: str = "modelspace", start_index: int = 0) -> list[dict[str, Any]]:
    entities: list[dict[str, Any]] = []
    current_type = ""
    current_tags: list[tuple[str, str]] = []
    active_polyline: dict[str, Any] | None = None

    def next_id() -> str:
        return f"line_{start_index + len(entities) + 1:04d}"

    def flush_current() -> None:
        nonlocal current_type, current_tags, active_polyline
        if not current_type:
            return
        if current_type == "VERTEX" and active_polyline is not None:
            vertex = tags_to_entity("VERTEX", current_tags, next_id(), source)
            if vertex and vertex.get("points"):
                active_polyline.setdefault("points", []).extend(vertex["points"])
                active_polyline.setdefault("vertex_bulges", []).append(vertex.get("bulge", 0))
        elif current_type == "SEQEND" and active_polyline is not None:
            active_polyline["vertex_count"] = len(active_polyline.get("points", []))
            entities.append(active_polyline)
            active_polyline = None
        else:
            entity = tags_to_entity(current_type, current_tags, next_id(), source)
            if entity:
                if current_type == "POLYLINE":
                    active_polyline = entity
                else:
                    entities.append(entity)
        current_type = ""
        current_tags = []

    for code, value in tags:
        if code == "0":
            flush_current()
            current_type = value
            current_tags = [("0", value)]
        elif current_type:
            current_tags.append((code, value))
    flush_current()
    if active_polyline is not None:
        active_polyline["vertex_count"] = len(active_polyline.get("points", []))
        entities.append(active_polyline)
    return entities


def parse_blocks(tags: list[tuple[str, str]], start_index: int = 0) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    block_entities: list[dict[str, Any]] = []
    blocks: dict[str, Any] = {}
    current_name = ""
    current_tags: list[tuple[str, str]] = []
    in_block = False
    for code, value in tags:
        if code == "0" and value == "BLOCK":
            in_block = True
            current_name = ""
            current_tags = []
            continue
        if code == "0" and value == "ENDBLK":
            entities = parse_entity_stream(current_tags, source=f"block:{current_name}", start_index=start_index + len(block_entities))
            blocks[current_name or f"block_{len(blocks)+1}"] = {"name": current_name, "entity_count": len(entities)}
            block_entities.extend(entities)
            in_block = False
            current_tags = []
            current_name = ""
            continue
        if in_block:
            if code == "2" and not current_name:
                current_name = value
            current_tags.append((code, value))
    return block_entities, blocks


def to_float(value: str, default_value: float = 0.0) -> float:
    try:
        return float(value)
    except Exception:
        return default_value


def decode_dxf_bytes(raw: bytes) -> str:
    candidates: list[tuple[int, str]] = []
    for enc in ("utf-8", "gb18030", "gbk", "big5", "latin1"):
        try:
            text = raw.decode(enc, errors="ignore")
        except Exception:
            continue
        cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
        replacement = text.count("\ufffd")
        candidates.append((cjk * 10 - replacement, text))
    if not candidates:
        return raw.decode("utf-8", errors="ignore")
    return max(candidates, key=lambda item: item[0])[1]


def parse_dxf(path: Path) -> dict[str, Any]:
    try:
        return parse_dxf_with_ezdxf(path)
    except Exception as ezdxf_exc:
        ezdxf_error = str(ezdxf_exc)
    try:
        raw = path.read_bytes()
        text = decode_dxf_bytes(raw)
    except Exception:
        return {"entities": [], "stats": {"error": "failed_to_read"}}

    groups = parse_dxf_groups(text)
    sections = split_dxf_sections(groups)
    header = parse_header(sections.get("HEADER", []))
    tables = parse_tables(sections.get("TABLES", []))
    entities = parse_entity_stream(sections.get("ENTITIES", []))
    block_entities, blocks = parse_blocks(sections.get("BLOCKS", []), start_index=len(entities))
    entities.extend(block_entities)
    if entities:
        return {
            "entities": entities,
            "metadata": {
                "parser": "enhanced_builtin",
                "ezdxf_error": ezdxf_error,
                "header": header,
                "layers": tables.get("layers", {}),
                "linetypes": tables.get("linetypes", {}),
                "styles": tables.get("styles", {}),
                "blocks": blocks,
            },
            "stats": {
                "parser": "enhanced_builtin",
                "entity_count": len(entities),
                "layers": sorted({e.get("layer", "0") for e in entities}),
                "entity_types": sorted({e.get("entity_type", "") for e in entities}),
                "text_count": sum(1 for e in entities if e.get("text")),
                "block_count": len(blocks),
            }
        }

    entities = []
    in_entities = False
    current: dict[str, list[str]] | None = None

    def flush() -> None:
        nonlocal current
        if not current:
            return
        typ = current.get("0", [""])[0]
        layer = current.get("8", ["0"])[0]
        color = current.get("62", [""])[0] if current.get("62") else ""
        ltype = current.get("6", [""])[0] if current.get("6") else ""
        entity_id = f"line_{len(entities) + 1:04d}"
        item: dict[str, Any] = {
            "id": entity_id,
            "entity_type": typ,
            "layer": layer,
            "color": color,
            "linetype": ltype,
            "semantic": guess_line_semantic(layer, color, ltype, typ),
            "review": "pending"
        }
        if typ == "LINE":
            item["points"] = [
                [to_float(current.get("10", ["0"])[0]), to_float(current.get("20", ["0"])[0])],
                [to_float(current.get("11", ["0"])[0]), to_float(current.get("21", ["0"])[0])]
            ]
        elif typ in {"LWPOLYLINE", "POLYLINE"}:
            xs = [to_float(v) for v in current.get("10", [])]
            ys = [to_float(v) for v in current.get("20", [])]
            item["points"] = [[x, y] for x, y in zip(xs, ys)]
            item["closed"] = bool(int(current.get("70", ["0"])[0] or "0") & 1)
        elif typ in {"CIRCLE", "ARC"}:
            item["center"] = [
                to_float(current.get("10", ["0"])[0]),
                to_float(current.get("20", ["0"])[0])
            ]
            item["radius"] = to_float(current.get("40", ["0"])[0])
            if typ == "ARC":
                item["start_angle"] = to_float(current.get("50", ["0"])[0])
                item["end_angle"] = to_float(current.get("51", ["0"])[0])
        elif typ in {"TEXT", "MTEXT"}:
            item["position"] = [
                to_float(current.get("10", ["0"])[0]),
                to_float(current.get("20", ["0"])[0])
            ]
            item["text"] = "\\n".join(current.get("1", []) + current.get("3", []))
            item["semantic"]["line_type"] = "text"
        else:
            current = None
            return
        entities.append(item)
        current = None

    supported = {"LINE", "LWPOLYLINE", "POLYLINE", "CIRCLE", "ARC", "TEXT", "MTEXT"}
    for code, value in groups:
        if code == "2" and value == "ENTITIES":
            in_entities = True
            continue
        if in_entities and code == "0" and value == "ENDSEC":
            flush()
            in_entities = False
            continue
        if not in_entities:
            continue
        if code == "0" and value in supported:
            flush()
            current = {"0": [value]}
            continue
        if current is not None:
            current.setdefault(code, []).append(value)
    flush()

    return {
        "entities": entities,
        "stats": {
            "parser": "legacy_builtin",
            "ezdxf_error": ezdxf_error,
            "entity_count": len(entities),
            "layers": sorted({e.get("layer", "0") for e in entities})
        }
    }


def first_dxf_path(case: dict[str, Any]) -> Path | None:
    cdir = case_path(case["case_id"])
    for paths in case.get("files", {}).values():
        for rel in paths:
            p = cdir / rel
            if p.suffix.lower() == ".dxf" and p.exists() and not p.name.startswith("._"):
                return p
    return None


def dxf_has_mojibake_text(case: dict[str, Any]) -> bool:
    for e in case.get("dxf", {}).get("entities", []):
        text = e.get("text", "")
        if not text:
            continue
        recovered = recover_cad_text(text)
        if recovered != text and any("\u4e00" <= ch <= "\u9fff" for ch in recovered):
            return True
    return False


def ezdxf_vec2(value: Any) -> list[float]:
    try:
        return [float(value.x), float(value.y)]
    except Exception:
        try:
            return [float(value[0]), float(value[1])]
        except Exception:
            return [0.0, 0.0]


def ezdxf_base_entity(e: Any, entity_id: str, source: str = "modelspace") -> dict[str, Any]:
    typ = e.dxftype()
    layer = getattr(e.dxf, "layer", "0")
    color = str(getattr(e.dxf, "color", ""))
    ltype = str(getattr(e.dxf, "linetype", ""))
    item = {
        "id": entity_id,
        "handle": getattr(e.dxf, "handle", ""),
        "entity_type": typ,
        "source": source,
        "layer": layer,
        "color": color,
        "true_color": str(getattr(e.dxf, "true_color", "")),
        "linetype": ltype,
        "lineweight": str(getattr(e.dxf, "lineweight", "")),
        "paperspace": str(getattr(e.dxf, "paperspace", "")),
        "semantic": guess_line_semantic(layer, color, ltype, typ),
        "review": "pending",
    }
    try:
        item["raw_dxf"] = {
            key: str(value)
            for key, value in e.dxf.all_existing_dxf_attribs().items()
            if key not in {"insert", "location", "start", "end", "center"}
        }
    except Exception:
        item["raw_dxf"] = {}
    return item


def ezdxf_entity_to_item(e: Any, entity_id: str, source: str = "modelspace") -> dict[str, Any] | None:
    item = ezdxf_base_entity(e, entity_id, source)
    typ = item["entity_type"]
    try:
        if typ == "LINE":
            item["points"] = [ezdxf_vec2(e.dxf.start), ezdxf_vec2(e.dxf.end)]
        elif typ == "LWPOLYLINE":
            points = []
            bulges = []
            widths_start = []
            widths_end = []
            for p in e.get_points("xyseb"):
                points.append([float(p[0]), float(p[1])])
                widths_start.append(float(p[2]))
                widths_end.append(float(p[3]))
                bulges.append(float(p[4]))
            item["points"] = points
            item["closed"] = bool(e.closed)
            item["bulges"] = bulges
            item["widths"] = {"start": widths_start, "end": widths_end}
            item["vertex_count"] = len(points)
        elif typ in {"POLYLINE", "POLYFACE", "POLYMESH"}:
            points = []
            bulges = []
            try:
                for vertex in e.vertices:
                    points.append(ezdxf_vec2(vertex.dxf.location))
                    bulges.append(float(getattr(vertex.dxf, "bulge", 0)))
            except Exception:
                pass
            item["points"] = points
            item["closed"] = bool(getattr(e, "is_closed", False))
            item["bulges"] = bulges
            item["vertex_count"] = len(points)
        elif typ in {"CIRCLE", "ARC"}:
            item["center"] = ezdxf_vec2(e.dxf.center)
            item["radius"] = float(e.dxf.radius)
            if typ == "ARC":
                item["start_angle"] = float(e.dxf.start_angle)
                item["end_angle"] = float(e.dxf.end_angle)
        elif typ == "ELLIPSE":
            item["center"] = ezdxf_vec2(e.dxf.center)
            item["major_axis"] = ezdxf_vec2(e.dxf.major_axis)
            item["ratio"] = float(e.dxf.ratio)
            item["start_param"] = float(e.dxf.start_param)
            item["end_param"] = float(e.dxf.end_param)
        elif typ in {"TEXT", "MTEXT"}:
            item["position"] = ezdxf_vec2(getattr(e.dxf, "insert", getattr(e.dxf, "align_point", (0, 0))))
            if typ == "MTEXT":
                item["text"] = recover_cad_text(e.plain_text())
            else:
                item["text"] = recover_cad_text(getattr(e.dxf, "text", ""))
            item["raw_text"] = getattr(e.dxf, "text", "") if typ == "TEXT" else e.plain_text()
            item["height"] = float(getattr(e.dxf, "char_height", getattr(e.dxf, "height", 0)) or 0)
            item["rotation"] = float(getattr(e.dxf, "rotation", 0) or 0)
            item["style"] = getattr(e.dxf, "style", "")
            item["semantic"]["line_type"] = "text"
        elif typ == "SPLINE":
            points = []
            try:
                points.extend(ezdxf_vec2(p) for p in e.control_points)
            except Exception:
                pass
            try:
                if not points:
                    points.extend(ezdxf_vec2(p) for p in e.fit_points)
            except Exception:
                pass
            item["points"] = points
            item["degree"] = int(getattr(e.dxf, "degree", 0) or 0)
            item["closed"] = bool(getattr(e, "closed", False))
            item["knots"] = [float(k) for k in getattr(e, "knots", [])]
            item["weights"] = [float(w) for w in getattr(e, "weights", [])]
        elif typ == "POINT":
            item["position"] = ezdxf_vec2(e.dxf.location)
            item["semantic"]["line_type"] = "drill_hole"
        elif typ == "INSERT":
            item["block_name"] = e.dxf.name
            item["position"] = ezdxf_vec2(e.dxf.insert)
            item["scale"] = [float(getattr(e.dxf, "xscale", 1)), float(getattr(e.dxf, "yscale", 1))]
            item["rotation"] = float(getattr(e.dxf, "rotation", 0) or 0)
            item["attribs"] = [
                {"tag": getattr(a.dxf, "tag", ""), "text": recover_cad_text(getattr(a.dxf, "text", "")), "raw_text": getattr(a.dxf, "text", ""), "position": ezdxf_vec2(getattr(a.dxf, "insert", (0, 0)))}
                for a in getattr(e, "attribs", [])
            ]
            item["semantic"]["line_type"] = "auxiliary"
        elif typ == "HATCH":
            item["pattern_name"] = getattr(e.dxf, "pattern_name", "")
            points: list[list[float]] = []
            try:
                for path in e.paths:
                    for edge in getattr(path, "edges", []):
                        if hasattr(edge, "start"):
                            points.append(ezdxf_vec2(edge.start))
                        if hasattr(edge, "end"):
                            points.append(ezdxf_vec2(edge.end))
            except Exception:
                pass
            item["points"] = points
            item["semantic"]["line_type"] = "internal_structure"
        elif typ in {"DIMENSION", "LEADER", "MLEADER"}:
            item["position"] = ezdxf_vec2(getattr(e.dxf, "defpoint", getattr(e.dxf, "insert", (0, 0))))
            item["text"] = recover_cad_text(getattr(e.dxf, "text", ""))
            item["dimension_type"] = str(getattr(e.dxf, "dimtype", ""))
            item["semantic"]["line_type"] = "auxiliary"
        elif typ in {"SOLID", "TRACE", "3DFACE"}:
            points = []
            for name in ("vtx0", "vtx1", "vtx2", "vtx3"):
                if hasattr(e.dxf, name):
                    points.append(ezdxf_vec2(getattr(e.dxf, name)))
            item["points"] = points
            item["semantic"]["line_type"] = "internal_structure"
        else:
            try:
                bbox = e.bbox()
                item["bbox"] = [bbox.extmin.x, bbox.extmin.y, bbox.extmax.x, bbox.extmax.y]
            except Exception:
                pass
            item["semantic"]["line_type"] = "auxiliary"
        return item
    except Exception as exc:
        item["parse_error"] = str(exc)
        return item


def parse_dxf_with_ezdxf(path: Path) -> dict[str, Any]:
    import ezdxf
    from ezdxf import recover

    try:
        doc = ezdxf.readfile(path)
        auditor = None
    except Exception:
        doc, auditor = recover.readfile(path)

    entities: list[dict[str, Any]] = []
    for e in doc.modelspace():
        item = ezdxf_entity_to_item(e, f"line_{len(entities) + 1:04d}")
        if item:
            entities.append(item)
        if e.dxftype() == "INSERT":
            try:
                for ve in e.virtual_entities():
                    item = ezdxf_entity_to_item(ve, f"line_{len(entities) + 1:04d}", source=f"insert:{e.dxf.name}")
                    if item:
                        item["insert_parent"] = getattr(e.dxf, "handle", "")
                        entities.append(item)
            except Exception:
                pass

    layers = {}
    for layer in doc.layers:
        layers[layer.dxf.name] = {
            "name": layer.dxf.name,
            "color": str(layer.dxf.color),
            "true_color": str(getattr(layer.dxf, "true_color", "")),
            "linetype": str(layer.dxf.linetype),
            "lineweight": str(getattr(layer.dxf, "lineweight", "")),
            "is_off": bool(layer.is_off()),
            "is_frozen": bool(layer.is_frozen()),
            "is_locked": bool(layer.is_locked()),
        }
    linetypes = {}
    for lt in doc.linetypes:
        linetypes[lt.dxf.name] = {
            "name": lt.dxf.name,
            "description": getattr(lt.dxf, "description", ""),
            "pattern": str(getattr(lt, "pattern_tags", "")),
        }
    styles = {}
    for style in doc.styles:
        styles[style.dxf.name] = {
            "name": style.dxf.name,
            "font": getattr(style.dxf, "font", ""),
            "bigfont": getattr(style.dxf, "bigfont", ""),
            "height": str(getattr(style.dxf, "height", "")),
            "width": str(getattr(style.dxf, "width", "")),
        }
    blocks = {
        block.name: {"name": block.name, "entity_count": len(block)}
        for block in doc.blocks
    }
    metadata = {
        "parser": "ezdxf",
        "dxfversion": doc.dxfversion,
        "acad_release": ezdxf.lldxf.const.acad_release.get(doc.dxfversion, doc.dxfversion),
        "units": str(doc.header.get("$INSUNITS", "")),
        "encoding": getattr(doc, "encoding", ""),
        "layers": layers,
        "linetypes": linetypes,
        "styles": styles,
        "blocks": blocks,
        "auditor_errors": len(getattr(auditor, "errors", []) or []) if auditor else 0,
    }
    return {
        "entities": entities,
        "metadata": metadata,
        "stats": {
            "parser": "ezdxf",
            "entity_count": len(entities),
            "layers": sorted({e.get("layer", "0") for e in entities}),
            "entity_types": sorted({e.get("entity_type", "") for e in entities}),
            "text_count": sum(1 for e in entities if e.get("text")),
            "block_count": len(blocks),
        },
    }


def guess_line_semantic(layer: str, color: str, ltype: str, entity_type: str) -> dict[str, str]:
    s = f"{layer} {color} {ltype} {entity_type}".lower()
    line_type = "unknown"
    edge = "unknown"
    piece = "unknown"
    if any(k in s for k in ["grain", "纱", "warp"]):
        line_type = "grainline"
    elif any(k in s for k in ["notch", "刀", "剪口"]):
        line_type = "notch"
    elif any(k in s for k in ["seam", "缝份"]):
        line_type = "seam_allowance"
    elif any(k in s for k in ["fold", "对折"]):
        line_type = "fold_line"
    elif entity_type in {"TEXT", "MTEXT"}:
        line_type = "text"
    elif "dash" in s or "hidden" in s or "虚" in s:
        line_type = "internal_structure"

    if any(k in s for k in ["front", "前"]):
        piece = "front_body"
    elif any(k in s for k in ["back", "后"]):
        piece = "back_body"
    elif any(k in s for k in ["sleeve", "袖"]):
        piece = "sleeve"
    elif any(k in s for k in ["collar", "领"]):
        piece = "collar"
    elif any(k in s for k in ["cuff", "袖口", "克夫"]):
        piece = "cuff"

    return {"line_type": line_type, "edge_semantic": edge, "piece_role": piece}


def geometry_bbox(entities: list[dict[str, Any]]) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for e in entities:
        for p in e.get("points", []):
            xs.append(float(p[0]))
            ys.append(float(p[1]))
        if "center" in e:
            r = float(e.get("radius", 0))
            xs.extend([e["center"][0] - r, e["center"][0] + r])
            ys.extend([e["center"][1] - r, e["center"][1] + r])
        if "position" in e:
            xs.append(float(e["position"][0]))
            ys.append(float(e["position"][1]))
    if not xs or not ys:
        return (0, 0, 100, 100)
    return (min(xs), min(ys), max(xs), max(ys))


def entity_points(e: dict[str, Any]) -> list[list[float]]:
    pts = [[float(p[0]), float(p[1])] for p in e.get("points", [])]
    if "center" in e:
        r = float(e.get("radius", 0))
        cx, cy = float(e["center"][0]), float(e["center"][1])
        pts.extend([[cx - r, cy - r], [cx + r, cy + r]])
    if "position" in e:
        pts.append([float(e["position"][0]), float(e["position"][1])])
    return pts


def entity_bbox(e: dict[str, Any]) -> tuple[float, float, float, float]:
    pts = entity_points(e)
    if not pts:
        return (0, 0, 0, 0)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_area(b: tuple[float, float, float, float]) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def bbox_center(b: tuple[float, float, float, float]) -> tuple[float, float]:
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def bbox_contains(outer: tuple[float, float, float, float], inner: tuple[float, float, float, float], pad: float = 0) -> bool:
    return outer[0] - pad <= inner[0] and outer[1] - pad <= inner[1] and outer[2] + pad >= inner[2] and outer[3] + pad >= inner[3]


def entity_length(e: dict[str, Any]) -> float:
    pts = e.get("points", [])
    if len(pts) >= 2:
        total = 0.0
        for a, b in zip(pts, pts[1:]):
            total += ((float(a[0]) - float(b[0])) ** 2 + (float(a[1]) - float(b[1])) ** 2) ** 0.5
        if e.get("closed") and len(pts) > 2:
            total += ((float(pts[-1][0]) - float(pts[0][0])) ** 2 + (float(pts[-1][1]) - float(pts[0][1])) ** 2) ** 0.5
        return total
    if e.get("radius"):
        return 6.28318 * float(e.get("radius", 0))
    return 0.0


def normalize_text(text: str) -> str:
    return re.sub(r"\s+", "", text or "").lower()


def recover_cad_text(text: str) -> str:
    if not text:
        return ""
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    if cjk >= 1:
        return text
    candidates = [text]
    for source_encoding in ("latin1", "cp1252"):
        try:
            raw = text.encode(source_encoding, errors="ignore")
        except Exception:
            continue
        for target_encoding in ("gb18030", "gbk", "big5"):
            try:
                candidates.append(raw.decode(target_encoding, errors="ignore"))
            except Exception:
                pass
    def score(s: str) -> int:
        cjk_score = sum(1 for ch in s if "\u4e00" <= ch <= "\u9fff") * 10
        noise = sum(1 for ch in s if ch in "ÃÂÑÐ�") * 5
        return cjk_score - noise
    return max(candidates, key=score)


def text_piece_role(text: str) -> str:
    s = normalize_text(recover_cad_text(text))
    if any(k in s for k in ["前片", "前幅", "前身", "前中", "前肩", "front"]):
        return "front_body"
    if any(k in s for k in ["后片", "后幅", "后身", "后中", "后侧", "back"]):
        return "back_body"
    if any(k in s for k in ["袖片", "袖子", "sleeve"]):
        return "sleeve"
    if any(k in s for k in ["帽左", "左帽"]) or ("帽" in s and "左" in s):
        return "hood_left"
    if any(k in s for k in ["帽右", "右帽"]) or ("帽" in s and "右" in s):
        return "hood_right"
    if any(k in s for k in ["帽子", "连帽", "hood"]):
        return "hood_left"
    if any(k in s for k in ["袖口罗纹", "罗纹袖口"]) or ("罗纹" in s and "袖" in s):
        return "rib_cuff"
    if any(k in s for k in ["下摆罗纹", "罗纹下摆"]) or ("罗纹" in s and "摆" in s):
        return "rib_hem"
    if any(k in s for k in ["袋鼠", "kangaroo"]):
        return "kangaroo_pocket"
    if any(k in s for k in ["领", "collar"]):
        return "collar"
    if any(k in s for k in ["袖口", "克夫", "cuff"]):
        return "cuff"
    if any(k in s for k in ["门襟", "placket", "拉链"]):
        return "zipper_placket" if "拉链" in s else "placket"
    if any(k in s for k in ["育克", "yoke"]):
        return "yoke"
    if any(k in s for k in ["袋", "pocket"]):
        return "pocket"
    if any(k in s for k in ["包边", "binding"]):
        return "binding"
    if any(k in s for k in ["贴边", "facing"]):
        return "facing"
    if any(k in s for k in ["下摆", "脚口", "hem"]):
        return "hem_band"
    return "unknown"


def text_line_type(text: str) -> str:
    s = normalize_text(recover_cad_text(text))
    if any(k in s for k in ["纱向", "丝绺", "经向", "grain"]):
        return "grainline"
    if any(k in s for k in ["缝份", "seamallowance"]):
        return "seam_allowance"
    if any(k in s for k in ["省", "dart"]):
        return "dart"
    if any(k in s for k in ["褶", "pleat"]):
        return "pleat"
    if any(k in s for k in ["对折", "fold"]):
        return "fold_line"
    if any(k in s for k in ["剪口", "刀口", "notch"]):
        return "notch"
    return "unknown"


def nearest_text_hint(e: dict[str, Any], texts: list[dict[str, Any]], max_dist: float) -> dict[str, Any] | None:
    eb = entity_bbox(e)
    ex, ey = bbox_center(eb)
    best: tuple[float, dict[str, Any]] | None = None
    for t in texts:
        tb = entity_bbox(t)
        tx, ty = bbox_center(tb)
        dist = ((ex - tx) ** 2 + (ey - ty) ** 2) ** 0.5
        if dist <= max_dist and (best is None or dist < best[0]):
            best = (dist, t)
    return best[1] if best else None


def cluster_pattern_pieces(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    geom = [e for e in entities if e.get("entity_type") not in {"TEXT", "MTEXT"} and entity_points(e)]
    if not geom:
        return []
    all_bbox = geometry_bbox(geom)
    scale = max(all_bbox[2] - all_bbox[0], all_bbox[3] - all_bbox[1], 1)
    closed = []
    for e in geom:
        b = entity_bbox(e)
        area = bbox_area(b)
        if e.get("closed") and area > scale * scale * 0.0008:
            closed.append((e, b, area))
    closed.sort(key=lambda item: item[2], reverse=True)
    pieces: list[dict[str, Any]] = []
    for e, b, area in closed:
        if any(bbox_contains(p["bbox"], b, pad=scale * 0.01) for p in pieces):
            continue
        pieces.append({"id": f"piece_{len(pieces) + 1:03d}", "bbox": b, "seed": e.get("id"), "role": "unknown"})
    if not pieces:
        return []
    for e in geom:
        b = entity_bbox(e)
        owners = [p for p in pieces if bbox_contains(p["bbox"], b, pad=scale * 0.015)]
        if owners:
            owner = min(owners, key=lambda p: bbox_area(p["bbox"]))
            e["piece_cluster"] = owner["id"]
    return pieces


def cluster_connected_boundary_pieces(entities: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按首尾端点连通聚类闭合裁片（对齐前端 clusterClosedPieces）。"""
    candidates: list[dict[str, Any]] = []
    for entity in entities:
        if entity.get("entity_type") in {"TEXT", "MTEXT"}:
            continue
        pts = entity_points(entity)
        if len(pts) < 2:
            continue
        candidates.append(entity)
    if not candidates:
        return []
    all_bbox = geometry_bbox(candidates)
    width = max(float(all_bbox[2]) - float(all_bbox[0]), 1e-6)
    height = max(float(all_bbox[3]) - float(all_bbox[1]), 1e-6)
    tolerance = max((width ** 2 + height ** 2) ** 0.5 * 0.0025, 0.01)
    parent: dict[str, str] = {}
    endpoint_by_key: dict[str, str] = {}
    node_degree: dict[str, int] = {}
    entity_node_keys: dict[str, list[str]] = {}

    def id_of(entity: dict[str, Any]) -> str:
        return str(entity.get("id") or entity.get("dxf_entity_id") or "")

    def find(node: str) -> str:
        root = parent.get(node, node)
        while parent.get(root, root) != root:
            root = parent[root]
        parent[node] = root
        return root

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    def point_key(pt: tuple[float, float]) -> str:
        return f"{round(pt[0] / tolerance)}:{round(pt[1] / tolerance)}"

    for entity in candidates:
        eid = id_of(entity)
        if not eid:
            continue
        parent[eid] = eid
        pts = entity_points(entity)
        keys = [point_key((float(pts[0][0]), float(pts[0][1]))), point_key((float(pts[-1][0]), float(pts[-1][1])))]
        entity_node_keys[eid] = keys
        for key in keys:
            node_degree[key] = node_degree.get(key, 0) + 1
            previous = endpoint_by_key.get(key)
            if previous:
                union(eid, previous)
            else:
                endpoint_by_key[key] = eid

    groups: dict[str, list[dict[str, Any]]] = {}
    for entity in candidates:
        eid = id_of(entity)
        if not eid:
            continue
        root = find(eid)
        groups.setdefault(root, []).append(entity)

    pieces: list[dict[str, Any]] = []
    for index, items in enumerate(groups.values(), start=1):
        ids = [id_of(item) for item in items if id_of(item)]
        group_bbox = geometry_bbox(items)
        node_keys = {key for eid in ids for key in entity_node_keys.get(eid, [])}
        has_open = any(node_degree.get(key, 0) == 1 for key in node_keys)
        has_closed_poly = False
        for item in items:
            pts = entity_points(item)
            if len(pts) > 2:
                dist = ((float(pts[0][0]) - float(pts[-1][0])) ** 2 + (float(pts[0][1]) - float(pts[-1][1])) ** 2) ** 0.5
                if dist <= tolerance:
                    has_closed_poly = True
                    break
        closed = has_closed_poly or (len(items) >= 3 and not has_open)
        if not closed:
            continue
        piece_id = f"piece_{index:03d}"
        for item in items:
            item["piece_cluster"] = piece_id
        pieces.append({
            "id": piece_id,
            "bbox": group_bbox,
            "role": "unknown",
            "entities": items,
            "source_entity_ids": ids,
        })
    pieces.sort(key=lambda item: bbox_area(item.get("bbox", (0, 0, 0, 0))), reverse=True)
    return pieces


def enrich_piece_roles_by_geometry(pieces: list[dict[str, Any]]) -> None:
    if not pieces:
        return
    enriched: list[tuple[dict[str, Any], float, float, float, float]] = []
    for piece in pieces:
        b = piece.get("bbox", (0, 0, 0, 0))
        width = max(float(b[2]) - float(b[0]), 1e-6)
        height = max(float(b[3]) - float(b[1]), 1e-6)
        area = width * height
        aspect = width / height
        enriched.append((piece, width, height, area, aspect))

    max_area = max(item[3] for item in enriched) or 1.0
    body_like = [item for item in enriched if item[3] >= max_area * 0.35 and item[2] >= item[1] * 0.85]
    sleeve_like = [
        item for item in enriched
        if item[0] not in [x[0] for x in body_like] and item[3] >= max_area * 0.08 and item[4] >= 1.25
    ]
    band_like = [
        item for item in enriched
        if item[0] not in [x[0] for x in body_like] and item[0] not in [x[0] for x in sleeve_like] and (item[4] >= 2.4 or item[3] < max_area * 0.12)
    ]

    def _neckline_depth(piece: dict[str, Any]) -> float:
        # 用顶部中段下凹深度近似领口：更深 → 前片。
        entities = piece.get("entities") or piece.get("boundary_entities") or []
        pts: list[tuple[float, float]] = []
        for entity in entities:
            geometry = entity.get("geometry") if isinstance(entity.get("geometry"), dict) else {}
            raw_pts = geometry.get("points") or entity.get("points") or []
            for point in raw_pts:
                if isinstance(point, (list, tuple)) and len(point) >= 2:
                    try:
                        pts.append((float(point[0]), float(point[1])))
                    except (TypeError, ValueError):
                        continue
        if len(pts) < 6:
            return 0.0
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        width = max(max_x - min_x, 1e-6)
        height = max(max_y - min_y, 1e-6)
        shoulder_band = max_y - height * 0.2
        neck_search_floor = max_y - height * 0.6
        shoulder_pts = [p for p in pts if p[1] >= shoulder_band]
        if len(shoulder_pts) < 2:
            return 0.0
        center_min = min_x + width * 0.22
        center_max = max_x - width * 0.22
        center_neck = [p for p in pts if center_min <= p[0] <= center_max and p[1] >= neck_search_floor]
        if not center_neck:
            return 0.0
        shoulder_y = max(p[1] for p in shoulder_pts)
        neck_y = min(p[1] for p in center_neck)
        return max(0.0, shoulder_y - neck_y) / height

    body_like.sort(key=lambda item: (-_neckline_depth(item[0]), -item[3]))
    if len(body_like) >= 2:
        deep, shallow = body_like[0][0], body_like[1][0]
        deep_depth = _neckline_depth(deep)
        shallow_depth = _neckline_depth(shallow)
        if deep_depth - shallow_depth >= 0.015 and deep_depth >= 0.03:
            deep["role"] = "front_body"
            deep["role_confidence"] = 0.72
            deep["role_reason"] = "deeper neckline => front_body"
            shallow["role"] = "back_body"
            shallow["role_confidence"] = 0.72
            shallow["role_reason"] = "shallower neckline => back_body"
        else:
            for idx, (piece, *_rest) in enumerate(body_like[:2]):
                if piece.get("role", "unknown") == "unknown":
                    piece["role"] = "front_body" if idx == 0 else "back_body"
                    piece["role_confidence"] = 0.4
                    piece["role_reason"] = "geometry body-like pair fallback"
    elif body_like:
        piece = body_like[0][0]
        if piece.get("role", "unknown") == "unknown":
            piece["role"] = "front_body"
            piece["role_confidence"] = 0.4
            piece["role_reason"] = "geometry single body-like"

    for piece, *_rest in sleeve_like:
        if piece.get("role", "unknown") == "unknown":
            piece["role"] = "sleeve"
            piece["role_confidence"] = 0.42
            piece["role_reason"] = "geometry wide sleeve-like"

    for idx, (piece, *_rest) in enumerate(sorted(band_like, key=lambda item: item[3], reverse=True)):
        if piece.get("role", "unknown") != "unknown":
            continue
        piece["role"] = "collar" if idx == 0 else "binding"
        piece["role_confidence"] = 0.35
        piece["role_reason"] = "geometry narrow band-like"


def entity_boundary_position(entity: dict[str, Any], piece: dict[str, Any], tol: float) -> set[str]:
    eb = entity_bbox(entity)
    pb = piece.get("bbox", (0, 0, 0, 0))
    ecx, ecy = bbox_center(eb)
    positions: set[str] = set()
    if abs(ecy - pb[3]) <= tol or eb[3] >= pb[3] - tol:
        positions.add("top")
    if abs(ecy - pb[1]) <= tol or eb[1] <= pb[1] + tol:
        positions.add("bottom")
    if abs(ecx - pb[0]) <= tol or eb[0] <= pb[0] + tol:
        positions.add("left")
    if abs(ecx - pb[2]) <= tol or eb[2] >= pb[2] - tol:
        positions.add("right")
    return positions


def infer_edge_semantic_from_geometry(entity: dict[str, Any], piece: dict[str, Any], scale: float) -> str:
    role = piece.get("role", "unknown")
    pb = piece.get("bbox", (0, 0, 0, 0))
    eb = entity_bbox(entity)
    width = max(float(pb[2]) - float(pb[0]), 1e-6)
    height = max(float(pb[3]) - float(pb[1]), 1e-6)
    ecx, ecy = bbox_center(eb)
    nx = (ecx - float(pb[0])) / width
    ny = (ecy - float(pb[1])) / height
    pos = entity_boundary_position(entity, piece, tol=max(scale * 0.006, min(width, height) * 0.035))

    if role in {"front_body", "back_body"}:
        if "bottom" in pos:
            return "hem"
        if "top" in pos and 0.28 <= nx <= 0.72:
            return "neckline"
        if "top" in pos:
            return "shoulder"
        if ("left" in pos or "right" in pos) and ny >= 0.55:
            return "side_seam"
        if "left" in pos or "right" in pos:
            return "armhole"
    if role == "sleeve":
        if "top" in pos:
            return "sleeve_cap"
        if "bottom" in pos:
            return "cuff_edge"
        if "left" in pos or "right" in pos:
            return "underarm"
    if role == "collar":
        return "collar_edge"
    if role in {"cuff", "hem_band", "binding"}:
        return "cuff_edge" if role == "cuff" else "hem"
    return "unknown"


def entity_near_piece_boundary(entity: dict[str, Any], piece: dict[str, Any], scale: float) -> bool:
    return bool(entity_boundary_position(entity, piece, tol=max(scale * 0.006, 2.0)))


def auto_annotate_cad(case: dict[str, Any]) -> dict[str, Any]:
    entities = case.get("dxf", {}).get("entities", [])
    if not entities:
        return {"updated": 0, "pieces": [], "texts": []}
    all_bbox = geometry_bbox(entities)
    scale = max(all_bbox[2] - all_bbox[0], all_bbox[3] - all_bbox[1], 1)
    texts = [e for e in entities if e.get("entity_type") in {"TEXT", "MTEXT"} or e.get("text")]
    pieces = cluster_pattern_pieces(entities)
    piece_by_id = {p["id"]: p for p in pieces}
    for text_entity in texts:
        role = text_piece_role(text_entity.get("text", ""))
        if role == "unknown":
            continue
        tb = entity_bbox(text_entity)
        for p in pieces:
            if bbox_contains(p["bbox"], tb, pad=scale * 0.02):
                p["role"] = role
                break
    enrich_piece_roles_by_geometry(pieces)

    updated = 0
    for e in entities:
        sem = e.setdefault("semantic", {})
        previous = dict(sem)
        typ = e.get("entity_type", "")
        b = entity_bbox(e)
        length = entity_length(e)
        area = bbox_area(b)
        aspect = max((b[2] - b[0]) / max(b[3] - b[1], 1e-6), (b[3] - b[1]) / max(b[2] - b[0], 1e-6))
        confidence = 0.35
        reason: list[str] = []

        layer_guess = guess_line_semantic(e.get("layer", ""), e.get("color", ""), e.get("linetype", ""), typ)
        if layer_guess.get("line_type") != "unknown":
            sem["line_type"] = layer_guess["line_type"]
            confidence = max(confidence, 0.7)
            reason.append("layer/color/linetype")
        if layer_guess.get("piece_role") != "unknown":
            sem["piece_role"] = layer_guess["piece_role"]
            confidence = max(confidence, 0.65)
            reason.append("layer piece text")

        if typ in {"TEXT", "MTEXT"}:
            sem["line_type"] = "text"
            role = text_piece_role(e.get("text", ""))
            lt = text_line_type(e.get("text", ""))
            if role != "unknown":
                sem["piece_role"] = role
            if lt != "unknown":
                sem["edge_semantic"] = lt
            confidence = 0.95
            reason.append("dxf text")
        else:
            cluster = e.get("piece_cluster")
            if cluster and piece_by_id.get(cluster, {}).get("role") != "unknown":
                sem["piece_role"] = piece_by_id[cluster]["role"]
                confidence = max(confidence, piece_by_id[cluster].get("role_confidence", 0.72))
                reason.append(piece_by_id[cluster].get("role_reason", "inside named piece"))
            hint = nearest_text_hint(e, texts, max_dist=scale * 0.08)
            if hint:
                role = text_piece_role(hint.get("text", ""))
                lt = text_line_type(hint.get("text", ""))
                if sem.get("piece_role", "unknown") == "unknown" and role != "unknown":
                    sem["piece_role"] = role
                    confidence = max(confidence, 0.58)
                    reason.append("near text role")
                if sem.get("line_type", "unknown") == "unknown" and lt != "unknown":
                    sem["line_type"] = lt
                    confidence = max(confidence, 0.58)
                    reason.append("near text line")

            if sem.get("line_type", "unknown") == "unknown":
                piece = piece_by_id.get(e.get("piece_cluster", ""))
                if piece and entity_near_piece_boundary(e, piece, scale) and length > scale * 0.01:
                    sem["line_type"] = "outer_contour"
                    confidence = max(confidence, 0.62)
                    reason.append("near piece boundary")
                elif e.get("closed") and area > scale * scale * 0.0008:
                    sem["line_type"] = "outer_contour"
                    confidence = max(confidence, 0.78)
                    reason.append("closed large contour")
                elif typ == "CIRCLE" and float(e.get("radius", 0)) < scale * 0.012:
                    sem["line_type"] = "drill_hole"
                    confidence = max(confidence, 0.7)
                    reason.append("small circle")
                elif length < scale * 0.018:
                    sem["line_type"] = "notch"
                    confidence = max(confidence, 0.55)
                    reason.append("short segment")
                elif aspect > 18:
                    sem["line_type"] = "grainline"
                    confidence = max(confidence, 0.5)
                    reason.append("very long straight/narrow")
                elif cluster:
                    sem["line_type"] = "internal_structure"
                    confidence = max(confidence, 0.48)
                    reason.append("inside piece")
                else:
                    sem["line_type"] = "auxiliary"
                    confidence = max(confidence, 0.4)
                    reason.append("outside pieces")

            if sem.get("edge_semantic", "unknown") == "unknown":
                text = normalize_text((hint or {}).get("text", ""))
                if "袖窿" in text:
                    sem["edge_semantic"] = "armhole"
                    confidence = max(confidence, 0.65)
                elif "领" in text:
                    sem["edge_semantic"] = "neckline" if sem.get("piece_role") in {"front_body", "back_body"} else "collar_edge"
                    confidence = max(confidence, 0.62)
                elif "下摆" in text or "脚口" in text:
                    sem["edge_semantic"] = "hem"
                    confidence = max(confidence, 0.62)
                elif "肩" in text:
                    sem["edge_semantic"] = "shoulder"
                    confidence = max(confidence, 0.62)
                else:
                    piece = piece_by_id.get(e.get("piece_cluster", ""))
                    if piece and sem.get("line_type") in {"outer_contour", "fold_line", "internal_structure"}:
                        inferred_edge = infer_edge_semantic_from_geometry(e, piece, scale)
                        if inferred_edge != "unknown":
                            sem["edge_semantic"] = inferred_edge
                            confidence = max(confidence, 0.52)
                            reason.append("geometry edge position")

        e["auto_confidence"] = round(confidence, 2)
        e["auto_reason"] = "；".join(reason) or "fallback heuristic"
        if e.get("review") != "approved":
            e["review"] = "pending" if confidence < 0.82 else "approved"
        if sem != previous:
            updated += 1

    case["dxf"]["pieces"] = pieces
    case["quality"] = quality_report(case)
    case["updated_at"] = now_iso()
    return {
        "updated": updated,
        "pieces": pieces,
        "texts": [{"id": t.get("id"), "text": t.get("text", ""), "position": t.get("position")} for t in texts],
    }


def seam_endpoint_from_entity(entity: dict[str, Any]) -> dict[str, Any]:
    sem = entity.get("semantic", {}) or {}
    return {
        "line_ids": [entity.get("id")],
        "piece_role": sem.get("piece_role", "unknown"),
        "edge_semantic": sem.get("edge_semantic", "unknown"),
        "line_type": sem.get("line_type", "unknown"),
        "layer": entity.get("layer", ""),
    }


def entity_match_for_seam(entity: dict[str, Any], piece_roles: set[str], edge_semantics: set[str]) -> bool:
    sem = entity.get("semantic", {}) or {}
    if sem.get("line_type") not in {"outer_contour", "fold_line", "internal_structure"}:
        return False
    return sem.get("piece_role") in piece_roles and sem.get("edge_semantic") in edge_semantics


def auto_generate_seam_candidates(case: dict[str, Any]) -> dict[str, Any]:
    entities = case.get("dxf", {}).get("entities", []) or []
    if not entities:
        return {"created": 0, "seams": []}
    original_seams = case.setdefault("dxf", {}).setdefault("seams", [])
    manual_seams = [seam for seam in original_seams if seam.get("source") != "auto_candidate"]

    def seam_key(relation_type: str, a_ids: list[str], b_ids: list[str]) -> tuple[str, tuple[tuple[str, ...], tuple[str, ...]]]:
        left = tuple(sorted(str(x) for x in a_ids))
        right = tuple(sorted(str(x) for x in b_ids))
        return (relation_type, tuple(sorted([left, right])))

    existing_keys = {
        seam_key(
            seam.get("type", "other"),
            (seam.get("edge_a", {}) or {}).get("line_ids", []),
            (seam.get("edge_b", {}) or {}).get("line_ids", []),
        )
        for seam in manual_seams
    }

    def candidates(piece_roles: set[str], edge_semantics: set[str]) -> list[dict[str, Any]]:
        rows = [e for e in entities if entity_match_for_seam(e, piece_roles, edge_semantics)]
        return sorted(rows, key=lambda e: (-(e.get("auto_confidence") or 0), -entity_length(e)))[:12]

    relation_specs = [
        ("shoulder", {"front_body"}, {"shoulder"}, {"back_body"}, {"shoulder"}),
        ("side_seam", {"front_body"}, {"side_seam"}, {"back_body"}, {"side_seam"}),
        ("sleeve_to_armhole", {"sleeve"}, {"sleeve_cap"}, {"front_body", "back_body"}, {"armhole"}),
        ("collar_to_neckline", {"collar", "binding"}, {"collar_edge"}, {"front_body", "back_body"}, {"neckline"}),
        ("cuff_to_sleeve", {"cuff"}, {"cuff_edge"}, {"sleeve"}, {"cuff_edge", "underarm"}),
        ("hem_to_body", {"hem_band", "binding"}, {"hem"}, {"front_body", "back_body"}, {"hem"}),
    ]

    created: list[dict[str, Any]] = []
    for relation_type, a_roles, a_edges, b_roles, b_edges in relation_specs:
        a_rows = candidates(a_roles, a_edges)
        b_rows = candidates(b_roles, b_edges)
        for a in a_rows[:4]:
            for b in b_rows[:4]:
                if a.get("id") == b.get("id"):
                    continue
                key = seam_key(relation_type, [a.get("id")], [b.get("id")])
                if key in existing_keys:
                    continue
                seam = {
                    "id": f"seam_auto_{len(created) + 1:04d}",
                    "type": relation_type,
                    "edge_a": seam_endpoint_from_entity(a),
                    "edge_b": seam_endpoint_from_entity(b),
                    "gather_ratio": None,
                    "review": "pending",
                    "source": "auto_candidate",
                    "confidence": round(min(a.get("auto_confidence") or 0.5, b.get("auto_confidence") or 0.5), 2),
                }
                created.append(seam)
                existing_keys.add(key)
                break
            if created and len(created) >= 60:
                break
    case["dxf"]["seams"] = manual_seams + created
    case["updated_at"] = now_iso()
    return {
        "created": len(created),
        "removed_old_auto": len(original_seams) - len(manual_seams),
        "manual_kept": len(manual_seams),
        "seams": created,
    }


def svg_visible_entities(entities: list[dict[str, Any]], preview: bool = True) -> list[dict[str, Any]]:
    if not preview:
        return entities
    visible: list[dict[str, Any]] = []
    seen_text: set[tuple[int, int, str]] = set()
    all_bbox = geometry_bbox(entities)
    scale = max(all_bbox[2] - all_bbox[0], all_bbox[3] - all_bbox[1], 1)
    for e in entities:
        typ = e.get("entity_type", "")
        if typ == "POINT":
            continue
        if typ in {"TEXT", "MTEXT"} or e.get("text"):
            text = (e.get("text") or "").strip()
            if not text or text.upper() in {"TEXT", "PIECE NAME:", "SIZE: M", "ANNOTATION:", "QUANTITY: 1", "QUANTITY: 2", "MATERIAL:", "MATERIAL: A"}:
                continue
            useful_text = any(k in text for k in ["前", "后", "袖", "领", "肩", "中", "侧", "省", "褶", "刀眼", "剪口", "下摆", "门襟", "罗纹", "包边"])
            mostly_ascii_noise = sum(1 for ch in text if ord(ch) < 128) >= max(3, len(text) * 0.65)
            has_replacement_noise = any(ch in text for ch in ["�", "Ã", "Â", "Ñ", "Ð"])
            if not useful_text and (mostly_ascii_noise or has_replacement_noise):
                continue
            x, y = bbox_center(entity_bbox(e))
            key = (round(x / max(scale, 1) * 200), round(y / max(scale, 1) * 200), text[:24])
            if key in seen_text:
                continue
            seen_text.add(key)
        if e.get("points") and len(e.get("points", [])) == 1:
            continue
        visible.append(e)
    return visible


def render_svg(entities: list[dict[str, Any]], preview: bool = True) -> str:
    draw_entities = svg_visible_entities(entities, preview=preview)
    min_x, min_y, max_x, max_y = geometry_bbox(draw_entities or entities)
    w = max(max_x - min_x, 1)
    h = max(max_y - min_y, 1)
    pad = max(w, h) * 0.05
    vb = f"{min_x - pad} {-max_y - pad} {w + pad * 2} {h + pad * 2}"
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" fill="none" stroke-linecap="round" stroke-linejoin="round" shape-rendering="geometricPrecision">',
        '<rect x="{}" y="{}" width="{}" height="{}" fill="#050505"/>'.format(min_x - pad, -max_y - pad, w + pad * 2, h + pad * 2)
    ]
    color_map = {
        "outer_contour": "#f5a524",
        "seam_allowance": "#f5f5f5",
        "internal_structure": "#2f80ed",
        "grainline": "#34d399",
        "notch": "#ef4444",
        "fold_line": "#a78bfa",
        "text": "#e5e7eb",
        "unknown": "#22c55e"
    }
    for e in draw_entities:
        lt = e.get("semantic", {}).get("line_type", "unknown")
        stroke = color_map.get(lt, "#22c55e")
        opacity = "0.24" if lt in {"auxiliary", "text"} else "0.9"
        width = "0.35" if lt in {"auxiliary", "text"} else "0.55"
        eid = e.get("id", "")
        if e.get("points"):
            pts = " ".join(f"{x},{-y}" for x, y in e["points"])
            if len(e["points"]) == 2:
                (x1, y1), (x2, y2) = e["points"]
                parts.append(f'<line id="{eid}" x1="{x1}" y1="{-y1}" x2="{x2}" y2="{-y2}" stroke="{stroke}" stroke-width="{width}" opacity="{opacity}" vector-effect="non-scaling-stroke"/>')
            else:
                close = " Z" if e.get("closed") else ""
                parts.append(f'<polyline id="{eid}" points="{pts}" stroke="{stroke}" stroke-width="{width}" opacity="{opacity}" vector-effect="non-scaling-stroke"/>')
                if close:
                    parts[-1] = parts[-1].replace("/>", f' data-closed="true"/>')
        elif e.get("center"):
            cx, cy = e["center"]
            r = e.get("radius", 1)
            parts.append(f'<circle id="{eid}" cx="{cx}" cy="{-cy}" r="{r}" stroke="{stroke}" stroke-width="{width}" opacity="{opacity}" vector-effect="non-scaling-stroke"/>')
        elif e.get("position"):
            x, y = e["position"]
            text = escape_xml(e.get("text", "TEXT"))
            font_size = max((w + h) / 2 * 0.006, 4)
            parts.append(f'<text id="{eid}" x="{x}" y="{-y}" fill="{stroke}" font-size="{font_size:.2f}" opacity="0.45" stroke="none">{text}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def dxf_layer_for_entity(entity: dict[str, Any]) -> str:
    semantic = entity.get("semantic", {}) or {}
    line_type = semantic.get("line_type") or "unknown"
    edge_semantic = semantic.get("edge_semantic") or "unknown"
    if line_type == "outer_contour":
        return "AI4M_OUTER_CONTOUR"
    if line_type == "seam_allowance":
        return "AI4M_SEAM_ALLOWANCE"
    if line_type == "grainline":
        return "AI4M_GRAINLINE"
    if line_type == "notch":
        return "AI4M_NOTCH"
    if line_type in {"text", "annotation"} or entity.get("text"):
        return "AI4M_TEXT"
    if edge_semantic not in {"", None, "unknown"}:
        return "AI4M_EDGE_SEMANTIC"
    if line_type in {"internal_structure", "fold_line", "dart", "pleat"}:
        return "AI4M_STRUCTURE"
    return "AI4M_AUXILIARY"


def annotated_label_for_entity(entity: dict[str, Any]) -> str:
    semantic = entity.get("semantic", {}) or {}
    parts = [
        semantic.get("piece_role", ""),
        semantic.get("edge_semantic", ""),
        semantic.get("line_type", ""),
    ]
    label = " / ".join(p for p in parts if p and p != "unknown")
    if entity.get("text"):
        text = recover_cad_text(str(entity.get("text", ""))).strip()
        if text:
            label = f"{label} | {text}" if label else text
    return label[:80]


def seam_endpoint_center(seam_endpoint: dict[str, Any], entity_by_id: dict[str, dict[str, Any]]) -> tuple[float, float] | None:
    points: list[tuple[float, float]] = []
    for line_id in seam_endpoint.get("line_ids", []) or []:
        entity = entity_by_id.get(str(line_id))
        if not entity:
            continue
        points.append(bbox_center(entity_bbox(entity)))
    if not points:
        return None
    return (
        sum(p[0] for p in points) / len(points),
        sum(p[1] for p in points) / len(points),
    )


def write_annotated_dxf(case: dict[str, Any]) -> Path:
    try:
        import ezdxf  # type: ignore
    except Exception as exc:
        original = first_dxf_path(case)
        if original:
            return original
        raise RuntimeError("ezdxf is required to export annotated DXF") from exc

    case_id = case.get("case_id", "case")
    out = case_path(case_id) / "annotated.dxf"
    entities = case.get("dxf", {}).get("entities", []) or []
    doc = ezdxf.new("R2010")
    try:
        doc.header["$DWGCODEPAGE"] = "ANSI_936"
    except Exception:
        pass
    msp = doc.modelspace()

    layer_defs = {
        "AI4M_OUTER_CONTOUR": 30,
        "AI4M_SEAM_ALLOWANCE": 7,
        "AI4M_GRAINLINE": 3,
        "AI4M_NOTCH": 1,
        "AI4M_STRUCTURE": 5,
        "AI4M_EDGE_SEMANTIC": 4,
        "AI4M_AUXILIARY": 8,
        "AI4M_TEXT": 7,
        "AI4M_LABELS": 2,
        "AI4M_SEAM_RELATION": 6,
    }
    for layer_name, color in layer_defs.items():
        if layer_name not in doc.layers:
            doc.layers.add(layer_name, color=color)

    bbox = geometry_bbox(entities)
    scale = max(bbox[2] - bbox[0], bbox[3] - bbox[1], 1)
    label_height = max(scale * 0.006, 2.5)

    for entity in entities:
        typ = entity.get("entity_type", "")
        layer = dxf_layer_for_entity(entity)
        attribs = {"layer": layer}
        points = entity.get("points") or []
        try:
            if len(points) >= 2:
                xy = [(float(p[0]), float(p[1])) for p in points]
                if len(xy) == 2 and not entity.get("closed"):
                    msp.add_line(xy[0], xy[1], dxfattribs=attribs)
                else:
                    msp.add_lwpolyline(xy, close=bool(entity.get("closed")), dxfattribs=attribs)
            elif typ == "CIRCLE" and entity.get("center") and entity.get("radius"):
                center = (float(entity["center"][0]), float(entity["center"][1]))
                msp.add_circle(center, float(entity.get("radius", 0)), dxfattribs=attribs)
            elif typ == "ARC" and entity.get("center") and entity.get("radius"):
                center = (float(entity["center"][0]), float(entity["center"][1]))
                msp.add_arc(
                    center,
                    float(entity.get("radius", 0)),
                    float(entity.get("start_angle", 0)),
                    float(entity.get("end_angle", 360)),
                    dxfattribs=attribs,
                )
            elif entity.get("position") and entity.get("text"):
                x, y = float(entity["position"][0]), float(entity["position"][1])
                text = recover_cad_text(str(entity.get("text", "")))
                text_entity = msp.add_text(text[:160], dxfattribs={"layer": "AI4M_TEXT", "height": label_height})
                text_entity.dxf.insert = (x, y)
        except Exception:
            continue

    labeled = 0
    for entity in entities:
        label = annotated_label_for_entity(entity)
        if not label:
            continue
        semantic = entity.get("semantic", {}) or {}
        if (
            semantic.get("piece_role") in {"", None, "unknown"}
            and semantic.get("edge_semantic") in {"", None, "unknown"}
            and semantic.get("line_type") in {"", None, "unknown", "auxiliary"}
            and not entity.get("text")
        ):
            continue
        x, y = bbox_center(entity_bbox(entity))
        try:
            text_entity = msp.add_text(label, dxfattribs={"layer": "AI4M_LABELS", "height": label_height})
            text_entity.dxf.insert = (x, y)
            labeled += 1
        except Exception:
            pass
        if labeled >= 350:
            break

    entity_by_id = {str(e.get("id")): e for e in entities}
    for seam in case.get("dxf", {}).get("seams", []) or []:
        a = seam_endpoint_center(seam.get("edge_a", {}) or {}, entity_by_id)
        b = seam_endpoint_center(seam.get("edge_b", {}) or {}, entity_by_id)
        if not a or not b:
            continue
        try:
            msp.add_line(a, b, dxfattribs={"layer": "AI4M_SEAM_RELATION"})
            mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
            label = f"seam:{seam.get('type', 'other')} {seam.get('review', 'pending')}"
            text_entity = msp.add_text(label, dxfattribs={"layer": "AI4M_SEAM_RELATION", "height": label_height})
            text_entity.dxf.insert = (mx, my)
        except Exception:
            continue

    out.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(out)
    return out


def escape_xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def heuristic_annotation(text: str) -> dict[str, Any]:
    lower = text.lower()
    ann = default_annotations()
    if any(k in lower for k in ["polo", "翻领t", "polo领"]):
        ann["sample"]["category"] = "polo"
        ann["pattern"]["collar_family"] = "tshirt_collar"
        ann["pattern"]["tshirt_collar"] = "polo_collar"
    elif any(k in lower for k in ["衬衫", "shirt", "blouse"]):
        ann["sample"]["category"] = "shirt" if "blouse" not in lower else "blouse"
        ann["pattern"]["collar_family"] = "shirt_collar"
        ann["pattern"]["shirt_collar"] = "point_collar"
        ann["pattern"]["placket"] = "visible_placket"
    elif any(k in lower for k in ["t恤", "t-shirt", "tshirt", "tee"]):
        ann["sample"]["category"] = "tshirt"
        ann["pattern"]["collar_family"] = "tshirt_collar"
        ann["pattern"]["tshirt_collar"] = "crew_neck"

    if any(k in lower for k in ["女", "women", "female", "ladies"]):
        ann["sample"]["target_gender"] = "female"
        ann["body_type"]["sex_system"] = "female"
    elif any(k in lower for k in ["男", "men", "male"]):
        ann["sample"]["target_gender"] = "male"
        ann["body_type"]["sex_system"] = "male"

    if any(k in lower for k in ["宽松", "oversize", "relaxed", "loose"]):
        ann["body_culture"]["fit"] = "relaxed"
        ann["silhouette"]["shape"] = "oversize"
    elif any(k in lower for k in ["修身", "贴身", "slim", "fitted"]):
        ann["body_culture"]["fit"] = "fitted"
        ann["silhouette"]["shape"] = "X"

    if any(k in lower for k in ["v领", "v-neck", "v neck"]):
        ann["pattern"]["tshirt_collar"] = "v_neck"
    if any(k in lower for k in ["方领", "square"]):
        ann["pattern"]["tshirt_collar"] = "square_neck"
    if any(k in lower for k in ["圆领", "crew"]):
        ann["pattern"]["tshirt_collar"] = "crew_neck"
    if any(k in lower for k in ["短袖", "short sleeve"]):
        ann["pattern"]["sleeve_family"] = "tshirt_sleeve"
    if any(k in lower for k in ["长袖", "long sleeve"]):
        ann["pattern"]["sleeve_family"] = "shirt_sleeve"
    if any(k in lower for k in ["无袖", "sleeveless"]):
        ann["pattern"]["sleeve_family"] = "sleeveless"
    if any(k in lower for k in ["插肩", "raglan"]):
        ann["pattern"]["sleeve_family"] = "raglan"
    if any(k in lower for k in ["落肩", "drop shoulder"]):
        ann["pattern"]["sleeve_family"] = "drop_shoulder"

    if any(k in lower for k in ["职场", "通勤", "work", "commute"]):
        ann["scene"]["usage"].append("workplace")
    if any(k in lower for k in ["休闲", "casual"]):
        ann["scene"]["usage"].append("casual")
    if any(k in lower for k in ["运动", "sports", "athletic"]):
        ann["scene"]["usage"].append("sports")
        ann["fabric"]["sports_function"] = "dri_fit"
    style_keyword_map = {
        "basic": ["基础", "basic"],
        "minimal": ["极简", "简约", "minimal"],
        "conservative": ["保守", "conservative"],
        "casual": ["休闲", "casual"],
        "unisex": ["中性风", "无性别", "unisex"],
        "quiet_luxury": ["静奢", "老钱", "quiet luxury"],
        "sporty": ["运动风", "sporty", "athletic"],
        "athleisure": ["运动休闲", "athleisure"],
        "streetwear": ["街头", "streetwear"],
        "preppy": ["学院", "preppy"],
        "business": ["商务", "business"],
        "commuter": ["通勤", "commuter"],
        "workwear": ["工装", "workwear"],
        "outdoor": ["户外", "机能", "outdoor", "gorpcore"],
        "elegant": ["优雅", "elegant"],
        "romantic": ["浪漫", "romantic"],
        "sweet": ["甜美", "甜妹", "sweet"],
        "hot_girl": ["辣妹", "hot girl"],
        "retro": ["复古", "retro"],
        "vintage_washed": ["做旧", "水洗旧", "vintage washed", "acid wash"],
        "y2k": ["y2k", "千禧"],
        "artistic": ["文艺", "artistic"],
        "avant_garde": ["前卫", "avant-garde", "avant garde"],
        "niche": ["小众", "niche"],
        "oriental": ["新中式", "东方", "oriental"],
        "punk": ["朋克", "punk"],
    }
    for style_tag, keywords in style_keyword_map.items():
        if any(keyword in lower for keyword in keywords):
            ann["visual_style"]["style_tags"].append(style_tag)
    ann["visual_style"]["style_tags"] = list(dict.fromkeys(ann["visual_style"]["style_tags"]))[:3]

    if any(k in lower for k in ["印花", "print"]):
        ann["craft"]["processes"].append("printing")
    if any(k in lower for k in ["刺绣", "embroidery"]):
        ann["craft"]["processes"].append("embroidery")

    return ann


def extract_json_from_text(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?", "", text).strip()
        text = re.sub(r"```$", "", text).strip()
    try:
        return json.loads(text)
    except Exception:
        pass
    match = re.search(r"\{.*\}", text, re.S)
    if match:
        try:
            return json.loads(match.group(0))
        except Exception:
            return None
    return None


def call_vlm(image_path: Path | None, text_prompt: str, schema: dict[str, Any]) -> dict[str, Any]:
    fallback_annotation = heuristic_annotation(text_prompt)
    base, api_key, model = resolve_vlm_endpoint()
    if not base:
        normalize_annotations(fallback_annotation, schema)
        return {"ok": False, "error": "VLM_API_BASE not set", "annotation": fallback_annotation}

    url = base
    if not url.endswith("/chat/completions"):
        url = f"{url}/chat/completions"

    prompt = (
        "你是服装制造数据标注员。请根据样衣图片、文本和已填写字段做预标注。"
        "必须尽量判断每一个板块，不要只输出少数字段。只输出JSON，不要解释。"
        "顶层字段必须包含：sample, scene, visual_style, body_culture, body_type, "
        "silhouette, pattern, fabric, craft, manufacturing。"
        "请严格使用标签字典中的枚举值；多选字段输出数组，单选字段输出字符串。"
        "visual_style.style_tags 只选择图片中最明显的1到3项，不得为了覆盖词表而多选。"
        "视觉风格按可见证据判断：T恤/卫衣重点区分基础、极简、街头、运动休闲、工装、户外机能、复古做旧、Y2K等；"
        "衬衫类重点区分商务、通勤、学院、静奢、优雅、浪漫、甜美、文艺、新中式等；"
        "风格标签不与性别绑定，男装、女装和中性服装都只依据图片中的设计语言判断。"
        "这些只是判断侧重点，不是品类限制，若图像证据明确可跨品类选择。"
        "只有设计语言确实独特时才选择小众、前卫或朋克；做旧水洗与普通复古要分开。"
        "如果图片/文本不足以判断，才填unknown、other或空数组。"
        "不要创造新顶层字段，不要用中文自造键名。"
        "请返回尽可能完整的结构，例如每个板块至少包含你能判断的字段："
        "{\"sample\":{\"collector\":\"unknown\",\"collection_channel\":\"unknown\",\"category\":\"tshirt\","
        "\"target_gender\":\"unknown\",\"size_group\":\"unknown\",\"source\":\"manual_collection\"},"
        "\"scene\":{\"usage\":[\"casual\"]},"
        "\"visual_style\":{\"style_tags\":[\"basic\"]},"
        "\"body_culture\":{\"coverage\":\"medium\",\"fit\":\"relaxed\",\"activity\":\"medium\","
        "\"visual_focus\":\"upper_body\",\"body_preference\":\"neutral\",\"fabric_skin_friendliness\":\"soft\"},"
        "\"body_type\":{\"sex_system\":\"unknown\",\"male_shape\":\"unknown\",\"female_shape\":\"unknown\","
        "\"bust_waist_difference_cm\":\"unknown\"},"
        "\"silhouette\":{\"shape\":\"H\"},"
        "\"pattern\":{\"collar_family\":\"tshirt_collar\",\"shirt_collar\":\"other\","
        "\"tshirt_collar\":\"crew_neck\",\"sleeve_family\":\"tshirt_sleeve\",\"shirt_cuff\":\"none\","
        "\"tshirt_cuff\":\"plain_cuff\",\"front_panel\":\"no_placket\",\"back_panel\":\"without_yoke\","
        "\"placket\":\"none\",\"sleeve_piece\":\"one_piece_sleeve\",\"hem\":\"straight\"},"
        "\"fabric\":{\"base_comfort\":\"cotton_like\",\"sports_function\":\"unknown\","
        "\"structure\":\"unknown\",\"drape\":\"other\",\"lightness\":\"medium\",\"elasticity\":\"medium\","
        "\"wrinkle_resistance\":\"unknown\"},"
        "\"craft\":{\"processes\":[]},"
        "\"manufacturing\":{\"construction_notes\":\"\"}}"
        "\n标签字典如下：\n"
        f"{json.dumps(schema.get('fields', {}), ensure_ascii=False)}\n\n"
        f"文本描述与已有字段：{text_prompt}"
    )

    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    if image_path and image_path.exists():
        mime, encoded = encode_image_for_vlm(image_path)
        content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}})

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0.1,
        "max_tokens": 1024
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    try:
        req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
        with vlm_urlopen(req, timeout=300) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        message = body["choices"][0]["message"]["content"]
        parsed = extract_json_from_text(message) or {}
        ann = fallback_annotation
        merge_annotations(ann, parsed)
        normalize_annotations(ann, schema)
        allowed_styles = set(schema.get("fields", {}).get("visual_style", {}).get("style_tags", []))
        styles = ann.get("visual_style", {}).get("style_tags", [])
        if isinstance(styles, list):
            ann["visual_style"]["style_tags"] = list(dict.fromkeys(
                style for style in styles if style in allowed_styles
            ))[:3]
        return {"ok": True, "raw": body, "annotation": ann}
    except Exception as exc:
        normalize_annotations(fallback_annotation, schema)
        return {"ok": False, "error": str(exc), "annotation": fallback_annotation}


def resolve_vlm_layer(data: dict[str, Any]) -> str:
    """有图层用指定层；无线层时线条任务默认内轮廓 11，裁片任务默认外轮廓 1。"""
    layer = str(data.get("layer") or data.get("dxf_layer") or "").strip()
    if layer:
        return layer
    task_mode = str(data.get("task_mode") or "piece_roles")
    return VLM_DEFAULT_LINE_LAYER if task_mode == "line_semantics" else VLM_DEFAULT_PIECE_LAYER


def call_dxf_layer_vlm_batched(data: dict[str, Any]) -> dict[str, Any]:
    """按图层推理；线条任务实体过多时分批，避免一次 200+ 条撑爆显存。"""
    payload = dict(data or {})
    payload["layer"] = resolve_vlm_layer(payload)
    task_mode = str(payload.get("task_mode") or "piece_roles")
    entities = payload.get("entities") if isinstance(payload.get("entities"), list) else []
    layer = str(payload["layer"])

    # 图层 7 固定纱向，不进 GPU。
    if task_mode == "line_semantics" and layer == "7":
        labels = {}
        for entity in entities:
            entity_id = str(entity.get("id") or entity.get("dxf_entity_id") or "")
            if not entity_id:
                continue
            labels[entity_id] = {
                "dxf_entity_id": entity_id,
                "line_role": "grainline",
                "edge_semantic": "grainline",
                "piece_role": "unknown",
                "confidence": 1,
                "reason": "图层7固定为纱向线",
                "source": "layer_7_grainline_policy",
            }
        return {
            "ok": True,
            "layer": layer,
            "layer_role": "grainline",
            "confidence": 1,
            "reason": "图层7固定为纱向线",
            "entity_labels": labels,
            "model": "layer_policy",
            "batch": {"batch_size": len(entities), "batch_count": 0, "failed_batches": 0},
        }

    # 单图层或超大层缩小批大小，降低 OOM / JSON 截断导致“只标出几十条结构线”的概率。
    batch_size = VLM_ENTITY_BATCH_SIZE
    if bool(payload.get("single_layer")) or len(entities) >= 120:
        batch_size = min(batch_size, 24)
    if len(entities) >= 280:
        batch_size = min(batch_size, 18)

    if task_mode != "line_semantics" or len(entities) <= batch_size:
        result = call_dxf_layer_vlm(payload)
        if isinstance(result, dict):
            result.setdefault("layer", layer)
            result.setdefault("batch", {
                "batch_size": len(entities),
                "batch_count": 1 if entities else 0,
                "failed_batches": 0,
            })
        return result

    batches = [entities[index:index + batch_size] for index in range(0, len(entities), batch_size)]
    merged_labels: dict[str, Any] = {}
    batch_errors: list[dict[str, Any]] = []
    layer_role = "unknown"
    confidence = None
    model_name = resolve_vlm_endpoint()[2]
    for batch_index, chunk in enumerate(batches, start=1):
        chunk_payload = dict(payload)
        chunk_payload["entities"] = chunk
        chunk_payload["batch_index"] = batch_index
        chunk_payload["batch_total"] = len(batches)
        try:
            partial = call_dxf_layer_vlm(chunk_payload)
            labels = partial.get("entity_labels") if isinstance(partial.get("entity_labels"), dict) else {}
            merged_labels.update(labels)
            if layer_role in {"", "unknown"} and partial.get("layer_role"):
                layer_role = partial.get("layer_role")
            if confidence is None and partial.get("confidence") is not None:
                confidence = partial.get("confidence")
            if partial.get("model"):
                model_name = partial.get("model")
        except Exception as exc:
            traceback.print_exc()
            batch_errors.append({
                "batch_index": batch_index,
                "entity_count": len(chunk),
                "error": str(exc),
            })
            # 失败批次先占位 unknown，留给人工；不中断后续批次。
            for entity in chunk:
                entity_id = str(entity.get("id") or entity.get("dxf_entity_id") or "")
                if not entity_id or entity_id in merged_labels:
                    continue
                merged_labels[entity_id] = {
                    "dxf_entity_id": entity_id,
                    "line_role": "unknown",
                    "edge_semantic": "unknown",
                    "piece_role": "unknown",
                    "confidence": 0,
                    "reason": f"batch_{batch_index}_failed",
                    "source": "vlm_batch_failed",
                }

    if not merged_labels and batch_errors:
        raise RuntimeError(batch_errors[0].get("error") or "vlm_all_batches_failed")

    return {
        "ok": not batch_errors,
        "partial": bool(batch_errors),
        "layer": layer,
        "layer_role": layer_role,
        "confidence": confidence,
        "reason": (
            f"图层 {layer} 分 {len(batches)} 批完成"
            + (f"，失败 {len(batch_errors)} 批" if batch_errors else "")
        ),
        "entity_labels": merged_labels,
        "model": model_name,
        "batch": {
            "batch_size": batch_size,
            "batch_count": len(batches),
            "failed_batches": len(batch_errors),
            "errors": batch_errors[:8],
            "defaulted_layer": not bool(str(data.get("layer") or "").strip()),
            "single_layer": bool(payload.get("single_layer")),
        },
    }


def call_dxf_layer_vlm(data: dict[str, Any]) -> dict[str, Any]:
    """Classify one DXF layer through the configured VLM (Qwen local or Gemini proxy).

    The public Vercel app sends a rendered layer plus compact geometry records.
    The model returns a layer-wide role and entity overrides it can identify;
    the Vercel geometry pipeline deterministically fills the remaining entities.
    """
    base, api_key, model_name = resolve_vlm_endpoint()
    if not base:
        raise RuntimeError("VLM_API_BASE not set")
    url = base if base.endswith("/chat/completions") else f"{base}/chat/completions"
    source_tag = "gemini_vlm_dxf_layer" if "gemini" in model_name.lower() or "128api" in base else "qwen_vl_dxf_layer"
    piece_source_tag = "gemini_vlm_dxf_piece_group" if source_tag.startswith("gemini") else "qwen_vl_dxf_piece_group"
    entities = data.get("entities") if isinstance(data.get("entities"), list) else []
    compact_entities: list[dict[str, Any]] = []
    index_to_id: dict[int, str] = {}
    for index, entity in enumerate(entities, start=1):
        entity_id = str(entity.get("id") or entity.get("dxf_entity_id") or "")
        if not entity_id:
            continue
        index_to_id[index] = entity_id
        geometry = entity.get("geometry") or {}
        points = geometry.get("points") if isinstance(geometry.get("points"), list) else []
        numeric_points = [
            (float(point[0]), float(point[1]))
            for point in points
            if isinstance(point, (list, tuple)) and len(point) >= 2
        ]
        if numeric_points:
            xs = [point[0] for point in numeric_points]
            ys = [point[1] for point in numeric_points]
            bbox = [round(min(xs), 2), round(min(ys), 2), round(max(xs), 2), round(max(ys), 2)]
            length = round(sum(
                ((numeric_points[pos][0] - numeric_points[pos - 1][0]) ** 2
                 + (numeric_points[pos][1] - numeric_points[pos - 1][1]) ** 2) ** 0.5
                for pos in range(1, len(numeric_points))
            ), 2)
            start = [round(numeric_points[0][0], 2), round(numeric_points[0][1], 2)]
            end = [round(numeric_points[-1][0], 2), round(numeric_points[-1][1], 2)]
            midpoint = [round((min(xs) + max(xs)) / 2, 2), round((min(ys) + max(ys)) / 2, 2)]
            span_x = round(max(xs) - min(xs), 2)
            span_y = round(max(ys) - min(ys), 2)
            orientation = "vertical" if span_y > span_x * 1.25 else "horizontal" if span_x > span_y * 1.25 else "diagonal_or_curve"
        else:
            bbox = []
            length = 0
            start = []
            end = []
            midpoint = []
            span_x = 0
            span_y = 0
            orientation = "unknown"
        compact_entities.append({
            "i": index,
            "id": entity_id,
            "type": entity.get("entity_type", "UNKNOWN"),
            "bbox": bbox,
            "length": length,
            "start": start,
            "end": end,
            "midpoint": midpoint,
            "span_x": span_x,
            "span_y": span_y,
            "orientation": orientation,
            "point_count": len(numeric_points),
            "closed": bool(entity.get("closed") or geometry.get("closed")),
        })

    garment = data.get("garment_context") or {}
    taxonomy = data.get("taxonomy") or {}
    task_mode = data.get("task_mode") or "piece_roles"
    category = str((garment or {}).get("category") or "tshirt").strip().lower()
    extra_instructions = data.get("instructions") or []
    if isinstance(extra_instructions, str):
        extra_instructions = [extra_instructions]
    elif not isinstance(extra_instructions, list):
        extra_instructions = []
    visual_reference = str(data.get("visual_reference") or "").strip() or PATTERN_VISUAL_GUIDE
    prompt = (
        "你是服装纸样DXF标注专家。第一张图是当前待标注DXF图层；若还有第二张图，那是纸样部位判断标准参考图。"
        "图中若有数字标记，数字i对应下方实体列表。"
        "先把相互连接并围成闭合轮廓的线段视为一个完整裁片，再结合服装品类、面积、轮廓判断裁片角色。"
        "可见的主体裁片不得填写unknown：T恤必须尽量区分前身、后身、袖片和领条/领罗纹。"
        f"{visual_reference}"
        "微小方框、文字框或明显不属于服装裁片的辅助图形可以不输出。只输出JSON，不解释。"
        f"\n服装上下文：{json.dumps(garment, ensure_ascii=False)}"
        f"\n允许标签：{json.dumps(taxonomy, ensure_ascii=False)}"
        f"\n图层：{data.get('layer', '')}"
        + (f"\n附加说明：{json.dumps([str(item) for item in extra_instructions if item], ensure_ascii=False)}" if extra_instructions else "")
        + f"\n实体：{json.dumps(compact_entities, ensure_ascii=False)}"
    )
    if task_mode == "piece_roles":
        piece_json_examples = {
            "hoodie": (
                "{\"l\":\"net_boundary\",\"c\":0.8,\"ps\":[[\"front_body\",[1,2,3]],[\"back_body\",[4,5]],"
                "[\"sleeve\",[6,7]],[\"hood_left\",[8,9]],[\"hood_right\",[10,11]],"
                "[\"rib_cuff\",[12]],[\"rib_hem\",[13]],[\"kangaroo_pocket\",[14,15]]]}。"
            ),
            "shirt": (
                "{\"l\":\"net_boundary\",\"c\":0.8,\"ps\":[[\"front_body\",[1,2,3]],[\"back_body\",[4,5]],"
                "[\"sleeve_left\",[6,7]],[\"collar\",[8]],[\"collar_stand\",[9]],[\"cuff\",[10]]]}。"
            ),
            "tshirt": (
                "{\"l\":\"net_boundary\",\"c\":0.8,\"ps\":[[\"front_body\",[1,2,3]],[\"back_body\",[4,5]],"
                "[\"sleeve\",[6,7]],[\"neck_binding\",[8,9]]]}。"
            ),
        }
        prompt += (
            "\n重要：当前是第二轮裁片角色标注。"
            f"{piece_role_definition_text(category)}"
            "为避免长JSON被截断，只能使用极简格式，禁止输出entities、reason长文或额外说明："
            f"{piece_json_examples.get(category, piece_json_examples['tshirt'])}"
            "ps每一项是[piece_role, entity_indexes]；piece_role必须用taxonomy.piece_roles中的英文值。"
            "ps必须覆盖图片中每一个主要闭合裁片；同一裁片的全部线段索引放在同一组。"
            "不得创造不存在的i；不要输出当前品类 taxonomy 之外的角色（例如卫衣不要输出 neck_binding）。"
        )
    if task_mode == "line_semantics":
        category_hints = {
            "tshirt": (
                "当前是T恤。必须尽量识别：neckline、armhole_front、armhole_back、shoulder_line、"
                "side_seam、hem_line、sleeve_hem、sleeve_underarm_seam、neck_binding_line。"
                "无法识别的内部辅助线输出 unknown，禁止输出结构线标签。"
            ),
            "polo": (
                "当前是POLO衫。必须尽量识别：neckline、placket_line、collar_attach_line、"
                "armhole_front、armhole_back、shoulder_seam、side_seam、hem_line、sleeve_hem。"
                "无法识别的输出 unknown，禁止输出结构线标签。"
            ),
            "shirt": (
                "当前是衬衫（男衬衫纸样）。必须按裁片分流后逐边命名，优先高置信输出："
                "衣身：neckline、shoulder_seam、armhole_front、armhole_back、side_seam、hem_line；"
                "结构：center_front、center_back、placket_line、yoke_cut、yoke_seam、pleat_line；"
                "袖：sleeve_cap_front（前袖山）、sleeve_cap_back（后袖山）、sleeve_hem（袖口线=袖片底边）、"
                "sleeve_underarm_seam（袖底缝）、sleeve_placket_line；"
                "领袖克夫：collar_attach_line、collar_roll_line、cuff_attach_line（装克夫缝，≠sleeve_hem）；"
                "袋：pocket_position_line。"
                "若piece_context已给出前左/前右/育克/领/克夫等，必须继承对应piece_role，不要把领片边标到衣身角色。"
                "无法识别的内部辅助线输出 unknown；禁止 construction_*；禁止整圈同角色。"
            ),
            "blouse": (
                "当前是女衬衫。必须尽量识别：neckline、placket_line、dart、collar_attach_line、"
                "armhole_front、armhole_back、shoulder_seam、side_seam、hem_line、sleeve_hem、cuff_attach_line。"
                "无法识别的输出 unknown，禁止输出结构线标签。"
            ),
            "hoodie": (
                "当前是卫衣/连帽衫纸样。必须按裁片分流后逐边命名，优先高置信输出："
                "衣身：neckline（衣帽连接领窝）、shoulder_seam、armhole_front（前袖窿）、armhole_back（后袖窿）、"
                "side_seam；分不清前后袖窿时才用armhole_seam。"
                "帽子：hood_edge（脸口）、hood_center_seam（帽中缝）、drawstring_channel（抽绳通道）；"
                "门襟袋：zipper_line、pocket_opening、pocket_position_line；"
                "罗纹：rib_cuff_attach（袖口罗纹接缝）、rib_hem_attach（下摆罗纹接缝）；袖：sleeve_underarm_seam。"
                "有罗纹时不要输出普通sleeve_hem/hem_line替代罗纹接缝。"
                "若piece_context含hood_left/hood_right/kangaroo_pocket/rib_cuff/rib_hem，边角色必须与裁片一致："
                "帽片边不要标成衣身侧缝；袋口不要标成侧缝；罗纹接缝不要标成普通hem_line/sleeve_hem。"
                "无法识别的内部辅助线输出 unknown（无角色）；禁止 construction_*；禁止整圈同角色。"
            ),
        }
        prompt += (
            "\n重要：当前是第三轮逐根线条命名，只处理请求中的当前图层，不得混入其他图层。"
            "entities必须对实体列表中每一个i恰好输出一次，并且line_role只能从taxonomy.line_roles选择。"
            "必须分两遍判断：第一遍按首尾连接关系把线段组成闭合裁片并识别前身、后身、袖片；第二遍沿每个闭合裁片逐边命名。"
            f"{line_role_definition_text(category)}"
            f"{category_hints.get(category, category_hints['tshirt'])}"
            "禁止把完整裁片外轮廓一圈标成同一种角色。"
            "禁止输出 construction_vertical / construction_horizontal / construction；内部辅助线不确定时一律 unknown，留给人工。"
            "pattern_boundary只用于确属裁片边界但无法进一步细分的线段；只要能识别具体部位，就必须输出更具体的角色。"
            "taxonomy.vlm_primary_roles是高置信可识别项；taxonomy.vlm_review_roles也必须协助建议，但应给较低confidence供人工复核。"
            "图层7由业务规则统一自动标注为纱向线，不应由VLM猜测。"
            "图层1是外轮廓，只做裁片角色；图层11是内轮廓，必须由VLM按品类做完整线条角色标注，禁止整层塌成横竖结构线。"
            + (
                "注意：本款几乎只有一个DXF图层，外轮廓、内轮廓与内部辅助线混在同一层。"
                "必须先按首尾连接识别闭合裁片，再对轮廓边命名；短横竖内部辅助线输出 unknown，禁止整层塌成结构线。"
                if bool(data.get("single_layer")) else ""
            )
            +
            "第三轮输出不需要pieces。为避免长JSON被截断，只能使用二维数组的极简格式，"
            "禁止输出reason、edge_semantic、piece_role、confidence或任何额外文字："
            "{\"l\":\"net_boundary\",\"es\":[[1,\"neckline\"],[2,\"armhole_front\"]]}。"
            "每一项只能是[i,line_role]；es必须覆盖输入中的每一个i，保持i升序，并在输出最后正确闭合JSON。"
        )
    content: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    image_data_url = data.get("svg_png_data_url") or data.get("svg_data_url") or ""
    if isinstance(image_data_url, str) and image_data_url.startswith("data:image/"):
        content.append({"type": "image_url", "image_url": {"url": image_data_url}})
    # T恤/POLO：第二轮只用文字规则（双图易导致空 JSON）；第三轮可附参考图。
    if category in {"tshirt", "polo", "polo_shirt"} and task_mode == "line_semantics":
        guide_url = pattern_guide_data_url()
        if guide_url:
            content.append({
                "type": "text",
                "text": (
                    "第二张图是T恤纸样部位判断标准参考图。"
                    "请严格对照标注：领口更深=前片、更浅=后片；"
                    "身片顶部中段=neckline，领口旁斜边=shoulder_line，肩下弧=armhole_front/armhole_back，"
                    "左右竖边=side_seam，底边=hem_line；"
                    "袖片两侧=sleeve_underarm_seam，袖片底边=sleeve_hem。"
                    "对第一张待标注图逐根线段输出对应英文line_role。"
                ),
            })
            content.append({"type": "image_url", "image_url": {"url": guide_url}})
    # 按实体数收紧输出长度，降低大层 OOM / 截断概率。
    if task_mode == "line_semantics":
        max_tokens = min(4096, max(768, len(compact_entities) * 48 + 256))
    elif task_mode == "piece_roles":
        max_tokens = min(2048, max(512, len(compact_entities) * 24 + 256))
    else:
        max_tokens = 1024
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": content}],
        "temperature": 0.1,
        "max_tokens": max_tokens,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    with vlm_urlopen(req, timeout=240) as resp:
        response_payload = json.loads(resp.read().decode("utf-8"))
    message = response_payload.get("choices", [{}])[0].get("message", {}).get("content", "")
    parsed = extract_json_from_text(message) or {}
    if isinstance(parsed, list):
        parsed = {"l": "net_boundary", "es": parsed}
    elif not isinstance(parsed, dict):
        parsed = {}
    normalized_labels: dict[str, Any] = {}
    allowed_piece_roles = set(taxonomy.get("piece_roles") or [])
    allowed_line_roles = set(taxonomy.get("line_roles") or [])
    raw_pieces = parsed.get("pieces") if isinstance(parsed.get("pieces"), list) else []
    if not raw_pieces and isinstance(parsed.get("ps"), list):
        for item in parsed.get("ps") or []:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                raw_pieces.append({"piece_role": item[0], "entity_indexes": item[1]})
            elif isinstance(item, dict):
                raw_pieces.append(item)
    for piece in raw_pieces:
        role = normalize_piece_role(
            piece.get("piece_role") or piece.get("role") or "",
            allowed_piece_roles or None,
        )
        if not role:
            continue
        indexes = piece.get("entity_indexes") or piece.get("indexes") or []
        for raw_index in indexes:
            try:
                visual_index = int(raw_index)
            except (TypeError, ValueError):
                continue
            entity_id = index_to_id.get(visual_index)
            if not entity_id:
                continue
            normalized_labels[entity_id] = {
                "dxf_entity_id": entity_id,
                "line_role": parsed.get("layer_role") or parsed.get("l") or "net_boundary",
                "edge_semantic": "unknown",
                "piece_role": role,
                "confidence": piece.get("confidence") or parsed.get("confidence") or parsed.get("c"),
                "reason": piece.get("reason", "按完整闭合裁片识别"),
                "source": piece_source_tag,
            }
    entity_items = parsed.get("entities") if isinstance(parsed.get("entities"), list) else parsed.get("es")
    raw_entities = entity_items if isinstance(entity_items, list) else []
    for item in raw_entities:
        if isinstance(item, (list, tuple)):
            item = {
                "i": item[0] if len(item) > 0 else None,
                "r": item[1] if len(item) > 1 else "unknown",
            }
        if not isinstance(item, dict):
            continue
        try:
            visual_index = int(item.get("i"))
        except (TypeError, ValueError):
            continue
        entity_id = index_to_id.get(visual_index)
        if not entity_id:
            continue
        previous = normalized_labels.get(entity_id, {})
        line_role = item.get("line_role") or item.get("r") or previous.get("line_role") or "unknown"
        if task_mode == "line_semantics" and allowed_line_roles and line_role not in allowed_line_roles:
            line_role = "unknown"
        piece_role = normalize_piece_role(
            item.get("piece_role") or item.get("p") or previous.get("piece_role") or "",
            allowed_piece_roles or None,
        ) or previous.get("piece_role") or "unknown"
        normalized_labels[entity_id] = {
            **previous,
            "dxf_entity_id": entity_id,
            "line_role": line_role,
            "edge_semantic": item.get("edge_semantic") or item.get("e") or "unknown",
            "piece_role": piece_role,
            "confidence": item.get("confidence") or item.get("c"),
            "reason": item.get("reason", ""),
            "source": source_tag,
        }
    layer_role = parsed.get("layer_role") or parsed.get("line_role") or parsed.get("l") or "unknown"
    labeled_piece_count = sum(
        1 for lab in normalized_labels.values()
        if (lab.get("piece_role") or "unknown") not in {"", "unknown"}
    )
    # 第二轮：VLM 空结果/截断/覆盖过低时，按闭合轮廓+领口深度几何补标，避免前端「已标注：暂无」。
    piece_coverage = labeled_piece_count / max(len(entities), 1)
    if task_mode == "piece_roles" and entities and (labeled_piece_count == 0 or piece_coverage < 0.5):
        try:
            working = []
            for entity in entities:
                clone = dict(entity)
                geometry = clone.get("geometry") if isinstance(clone.get("geometry"), dict) else {}
                if not geometry.get("points") and isinstance(clone.get("points"), list):
                    clone["geometry"] = {**geometry, "points": clone.get("points")}
                working.append(clone)
            pieces = cluster_connected_boundary_pieces(working)
            if len(pieces) < 2:
                closed_pieces = cluster_pattern_pieces(working)
                if len(closed_pieces) > len(pieces):
                    pieces = closed_pieces
                    by_cluster: dict[str, list[dict[str, Any]]] = {}
                    for entity in working:
                        cluster_id = entity.get("piece_cluster")
                        if cluster_id:
                            by_cluster.setdefault(str(cluster_id), []).append(entity)
                    for piece in pieces:
                        piece["entities"] = by_cluster.get(str(piece.get("id") or ""), [])
            else:
                for piece in pieces:
                    piece.setdefault("entities", [
                        entity for entity in working
                        if str(entity.get("piece_cluster") or "") == str(piece.get("id") or "")
                    ])
            # 把仍未入簇的内部线段，按包围盒归属到最大包含裁片。
            if pieces:
                scale = max(
                    (max(bbox_area(piece.get("bbox", (0, 0, 0, 0))) for piece in pieces) or 1.0) ** 0.5,
                    1.0,
                )
                for entity in working:
                    if entity.get("piece_cluster"):
                        continue
                    eb = entity_bbox(entity)
                    owners = [
                        piece for piece in pieces
                        if bbox_contains(piece.get("bbox", (0, 0, 0, 0)), eb, pad=scale * 0.015)
                    ]
                    if not owners:
                        continue
                    owner = min(owners, key=lambda piece: bbox_area(piece.get("bbox", (0, 0, 0, 0))))
                    entity["piece_cluster"] = owner.get("id")
                    owner.setdefault("entities", []).append(entity)
            enrich_piece_roles_by_geometry(pieces)
            role_by_cluster = {str(piece.get("id") or ""): piece.get("role") for piece in pieces}
            for entity in working:
                entity_id = str(entity.get("id") or entity.get("dxf_entity_id") or "")
                cluster_id = str(entity.get("piece_cluster") or "")
                raw_role = role_by_cluster.get(cluster_id) or ""
                if raw_role in {"collar", "binding", "neck_binding", "neck_rib"} and allowed_piece_roles:
                    if raw_role in {"collar", "binding"} and "neck_binding" in allowed_piece_roles and "collar" not in allowed_piece_roles:
                        raw_role = "neck_binding"
                    elif raw_role == "binding" and "neck_rib" in allowed_piece_roles and "binding" not in allowed_piece_roles:
                        raw_role = "neck_rib"
                    # 卫衣：几何常把罗纹/帽条标成 collar/binding，需映射到 hoodie taxonomy。
                    elif "rib_cuff" in allowed_piece_roles or "hood_left" in allowed_piece_roles:
                        if raw_role in {"binding", "neck_rib", "neck_binding"}:
                            raw_role = "rib_cuff" if "rib_cuff" in allowed_piece_roles else "rib_hem"
                        elif raw_role == "collar" and "hood_left" in allowed_piece_roles:
                            raw_role = "hood_left"
                role = normalize_piece_role(raw_role, allowed_piece_roles or None)
                if not entity_id or not role:
                    continue
                previous = normalized_labels.get(entity_id, {})
                if (previous.get("piece_role") or "unknown") not in {"", "unknown"}:
                    continue
                normalized_labels[entity_id] = {
                    **previous,
                    "dxf_entity_id": entity_id,
                    "line_role": previous.get("line_role") or "net_boundary",
                    "edge_semantic": previous.get("edge_semantic") or "unknown",
                    "piece_role": role,
                    "confidence": 0.55,
                    "reason": "VLM未返回裁片角色，已按闭合轮廓与领口深度几何补标",
                    "source": "geometry_piece_role_fallback",
                }
            if any((lab.get("piece_role") or "unknown") != "unknown" for lab in normalized_labels.values()):
                layer_role = "net_boundary" if layer_role == "unknown" else layer_role
        except Exception:
            pass
    return {
        "ok": True,
        "layer_role": layer_role,
        "confidence": parsed.get("confidence") or parsed.get("c"),
        "reason": parsed.get("reason", ""),
        "entity_labels": normalized_labels,
        "model": response_payload.get("model", model_name),
        "parse_error": bool(message and not parsed),
        "raw_text_excerpt": message[:500] if message and not parsed else "",
    }


def encode_image_for_vlm(image_path: Path, max_side: int = 768) -> tuple[str, str]:
    mime = "image/jpeg"
    try:
        from PIL import Image

        with Image.open(image_path) as image:
            image = image.convert("RGB")
            width, height = image.size
            scale = min(1.0, max_side / max(width, height))
            if scale < 1.0:
                image = image.resize((max(1, int(width * scale)), max(1, int(height * scale))))
            buffer = io.BytesIO()
            image.save(buffer, format="JPEG", quality=85, optimize=True)
            return mime, base64.b64encode(buffer.getvalue()).decode("ascii")
    except Exception:
        mime = mimetypes.guess_type(image_path.name)[0] or "image/jpeg"
        return mime, base64.b64encode(image_path.read_bytes()).decode("ascii")


def run_case_preannotation(case: dict[str, Any], image_path: Path | None = None) -> dict[str, Any]:
    cdir = case_path(case["case_id"])
    if image_path is None:
        for paths in case.get("files", {}).values():
            for rel in paths:
                p = cdir / rel
                if p.suffix.lower() in IMAGE_EXTS:
                    image_path = p
                    break
            if image_path:
                break

    text = case.get("description", "")
    collection_fields = case.get("collection_fields", {})
    if collection_fields:
        text += "\n\n表格/采集字段：\n" + "\n".join(
            f"{key}: {value}" for key, value in collection_fields.items() if value
        )
    existing = annotation_to_prompt_lines(case.get("annotations", {}))
    if existing:
        text += "\n\n已由采集员或导入器填写的结构化字段：\n" + existing
    for paths in case.get("files", {}).values():
        for rel in paths:
            p = cdir / rel
            if p.suffix.lower() in {".txt", ".md", ".json"}:
                try:
                    text += "\n" + p.read_text(encoding="utf-8", errors="ignore")[:6000]
                except Exception:
                    pass

    result = call_vlm(image_path, text, load_schema())
    case["vlm"] = {k: v for k, v in result.items() if k != "annotation"}
    merged = merge_annotations(default_annotations(), case.get("annotations", {}))
    merge_annotations(merged, result.get("annotation", {}))
    normalize_annotations(merged, load_schema())
    case["annotations"] = merged
    case["status"] = "vlm_preannotated" if result.get("ok") else "collected"
    case["updated_at"] = now_iso()
    return result


def batch_preannotate_worker(case_ids: list[str], force: bool = False) -> None:
    BATCH_PREANNOTATE_JOB.update({
        "running": True,
        "started_at": now_iso(),
        "finished_at": "",
        "total": len(case_ids),
        "done": 0,
        "failed": 0,
        "current": "",
        "errors": [],
    })
    for case_id in case_ids:
        BATCH_PREANNOTATE_JOB["current"] = case_id
        try:
            path = case_path(case_id) / "case.json"
            case = read_json(path, {})
            if not case:
                raise FileNotFoundError(case_id)
            if case.get("status") in {"semantic_reviewed", "approved"} and not force:
                BATCH_PREANNOTATE_JOB["done"] += 1
                continue
            if case.get("vlm", {}).get("ok") and not force:
                BATCH_PREANNOTATE_JOB["done"] += 1
                continue
            run_case_preannotation(case)
            case["quality"] = quality_report(case)
            write_json(path, case)
            BATCH_PREANNOTATE_JOB["done"] += 1
        except Exception as exc:
            BATCH_PREANNOTATE_JOB["failed"] += 1
            BATCH_PREANNOTATE_JOB["errors"].append({"case_id": case_id, "error": str(exc)})
            BATCH_PREANNOTATE_JOB["errors"] = BATCH_PREANNOTATE_JOB["errors"][-20:]
    BATCH_PREANNOTATE_JOB.update({
        "running": False,
        "finished_at": now_iso(),
        "current": "",
    })


def batch_cad_worker(case_ids: list[str], force: bool = False) -> None:
    BATCH_CAD_JOB.update({
        "running": True,
        "started_at": now_iso(),
        "finished_at": "",
        "total": len(case_ids),
        "done": 0,
        "failed": 0,
        "current": "",
        "parsed": 0,
        "auto_annotated": 0,
        "seam_candidates": 0,
        "errors": [],
    })
    for case_id in case_ids:
        BATCH_CAD_JOB["current"] = case_id
        try:
            path = case_path(case_id) / "case.json"
            case = read_json(path, {})
            if not case:
                raise FileNotFoundError(case_id)
            dxf_path = first_dxf_path(case)
            if not dxf_path:
                BATCH_CAD_JOB["done"] += 1
                continue
            if force or not case.get("dxf", {}).get("entities") or case.get("dxf", {}).get("stats", {}).get("parser") != "ezdxf":
                case["dxf"] = parse_dxf(dxf_path)
                BATCH_CAD_JOB["parsed"] += 1
            result = auto_annotate_cad(case)
            BATCH_CAD_JOB["auto_annotated"] += int(result.get("updated", 0) or 0)
            seam_result = auto_generate_seam_candidates(case)
            BATCH_CAD_JOB["seam_candidates"] += int(seam_result.get("created", 0) or 0)
            case["quality"] = quality_report(case)
            case["updated_at"] = now_iso()
            cdir = case_path(case_id)
            write_json(path, case)
            (cdir / "dxf_preview.svg").write_text(render_svg(case.get("dxf", {}).get("entities", [])), encoding="utf-8")
            write_json(cdir / "pattern_ir.json", build_ir(case))
            BATCH_CAD_JOB["done"] += 1
        except Exception as exc:
            BATCH_CAD_JOB["failed"] += 1
            BATCH_CAD_JOB["errors"].append({"case_id": case_id, "error": str(exc)})
            BATCH_CAD_JOB["errors"] = BATCH_CAD_JOB["errors"][-20:]
    BATCH_CAD_JOB.update({
        "running": False,
        "finished_at": now_iso(),
        "current": "",
    })


def _build_ir_legacy(case: dict[str, Any]) -> dict[str, Any]:
    annotations = case.get("annotations", {})
    manufacturing_annotations = annotations.get("manufacturing", {}) or {}
    entity_labels = manufacturing_annotations.get("entity_labels", {}) or {}
    dxf = case.get("dxf", {})
    entities = dxf.get("entities", [])
    dxf_pieces = dxf.get("pieces", []) or []
    pieces: dict[str, dict[str, Any]] = {}
    for piece in dxf_pieces:
        piece_id = piece.get("id") or f"piece_{len(pieces) + 1:03d}"
        role = piece.get("role", "unknown")
        pieces[piece_id] = {
            "id": piece_id,
            "name": role if role != "unknown" else piece_id,
            "role": role,
            "bbox": piece.get("bbox", []),
            "seed_line_id": piece.get("seed", ""),
            "fabric": "",
            "cut_quantity": "",
            "lines": [],
            "edges": []
        }
    for e in entities:
        sem = e.get("semantic", {})
        human_label = entity_labels.get(e.get("id"), {}) or {}
        role = human_label.get("piece_role") or sem.get("piece_role", "unknown")
        piece_id = e.get("piece_cluster") or role or "unknown"
        pieces.setdefault(piece_id, {
            "id": piece_id,
            "name": role,
            "role": role,
            "bbox": [],
            "seed_line_id": "",
            "fabric": "",
            "cut_quantity": "",
            "lines": [],
            "edges": []
        })
        if human_label.get("piece_class"):
            pieces[piece_id]["piece_class"] = human_label.get("piece_class")
            pieces[piece_id]["classification_source"] = "human_svg_annotation"
        line = {
            "id": e.get("id"),
            "entity_type": e.get("entity_type"),
            "line_type": sem.get("line_type", "unknown"),
            "edge_semantic": sem.get("edge_semantic", "unknown"),
            "layer": e.get("layer"),
            "points": e.get("points"),
            "center": e.get("center"),
            "radius": e.get("radius"),
            "text": e.get("text"),
            "piece_role": role,
            "piece_class": human_label.get("piece_class", ""),
            "review": human_label.get("review", e.get("review", "pending")),
            "source_ref": {
                "dxf_entity_id": e.get("id"),
                "dxf_layer": e.get("layer"),
                "svg_element_id": e.get("id"),
            },
        }
        pieces[piece_id]["lines"].append(line)
        if line["line_type"] in {"outer_contour", "fold_line"} or line["edge_semantic"] not in {"", None, "unknown"}:
            pieces[piece_id]["edges"].append({
                "id": f"edge_{e.get('id')}",
                "source_line_id": e.get("id"),
                "edge_semantic": line["edge_semantic"],
                "line_type": line["line_type"],
                "points": e.get("points"),
                "review": e.get("review", "pending")
            })
    return {
        "schema": "ai4manufacturing.pattern_ir.v0.1",
        "case_id": case.get("case_id"),
        "created_at": now_iso(),
        "source_files": case.get("files", {}),
        "garment_semantics": {
            "sample": annotations.get("sample", {}),
            "scene": annotations.get("scene", {}),
            "visual_style": annotations.get("visual_style", {}),
            "body_culture": annotations.get("body_culture", {}),
            "body_type": annotations.get("body_type", {}),
            "silhouette": annotations.get("silhouette", {}),
            "pattern": annotations.get("pattern", {}),
            "fabric": annotations.get("fabric", {}),
            "craft": annotations.get("craft", {})
        },
        "manufacturing": manufacturing_annotations,
        "dxf_entity_annotations": list(entity_labels.values()),
        "pieces": list(pieces.values()),
        "seams": dxf.get("seams", []),
        "constraints": {
            "body_measurement_mapping": annotations.get("body_measurements", {}),
            "manufacturing_rules": annotations.get("manufacturing", {}),
            "editable_generators": ["fit_ease", "length", "sleeve_length", "neckline", "hem", "print_area"]
        },
        "quality": quality_report(case)
    }


def build_ir(case: dict[str, Any]) -> dict[str, Any]:
    """Build the stable, source-traceable Pattern IR 1.0 contract."""
    case_id = str(case.get("case_id") or "unknown")
    annotations = case.get("annotations", {}) or {}
    manufacturing = annotations.get("manufacturing", {}) or {}
    labels = dict(manufacturing.get("entity_labels", {}) or {})
    entities = case.get("dxf", {}).get("entities", []) or []

    # Direct GPU workflows may not yet have the Vercel annotation overlay. Keep
    # real DXF identity/geometry and expose the parser suggestion as reviewable IR.
    for entity in entities:
        entity_id = entity.get("id")
        if not entity_id or entity_id in labels:
            continue
        semantic = entity.get("semantic", {}) or {}
        geometry = {}
        for key in ("points", "center", "position", "radius"):
            if entity.get(key) is not None:
                geometry["center" if key == "position" else key] = entity.get(key)
        labels[entity_id] = {
            "dxf_entity_id": entity_id,
            "dxf_handle": entity.get("handle"),
            "dxf_parent_handle": entity.get("insert_parent"),
            "dxf_layer": entity.get("layer", "0"),
            "entity_type": entity.get("entity_type", "UNKNOWN"),
            "geometry": geometry,
            "line_role": semantic.get("line_role") or semantic.get("line_type") or "unknown",
            "edge_semantic": semantic.get("edge_semantic", "unknown"),
            "piece_role": semantic.get("piece_role", "unknown"),
            "review": entity.get("review", "vlm_suggested"),
            "source": "gpu_dxf_parser",
            "confidence": entity.get("auto_confidence"),
        }

    def slug(value: Any, fallback: str) -> str:
        normalized = re.sub(r"[^a-z0-9_]+", "_", str(value or fallback).lower()).strip("_")
        return normalized or fallback

    def stable(kind: str, role: Any, index: int) -> str:
        width = 3 if kind == "notch" else 2
        return f"{case_id}:{kind}:{slug(role, kind)}:{index + 1:0{width}d}"

    design_semantics = {
        "category": annotations.get("sample", {}).get("category", "other"),
        "usage": annotations.get("scene", {}).get("usage", []),
        "style_tags": annotations.get("visual_style", {}).get("style_tags", []),
        "coverage": annotations.get("body_culture", {}).get("coverage", "unknown"),
        "fit": annotations.get("body_culture", {}).get("fit", "unknown"),
        "activity": annotations.get("body_culture", {}).get("activity", "unknown"),
        "visual_focus": annotations.get("body_culture", {}).get("visual_focus", "unknown"),
        "fabric_skin_friendliness": annotations.get("body_culture", {}).get("fabric_skin_friendliness", "unknown"),
        "target_gender": annotations.get("sample", {}).get("target_gender", "unknown"),
        "general_shape": annotations.get("body_type", {}).get("general_shape", "unknown"),
        "silhouette": annotations.get("silhouette", {}).get("shape", "unknown"),
    }

    candidates = list(manufacturing.get("piece_candidates", []) or [])
    if not candidates:
        candidates = [{
            "piece_instance_id": piece.get("id") or f"piece_{index + 1}",
            "piece_role": piece.get("role", "unknown"),
            "source_entity_ids": [entity.get("id") for entity in entities if entity.get("piece_cluster") == piece.get("id")],
            "bbox": piece.get("bbox"),
            "confidence": piece.get("confidence"),
            "source": "gpu_geometry_cluster",
        } for index, piece in enumerate(case.get("dxf", {}).get("pieces", []) or [])]
    seen_piece_ids = {p.get("piece_instance_id") or p.get("id") for p in candidates}
    for label in labels.values():
        legacy = label.get("piece_instance_id")
        if legacy and legacy not in seen_piece_ids:
            candidates.append({"piece_instance_id": legacy, "piece_role": label.get("piece_role", "unknown"), "source_entity_ids": []})
            seen_piece_ids.add(legacy)
    piece_id_map: dict[str, str] = {}
    piece_instances = []
    for index, piece in enumerate(candidates):
        legacy = piece.get("piece_instance_id") or piece.get("id") or f"piece_{index + 1}"
        role = piece.get("piece_role") or piece.get("role") or "unknown"
        piece_id = stable("piece", role, index)
        piece_id_map[str(legacy)] = piece_id
        boundary_ids = list(dict.fromkeys([
            *(piece.get("source_entity_ids", []) or []),
            *[label.get("dxf_entity_id") for label in labels.values() if label.get("piece_instance_id") == legacy],
        ]))
        piece_instances.append({
            "piece_id": piece_id, "piece_role": role,
            "boundary_entity_ids": [item for item in boundary_ids if item],
            "internal_entity_ids": [], "bbox": piece.get("bbox"),
            "confidence": piece.get("confidence"), "source": piece.get("source", "human_annotation"),
            "review": piece.get("review", "approved"),
        })

    chains = list(manufacturing.get("edge_chain_candidates", []) or [])
    known_chains = {chain.get("id") or chain.get("edge_chain_id") for chain in chains}
    for label in labels.values():
        legacy = label.get("edge_chain_id")
        if legacy and legacy not in known_chains:
            chains.append({"id": legacy, "piece_instance_id": label.get("piece_instance_id"), "edge_semantic": label.get("edge_semantic"), "source_entity_ids": []})
            known_chains.add(legacy)
    chain_id_map: dict[str, str] = {}
    edge_chains = []
    for index, chain in enumerate(chains):
        legacy = chain.get("id") or chain.get("edge_chain_id") or f"edge_{index + 1}"
        role = chain.get("edge_semantic") or chain.get("edge_role") or "unknown"
        chain_id = stable("edge", role, index)
        chain_id_map[str(legacy)] = chain_id
        ordered = sorted(
            [label for label in labels.values() if label.get("edge_chain_id") == legacy],
            key=lambda item: item.get("edge_chain_order", 0),
        )
        edge_chains.append({
            "edge_chain_id": chain_id,
            "piece_id": piece_id_map.get(str(chain.get("piece_instance_id"))),
            "edge_role": role,
            "ordered_entity_ids": [item.get("dxf_entity_id") for item in ordered] or chain.get("source_entity_ids", []),
            "direction": chain.get("direction", "forward"),
            "source": chain.get("source", "human_annotation"),
            "review": chain.get("review", "approved"),
        })

    atomic_entities = []
    for label in labels.values():
        suggestion = None
        if str(label.get("source", "")).startswith(("vlm", "gpu")):
            suggestion = {"label": label.get("line_role"), "confidence": label.get("confidence"), "source": label.get("source")}
        atomic_entities.append({
            "entity_id": label.get("dxf_entity_id"),
            "source": {"dxf_handle": label.get("dxf_handle"), "parent_handle": label.get("dxf_parent_handle"), "layer": label.get("dxf_layer", "0"), "entity_type": label.get("entity_type", "UNKNOWN")},
            "geometry": label.get("geometry", {}),
            "line_role": "fold_line" if label.get("line_role") == "fold" else label.get("line_role", "unknown"),
            "piece_id": piece_id_map.get(str(label.get("piece_instance_id"))),
            "edge_chain_id": chain_id_map.get(str(label.get("edge_chain_id"))),
            "suggestion": label.get("original_suggestion") or suggestion,
            "review": label.get("review", "approved"),
        })

    containment_relations = []
    for index, item in enumerate(manufacturing.get("containment_assignments", []) or []):
        piece_id = piece_id_map.get(str(item.get("piece_instance_id") or item.get("piece_id")))
        entity_id = item.get("dxf_entity_id") or item.get("entity_id")
        containment_relations.append({"relation_id": f"{case_id}:containment:{index + 1:03d}", "piece_id": piece_id, "entity_id": entity_id, "relation_type": "contained_by", "confidence": item.get("confidence"), "source": item.get("source", "geometry_containment")})
        for piece in piece_instances:
            if piece["piece_id"] == piece_id and entity_id and entity_id not in piece["internal_entity_ids"]:
                piece["internal_entity_ids"].append(entity_id)

    notch_labels = [label for label in labels.values() if label.get("entity_type") == "NOTCH_PAIR" or label.get("line_role") == "notch"]
    notches = []
    for index, label in enumerate(notch_labels):
        notches.append({
            "notch_id": stable("notch", "notch", index),
            "source_entity_ids": label.get("source_entity_ids") or [label.get("dxf_entity_id")],
            "source_layer": label.get("dxf_layer", "4"), "points": label.get("geometry", {}).get("points", []),
            "piece_id": piece_id_map.get(str(label.get("piece_instance_id"))),
            "edge_chain_id": chain_id_map.get(str(label.get("notch_edge_chain_id") or label.get("edge_chain_id"))),
            "position_on_edge": (label.get("notch_relation") or {}).get("position_on_edge"),
            "review": label.get("review", "approved"),
        })
    notch_edge_assignments = [{"notch_id": item["notch_id"], "edge_chain_id": item["edge_chain_id"], "piece_id": item["piece_id"], "position_on_edge": item["position_on_edge"]} for item in notches if item.get("edge_chain_id")]

    notch_id_by_entity: dict[str, str] = {}
    for notch in notches:
        for source_id in notch.get("source_entity_ids", []) or []:
            if source_id:
                notch_id_by_entity[str(source_id)] = notch["notch_id"]
    notch_alignment_relations = []
    for relation_index, relation in enumerate(manufacturing.get("notch_alignment_relations", []) or []):
        relation_type = relation.get("relation_type") or "unknown"
        pairs = []
        for pair in relation.get("pairs", []) or []:
            source_a = pair.get("notch_a_id")
            source_b = pair.get("notch_b_id")
            pairs.append({
                "pair_index": int(pair.get("pair_index") or 0),
                "notch_a_id": notch_id_by_entity.get(str(source_a), source_a),
                "notch_b_id": notch_id_by_entity.get(str(source_b), source_b) if source_b else None,
                "source_notch_a_id": source_a,
                "source_notch_b_id": source_b or None,
                "cardinality": "pair" if source_b else "single",
                "review": pair.get("review", "approved"),
            })
        notch_alignment_relations.append({
            "alignment_id": relation.get("id") or stable("alignment", relation_type, relation_index),
            "relation_type": relation_type,
            "display_name": relation.get("display_name", ""),
            "side_a": relation.get("side_a", ""),
            "side_b": relation.get("side_b", ""),
            "pairs": pairs,
            "review": relation.get("review", "approved"),
        })

    seam_relations = []
    for index, seam in enumerate(manufacturing.get("seam_pair_candidates", []) or []):
        if seam.get("review") not in {"accepted", "approved"}:
            continue
        chain_ids = seam.get("chain_ids") or [seam.get("edge_chain_a"), seam.get("edge_chain_b")]
        chain_a = chain_ids[0] if len(chain_ids) > 0 else None
        chain_b = chain_ids[1] if len(chain_ids) > 1 else None
        relation_type = seam.get("relation_type") or seam.get("edge_semantic") or "unknown"
        seam_relations.append({
            "seam_id": stable("seam", relation_type, index), "relation_type": relation_type,
            "piece_a": piece_id_map.get(str(seam.get("piece_a"))), "edge_chain_a": chain_id_map.get(str(chain_a)),
            "piece_b": piece_id_map.get(str(seam.get("piece_b"))), "edge_chain_b": chain_id_map.get(str(chain_b)),
            "direction": seam.get("direction", "same"), "notch_pairs": seam.get("notch_pairs", []), "review": seam.get("review"),
        })

    layer_annotations = [{"layer": layer, "layer_role": item.get("layer_role") or item.get("line_role") or "unknown", "confidence": item.get("confidence"), "source": item.get("source", "vlm"), "review": item.get("review", "vlm_suggested")} for layer, item in (manufacturing.get("layer_annotations", {}) or {}).items()]
    return {
        "ir_version": "1.0", "schema": "ai4manufacturing.pattern_ir.v1.0", "case_id": case_id,
        "created_at": now_iso(), "source_files": case.get("files", {}), "design_semantics": design_semantics,
        "layer_annotations": layer_annotations, "atomic_entities": atomic_entities,
        "piece_instances": piece_instances, "containment_relations": containment_relations,
        "edge_chains": edge_chains, "notches": notches, "notch_edge_assignments": notch_edge_assignments,
        "notch_alignment_relations": notch_alignment_relations, "seam_relations": seam_relations,
        "writeback_plan": {"order": ["atomic_entities", "piece_instances", "edge_chains", "notches", "seam_relations"], "preserve_source_geometry": True, "new_version_only": True},
        "review_history": manufacturing.get("writeback_iterations", []),
        "traceability": {"source_geometry": "dxf", "entity_count": len(atomic_entities), "writeback_appid": "AI4MANUFACTURING"},
        "quality": quality_report(case),
    }


def quality_report(case: dict[str, Any]) -> dict[str, Any]:
    dxf = case.get("dxf", {}) or {}
    entities = dxf.get("entities", [])
    seams = dxf.get("seams", []) or []
    unreviewed = [e["id"] for e in entities if e.get("review") != "approved"]
    unknown_lines = [
        e["id"] for e in entities
        if e.get("semantic", {}).get("line_type") in {"", "unknown", None}
    ]
    unknown_pieces = [
        e["id"] for e in entities
        if e.get("semantic", {}).get("piece_role") in {"", "unknown", None}
    ]
    piece_roles = sorted({
        e.get("semantic", {}).get("piece_role")
        for e in entities
        if e.get("semantic", {}).get("piece_role") not in {"", "unknown", None}
    })
    edge_semantics = sorted({
        e.get("semantic", {}).get("edge_semantic")
        for e in entities
        if e.get("semantic", {}).get("edge_semantic") not in {"", "unknown", None}
    })
    line_types = sorted({
        e.get("semantic", {}).get("line_type")
        for e in entities
        if e.get("semantic", {}).get("line_type") not in {"", "unknown", None}
    })
    key_line_types = {"outer_contour", "seam_allowance", "grainline", "notch", "internal_structure", "dart", "pleat", "fold_line"}
    key_edge_semantics = {"center_front", "center_back", "shoulder", "side_seam", "neckline", "armhole", "hem", "sleeve_cap", "underarm", "cuff_edge", "placket_edge", "collar_edge", "yoke_seam"}
    key_piece_roles = {"front_body", "back_body", "sleeve", "collar", "cuff", "placket", "yoke", "binding", "hem_band"}
    key_entities = [
        e for e in entities
        if e.get("semantic", {}).get("line_type") in key_line_types
        or e.get("semantic", {}).get("edge_semantic") in key_edge_semantics
        or e.get("semantic", {}).get("piece_role") in key_piece_roles
    ]
    unreviewed_key_entities = [e.get("id") for e in key_entities if e.get("review") != "approved"]
    low_confidence_key_entities = [
        e.get("id") for e in key_entities
        if (e.get("auto_confidence") or 0) < 0.72 and e.get("review") != "approved"
    ]
    required_piece_roles = ["front_body", "back_body"]
    if any(e.get("semantic", {}).get("piece_role") == "sleeve" for e in entities):
        required_piece_roles.append("sleeve")
    required_edge_semantics = ["neckline", "shoulder", "side_seam", "hem"]
    if "sleeve" in piece_roles:
        required_edge_semantics.extend(["sleeve_cap", "armhole"])
    missing_piece_roles = [role for role in required_piece_roles if role not in piece_roles]
    missing_edge_semantics = [edge for edge in required_edge_semantics if edge not in edge_semantics]
    approved_seams = [seam for seam in seams if seam.get("review") == "approved"]
    pending_seams = [seam for seam in seams if seam.get("review") != "approved"]
    seam_types = sorted({seam.get("type", "other") for seam in seams})
    missing_seam_types = []
    for seam_type in ["shoulder", "side_seam", "sleeve_to_armhole", "collar_to_neckline"]:
        if seam_type == "sleeve_to_armhole" and "sleeve" not in piece_roles:
            continue
        if seam_type == "collar_to_neckline" and "collar" not in piece_roles:
            continue
        if seam_type not in seam_types:
            missing_seam_types.append(seam_type)
    ir_ready = bool(entities) and not missing_piece_roles and not missing_edge_semantics and bool(seams)
    warning_items = [
        *(["No DXF entities parsed"] if not entities else []),
        *(["Some key DXF entities are pending review"] if unreviewed_key_entities else []),
        *(["Some key DXF entities have low confidence"] if low_confidence_key_entities else []),
        *(["Missing key piece roles: " + ", ".join(missing_piece_roles)] if missing_piece_roles else []),
        *(["Missing key edge semantics: " + ", ".join(missing_edge_semantics)] if missing_edge_semantics else []),
        *(["No seam relations annotated"] if not seams and entities else []),
        *(["Some seam relations are pending"] if pending_seams else []),
    ]
    return {
        "entity_count": len(entities),
        "unreviewed_line_count": len(unreviewed),
        "unknown_line_type_count": len(unknown_lines),
        "unknown_piece_role_count": len(unknown_pieces),
        "key_entity_count": len(key_entities),
        "unreviewed_key_entity_count": len(unreviewed_key_entities),
        "low_confidence_key_entity_count": len(low_confidence_key_entities),
        "piece_roles": piece_roles,
        "edge_semantics": edge_semantics,
        "line_types": line_types,
        "missing_piece_roles": missing_piece_roles,
        "missing_edge_semantics": missing_edge_semantics,
        "seam_count": len(seams),
        "approved_seam_count": len(approved_seams),
        "pending_seam_count": len(pending_seams),
        "seam_types": seam_types,
        "missing_seam_types": missing_seam_types,
        "ir_ready": ir_ready,
        "warnings": warning_items
    }


def has_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text or "")


def looks_mojibake(text: str) -> bool:
    if not text:
        return False
    recovered = recover_cad_text(text)
    noisy = sum(1 for ch in text if ch in "ÃÂÑÐ�")
    return noisy > 0 or (recovered != text and has_cjk(recovered))


DXF_TOOLCHAIN_CACHE: dict[str, Any] = {"checked_at": 0.0, "data": None}


def command_version(command: list[str], timeout: float = 3.0) -> str:
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            timeout=timeout,
            check=False,
        )
        return (result.stdout or "").strip().splitlines()[0][:160] if result.stdout else ""
    except Exception:
        return ""


def detect_dxf_toolchain(force: bool = False) -> dict[str, Any]:
    now = time.time()
    if not force and DXF_TOOLCHAIN_CACHE["data"] and now - DXF_TOOLCHAIN_CACHE["checked_at"] < 300:
        return DXF_TOOLCHAIN_CACHE["data"]

    def tool_entry(
        key: str,
        label: str,
        commands: list[str],
        role: str,
        recommended_use: str,
        parse_role: str,
        version_args: list[str] | None = None,
    ) -> dict[str, Any]:
        binary = ""
        for command in commands:
            path = shutil.which(command)
            if path:
                binary = path
                break
        version = command_version([binary] + (version_args or ["--version"])) if binary else ""
        return {
            "key": key,
            "label": label,
            "available": bool(binary),
            "path": binary,
            "version": version,
            "role": role,
            "parse_role": parse_role,
            "recommended_use": recommended_use,
        }

    python_packages: list[dict[str, Any]] = []
    for package, role in [
        ("ezdxf", "DXF 主解析/写回"),
        ("shapely", "几何关系与裁片聚类"),
        ("networkx", "裁片图/缝合图分析"),
    ]:
        try:
            module = __import__(package)
            version = getattr(module, "__version__", "")
            available = True
        except Exception:
            version = ""
            available = False
        python_packages.append({
            "key": package,
            "label": package,
            "available": available,
            "version": version,
            "role": role,
        })

    tools = [
        tool_entry(
            "oda_file_converter",
            "ODA File Converter",
            ["ODAFileConverter", "oda_file_converter"],
            "CAD 版本转换/兼容校验",
            "ezdxf 失败或 DXF 版本异常时，先转标准 DXF 再解析",
            "fallback_converter",
        ),
        tool_entry(
            "qcad",
            "QCAD/CAD headless",
            ["qcad", "qcad-bin"],
            "DXF 批处理、导出、截图/转换",
            "作为离线转换和预览补充，不作为语义解析主链路",
            "fallback_converter",
        ),
        tool_entry(
            "librecad",
            "LibreCAD",
            ["librecad"],
            "DXF 打开/人工检查",
            "更多是人工校验工具，服务器自动化价值有限",
            "manual_check",
        ),
        tool_entry(
            "blender",
            "Blender headless",
            ["blender"],
            "3D 渲染、布料模拟、可视化",
            "用于 Pattern IR 生成 3D 预览，不建议直接解析服装 DXF 语义",
            "render_simulation",
            ["--version"],
        ),
        tool_entry(
            "freecad",
            "FreeCAD headless",
            ["FreeCADCmd", "freecadcmd", "FreeCAD"],
            "CAD 几何转换/STEP/DXF 兼容",
            "可作为几何转换补充，服装语义仍回到 Pattern IR",
            "fallback_converter",
        ),
        tool_entry(
            "inkscape",
            "Inkscape headless",
            ["inkscape"],
            "SVG/PDF 渲染转换",
            "适合预览图转换，不适合解析 DXF 语义",
            "preview_converter",
        ),
    ]

    ezdxf_available = any(pkg["key"] == "ezdxf" and pkg["available"] for pkg in python_packages)
    fallback_available = any(t["available"] and t["parse_role"] == "fallback_converter" for t in tools)
    render_available = any(t["available"] and t["parse_role"] == "render_simulation" for t in tools)
    result = {
        "checked_at": now_iso(),
        "primary_parser": "ezdxf" if ezdxf_available else "legacy_builtin",
        "primary_parser_available": ezdxf_available,
        "recommended_pipeline": [
            "ezdxf 读取 DXF 实体、图层、中文文字和曲线",
            "Pattern IR 表达裁片、边语义、缝合关系和制造约束",
            "ODA/QCAD/FreeCAD 只在失败文件上做版本转换或兼容修复",
            "Blender/CLO3D 用于 3D 模拟和渲染验证，不作为 DXF 语义解析主链路",
        ],
        "decision": "不要把 Blender/CLO3D 当 DXF 主解析器；主链路应是 ezdxf + CAD 兼容转换 + Pattern IR。",
        "fallback_converter_available": fallback_available,
        "render_simulation_available": render_available,
        "python_packages": python_packages,
        "tools": tools,
    }
    DXF_TOOLCHAIN_CACHE.update({"checked_at": now, "data": result})
    return result


def build_dxf_report(case: dict[str, Any]) -> dict[str, Any]:
    dxf_path = first_dxf_path(case)
    dxf = case.get("dxf", {}) or {}
    entities = dxf.get("entities", []) or []
    stats = dxf.get("stats", {}) or {}
    metadata = dxf.get("metadata", {}) or {}

    entity_type_counts: dict[str, int] = {}
    layer_counts: dict[str, int] = {}
    line_type_counts: dict[str, int] = {}
    piece_role_counts: dict[str, int] = {}
    text_hints: list[dict[str, Any]] = []
    mojibake_count = 0

    for entity in entities:
        entity_type = entity.get("entity_type") or "UNKNOWN"
        layer = entity.get("layer") or "0"
        semantic = entity.get("semantic", {}) or {}
        line_type = semantic.get("line_type") or "unknown"
        piece_role = semantic.get("piece_role") or "unknown"
        entity_type_counts[entity_type] = entity_type_counts.get(entity_type, 0) + 1
        layer_counts[layer] = layer_counts.get(layer, 0) + 1
        line_type_counts[line_type] = line_type_counts.get(line_type, 0) + 1
        piece_role_counts[piece_role] = piece_role_counts.get(piece_role, 0) + 1
        text = entity.get("text") or ""
        if text:
            recovered = recover_cad_text(text)
            if looks_mojibake(text):
                mojibake_count += 1
            text_hints.append({
                "id": entity.get("id"),
                "text": recovered,
                "raw_text": text,
                "layer": layer,
                "piece_role_hint": text_piece_role(recovered),
                "line_type_hint": text_line_type(recovered),
            })

    closed_candidates = [
        entity for entity in entities
        if entity.get("closed") and len(entity.get("points", []) or []) >= 4
    ]
    large_closed_candidates = sorted(
        closed_candidates,
        key=lambda entity: bbox_area(entity_bbox(entity)),
        reverse=True
    )[:20]
    outer_contour_candidates = [
        {
            "id": entity.get("id"),
            "layer": entity.get("layer"),
            "entity_type": entity.get("entity_type"),
            "area": round(bbox_area(entity_bbox(entity)), 2),
            "piece_role": entity.get("semantic", {}).get("piece_role", "unknown"),
        }
        for entity in large_closed_candidates
    ]

    unknown_line_count = sum(1 for entity in entities if (entity.get("semantic", {}) or {}).get("line_type") in {"", None, "unknown"})
    unknown_piece_count = sum(1 for entity in entities if (entity.get("semantic", {}) or {}).get("piece_role") in {"", None, "unknown"})
    text_count = len(text_hints)
    mojibake_ratio = (mojibake_count / text_count) if text_count else 0

    warnings: list[str] = []
    if not dxf_path:
        warnings.append("missing_dxf")
    if dxf_path and not entities:
        warnings.append("no_entities_parsed")
    if text_count == 0 and entities:
        warnings.append("no_text_entities")
    if mojibake_ratio > 0.2:
        warnings.append("text_mojibake_risk")
    if not outer_contour_candidates and entities:
        warnings.append("no_closed_contour_candidates")
    if unknown_line_count > max(20, len(entities) * 0.5):
        warnings.append("many_unknown_line_types")
    if unknown_piece_count > max(20, len(entities) * 0.5):
        warnings.append("many_unknown_piece_roles")

    if not dxf_path:
        suggested_status = "missing_dxf"
    elif not entities or mojibake_ratio > 0.5:
        suggested_status = "needs_cleaning"
    elif warnings:
        suggested_status = "parseable_with_warnings"
    else:
        suggested_status = "dxf_parseable"

    return {
        "case_id": case.get("case_id"),
        "has_dxf": bool(dxf_path),
        "dxf_file": str(dxf_path.name) if dxf_path else "",
        "parser": stats.get("parser") or metadata.get("parser") or "not_parsed",
        "dxfversion": metadata.get("dxfversion", ""),
        "acad_release": metadata.get("acad_release", ""),
        "encoding": metadata.get("encoding", ""),
        "entity_count": len(entities),
        "entity_type_counts": entity_type_counts,
        "layer_count": len(layer_counts),
        "layer_counts": layer_counts,
        "text_count": text_count,
        "text_hints": text_hints[:120],
        "mojibake_count": mojibake_count,
        "mojibake_ratio": round(mojibake_ratio, 3),
        "outer_contour_candidate_count": len(outer_contour_candidates),
        "outer_contour_candidates": outer_contour_candidates,
        "line_type_counts": line_type_counts,
        "piece_role_counts": piece_role_counts,
        "unknown_line_type_count": unknown_line_count,
        "unknown_piece_role_count": unknown_piece_count,
        "auditor_errors": metadata.get("auditor_errors", 0),
        "warnings": warnings,
        "suggested_status": suggested_status,
        "toolchain": detect_dxf_toolchain(),
    }


TRAINING_READY_STATUSES = {"semantic_reviewed", "pattern_reviewed", "ir_generated", "approved"}


def case_file_flags(case: dict[str, Any]) -> dict[str, bool]:
    rels = [rel for paths in case.get("files", {}).values() for rel in paths]
    cdir = case_path(case.get("case_id", ""))
    cad_aux_exts = (".ets", ".rul", ".prj")
    return {
        "has_image": any(is_probably_image(Path(rel).name, "", file_head(cdir / rel)) for rel in rels),
        "has_dxf": any(str(rel).lower().endswith(".dxf") for rel in rels),
        "has_et": any(str(rel).lower().endswith(cad_aux_exts) for rel in rels),
    }


def semantic_review_complete(annotations: dict[str, Any]) -> bool:
    sections = ["sample", "scene", "visual_style", "body_culture", "silhouette", "pattern", "fabric", "craft"]
    reviewed = 0
    for section in sections:
        values = annotations.get(section, {})
        if isinstance(values, dict) and values.get("review") == "approved":
            reviewed += 1
    status = annotations.get("sample", {}).get("category") not in {"", None, "unknown"}
    return status and reviewed >= 4


def training_readiness(case: dict[str, Any]) -> dict[str, Any]:
    annotations = case.get("annotations", {}) or {}
    quality = case.get("quality") or quality_report(case)
    flags = case_file_flags(case)
    missing: list[str] = []
    if not flags["has_image"]:
        missing.append("image")
    if not flags["has_dxf"]:
        missing.append("dxf")
    if not semantic_review_complete(annotations) and case.get("status") not in TRAINING_READY_STATUSES:
        missing.append("semantic_review")
    if case.get("status") in {"pattern_reviewed", "ir_generated", "approved"} and not quality.get("ir_ready"):
        missing.append("pattern_ir_quality")
    return {
        "ready_for_semantic_training": flags["has_image"] and "semantic_review" not in missing,
        "ready_for_pattern_training": flags["has_dxf"] and bool(quality.get("ir_ready")),
        "missing": missing,
        "file_flags": flags,
        "quality": {
            "ir_ready": bool(quality.get("ir_ready")),
            "entity_count": quality.get("entity_count", 0),
            "unknown_line_type_count": quality.get("unknown_line_type_count", 0),
            "unknown_piece_role_count": quality.get("unknown_piece_role_count", 0),
            "seam_count": quality.get("seam_count", 0),
            "warnings": quality.get("warnings", []),
        },
    }


def training_record(case: dict[str, Any]) -> dict[str, Any]:
    ir_path = case_path(case.get("case_id", "")) / "pattern_ir.json"
    ir = read_json(ir_path, None)
    if ir is None:
        ir = build_ir(case)
    return {
        "case_id": case.get("case_id"),
        "title": case.get("title", ""),
        "status": case.get("status", "collected"),
        "created_at": case.get("created_at", ""),
        "updated_at": case.get("updated_at", ""),
        "collection_fields": case.get("collection_fields", {}),
        "files": case.get("files", {}),
        "annotations": case.get("annotations", {}),
        "vlm": {
            "ok": bool(case.get("vlm", {}).get("ok")),
            "error": case.get("vlm", {}).get("error", ""),
            "model": case.get("vlm", {}).get("model", ""),
        },
        "dxf_report": build_dxf_report(case),
        "readiness": training_readiness(case),
        "pattern_ir": ir,
    }


def dataset_summary() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    counters = {
        "total": 0,
        "with_image": 0,
        "with_dxf": 0,
        "with_et": 0,
        "vlm_ok": 0,
        "semantic_ready": 0,
        "pattern_ready": 0,
    }
    status_counts: dict[str, int] = {}
    category_counts: dict[str, int] = {}
    for path in sorted(CASES_ROOT.glob("*/case.json")):
        case = read_json(path, {})
        if not case:
            continue
        readiness = training_readiness(case)
        flags = readiness["file_flags"]
        annotations = case.get("annotations", {}) or {}
        sample = annotations.get("sample", {}) or {}
        status = case.get("status", "collected")
        category = sample.get("category", "unknown")
        counters["total"] += 1
        counters["with_image"] += int(flags["has_image"])
        counters["with_dxf"] += int(flags["has_dxf"])
        counters["with_et"] += int(flags["has_et"])
        counters["vlm_ok"] += int(bool(case.get("vlm", {}).get("ok")))
        counters["semantic_ready"] += int(readiness["ready_for_semantic_training"])
        counters["pattern_ready"] += int(readiness["ready_for_pattern_training"])
        status_counts[status] = status_counts.get(status, 0) + 1
        category_counts[category] = category_counts.get(category, 0) + 1
        rows.append({
            "case_id": case.get("case_id"),
            "title": case.get("title", ""),
            "status": status,
            "category": category,
            "customer": (case.get("collection_fields", {}) or {}).get("customer", ""),
            "style_name": (case.get("collection_fields", {}) or {}).get("style_name", ""),
            "ready_for_semantic_training": readiness["ready_for_semantic_training"],
            "ready_for_pattern_training": readiness["ready_for_pattern_training"],
            "missing": readiness["missing"],
            "entity_count": readiness["quality"]["entity_count"],
            "warnings": readiness["quality"]["warnings"],
        })
    return {
        "generated_at": now_iso(),
        "counters": counters,
        "status_counts": status_counts,
        "category_counts": category_counts,
        "rows": rows,
    }


def write_training_dataset_jsonl() -> Path:
    out = DATA_ROOT / "exports" / "training_dataset.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for path in sorted(CASES_ROOT.glob("*/case.json")):
            case = read_json(path, {})
            if not case:
                continue
            f.write(json.dumps(training_record(case), ensure_ascii=False) + "\n")
    write_json(DATA_ROOT / "exports" / "dataset_summary.json", dataset_summary())
    return out


def create_annotation_backup() -> dict[str, Any]:
    backup_dir = DATA_ROOT / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    timestamp = time.strftime("%Y%m%d_%H%M%S")
    archive = backup_dir / f"ai4m_annotation_backup_{timestamp}.tar.gz"
    summary = dataset_summary()
    manifest = {
        "created_at": now_iso(),
        "data_root": str(DATA_ROOT),
        "case_count": summary.get("counters", {}).get("total", 0),
        "summary": summary.get("counters", {}),
        "toolchain": detect_dxf_toolchain(),
        "contents": ["cases", "exports", "local_import_reports", "schema.json"],
    }
    write_training_dataset_jsonl()
    with tarfile.open(archive, "w:gz") as tar:
        manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
        info = tarfile.TarInfo("MANIFEST.json")
        info.size = len(manifest_bytes)
        info.mtime = time.time()
        tar.addfile(info, io.BytesIO(manifest_bytes))
        if SCHEMA_PATH.exists():
            tar.add(SCHEMA_PATH, arcname="schema.json")
        for rel_name in ["cases", "exports"]:
            path = DATA_ROOT / rel_name
            if path.exists():
                tar.add(path, arcname=rel_name, filter=lambda item: None if "/backups/" in item.name or item.name.startswith("backups") else item)
        for report in DATA_ROOT.glob("local_import_report_*.json"):
            tar.add(report, arcname=f"reports/{report.name}")
    return {
        "filename": archive.name,
        "path": str(archive),
        "size": archive.stat().st_size,
        "url": f"/exports/backups/{archive.name}",
        "manifest": manifest,
    }


def directory_size(path: Path) -> int:
    total = 0
    if not path.exists():
        return total
    for item in path.rglob("*"):
        try:
            if item.is_file():
                total += item.stat().st_size
        except Exception:
            continue
    return total


def system_health() -> dict[str, Any]:
    # Health checks must stay constant-time. Scanning every case JSON and the
    # multi-GB data root here previously exhausted CPU and made Cloudflare
    # report 502 while the actual API and data were healthy.
    summary = read_json(DATA_ROOT / "exports" / "dataset_summary.json", {}) or {}
    disk = shutil.disk_usage(DATA_ROOT)
    backup_dir = DATA_ROOT / "backups"
    backups = sorted(backup_dir.glob("*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True) if backup_dir.exists() else []
    vlm_base = os.environ.get("VLM_API_BASE", DEFAULT_VLM_API_BASE).rstrip("/")
    vlm_service_health: dict[str, Any] = {"checked": False}
    if vlm_base:
        health_url = re.sub(r"/v1/?$", "", vlm_base).rstrip("/") + "/health"
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            vlm_service_health = {
                "checked": True,
                "ok": bool(body.get("ok")),
                "model_loaded": bool(body.get("model_loaded")),
            }
        except Exception as exc:
            vlm_service_health = {"checked": True, "ok": False, "error": type(exc).__name__}
    return {
        "ok": True,
        "checked_at": now_iso(),
        "server": {
            "host": HOST,
            "port": PORT,
            "data_root": str(DATA_ROOT),
        },
        "data": {
            "summary": summary.get("counters", {}),
            "data_root_size": None,
            "summary_source": "cached_export",
            "backup_count": len(backups),
            "latest_backup": {
                "filename": backups[0].name,
                "size": backups[0].stat().st_size,
                "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(backups[0].stat().st_mtime)),
                "url": f"/exports/backups/{backups[0].name}",
            } if backups else None,
        },
        "disk": {
            "total": disk.total,
            "used": disk.used,
            "free": disk.free,
            "free_ratio": round(disk.free / disk.total, 4) if disk.total else 0,
        },
        "vlm": {
            "configured": bool(vlm_base),
            "api_base": vlm_base,
            "model": os.environ.get("VLM_MODEL", "qwen2.5-vl"),
            "service": vlm_service_health,
        },
        "dxf": {
            # Never run toolchain probe inside /api/health — under load it stalls
            # ThreadingHTTPServer workers and trips the watchdog restart loop.
            "toolchain": DXF_TOOLCHAIN_CACHE.get("data") or {"cached": False},
        },
        "jobs": {
            "vlm": BATCH_PREANNOTATE_JOB,
            "cad": BATCH_CAD_JOB,
        },
    }


def case_list_meta_path(case_id: str) -> Path:
    return case_path(case_id) / "case_meta.json"


def case_list_row(case: dict[str, Any]) -> dict[str, Any]:
    annotations = case.get("annotations", {}) if isinstance(case.get("annotations"), dict) else {}
    sample = annotations.get("sample", {}) if isinstance(annotations.get("sample"), dict) else {}
    collection_fields = case.get("collection_fields", {}) if isinstance(case.get("collection_fields"), dict) else {}
    quality = case.get("quality") if isinstance(case.get("quality"), dict) else {}
    files = case.get("files", {}) if isinstance(case.get("files"), dict) else {}
    file_values = [
        str(rel)
        for paths in files.values()
        if isinstance(paths, list)
        for rel in paths
    ]
    dxf_revision = case.get("dxf_revision", {}) if isinstance(case.get("dxf_revision"), dict) else {}
    dxf = case.get("dxf", {}) if isinstance(case.get("dxf"), dict) else {}
    stats = dxf.get("stats", {}) if isinstance(dxf.get("stats"), dict) else {}
    case_id = str(case.get("case_id") or "")
    row = {
        "case_id": case_id,
        "title": case.get("title", ""),
        "status": case.get("status", "collected"),
        "created_at": case.get("created_at"),
        "updated_at": case.get("updated_at"),
        "customer": collection_fields.get("customer", ""),
        "style_name": collection_fields.get("style_name", ""),
        "fabric_text": collection_fields.get("fabric_text", ""),
        "craft_text": collection_fields.get("craft_text", ""),
        "collector": sample.get("collector", "unknown"),
        "channel": sample.get("collection_channel", "unknown"),
        "category": sample.get("category", "unknown"),
        "vlm_ok": bool((case.get("vlm", {}) if isinstance(case.get("vlm"), dict) else {}).get("ok")),
        "entity_count": stats.get("entity_count", 0),
        "unknown_line_type_count": quality.get("unknown_line_type_count", 0),
        "unreviewed_line_count": quality.get("unreviewed_line_count", 0),
        "dxf_uploaded_at": dxf_revision.get("uploaded_at"),
        "dxf_upload_filename": dxf_revision.get("uploaded_filename"),
        "dxf_upload_sha256": dxf_revision.get("sha256"),
        "dxf_revision": dxf_revision.get("revision"),
        "has_image": any(Path(rel).suffix.lower() in IMAGE_EXTS for rel in file_values),
        "has_dxf": any(rel.lower().endswith(".dxf") for rel in file_values),
        "has_et": any(rel.lower().endswith((".ets", ".rul", ".prj")) for rel in file_values),
    }
    for key in (
        "issue_pool",
        "issue_reason",
        "rework_assignee_batch",
        "annotation_batch_force",
        "completion_cohort",
    ):
        if case.get(key) not in (None, ""):
            row[key] = case.get(key)
    return row


def write_case_list_meta(case: dict[str, Any]) -> dict[str, Any]:
    row = case_list_row(case)
    case_id = row.get("case_id")
    if case_id:
        # Preserve queue tags that live only on case_meta (e.g. neckline_rework).
        existing = read_json(case_list_meta_path(str(case_id)), {}) or {}
        completed = row.get("status") in {"ir_generated", "approved"}
        for key in (
            "issue_pool",
            "issue_reason",
            "rework_assignee_batch",
            "annotation_batch_force",
            "completion_cohort",
        ):
            if completed and key in {"issue_pool", "issue_reason", "rework_assignee_batch"}:
                row.pop(key, None)
                continue
            if row.get(key) in (None, "") and existing.get(key) not in (None, ""):
                row[key] = existing.get(key)
        write_json(case_list_meta_path(str(case_id)), row)
    return row


def guided_case_view(case: dict[str, Any]) -> dict[str, Any]:
    """Return the fields the guided reviewer needs without the full DXF geometry."""
    view = dict(case)
    source_dxf = case.get("dxf", {}) or {}
    dxf = dict(source_dxf)
    semantic_counts: dict[str, dict[str, int]] = {
        "piece_role": {},
        "line_type": {},
        "edge_semantic": {},
    }
    entities = source_dxf.get("entities", []) or []
    for entity in entities:
        semantic = entity.get("semantic", {}) or {}
        for key, counts in semantic_counts.items():
            value = semantic.get(key, "unknown") or "unknown"
            counts[value] = counts.get(value, 0) + 1
    dxf["entity_count"] = len(entities)
    dxf["piece_count"] = len(source_dxf.get("pieces", []) or [])
    dxf["semantic_counts"] = semantic_counts
    dxf.pop("entities", None)
    dxf.pop("pieces", None)
    view["dxf"] = dxf
    return view


def run_local_import_job(data: dict[str, Any]) -> dict[str, Any]:
    source_dir = Path(str(data.get("source_dir") or "")).expanduser()
    workbook_value = str(data.get("workbook") or "").strip()
    workbook = Path(workbook_value).expanduser() if workbook_value else None
    if not source_dir:
        raise ValueError("source_dir_required")
    if not source_dir.exists() or not source_dir.is_dir():
        raise FileNotFoundError(f"source_dir_not_found: {source_dir}")
    script = ROOT / "tools" / "import_local_collection.py"
    command = [
        sys.executable,
        str(script),
        str(source_dir),
        "--cases-root",
        str(CASES_ROOT),
    ]
    if workbook:
        command.extend(["--workbook", str(workbook)])
    if data.get("overwrite"):
        command.append("--overwrite")
    if data.get("update_existing", True):
        command.append("--update-existing")
    if data.get("dry_run"):
        command.append("--dry-run")

    result = subprocess.run(
        command,
        cwd=str(ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        timeout=int(data.get("timeout_seconds") or 900),
        check=False,
    )
    parsed_stdout: dict[str, Any] = {}
    try:
        parsed_stdout = json.loads(result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "{}")
    except Exception:
        parsed_stdout = {}
    ok = result.returncode == 0
    return {
        "ok": ok,
        "command": command,
        "returncode": result.returncode,
        "stdout": result.stdout[-4000:],
        "stderr": result.stderr[-4000:],
        "result": parsed_stdout,
        "summary": dataset_summary() if ok and not data.get("dry_run") else None,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "AI4MAnnotation/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{now_iso()}] {self.address_string()} {fmt % args}")

    def send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path: Path, content_type: str | None = None) -> None:
        if not path.exists() or not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type or mimetypes.guess_type(path.name)[0] or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length)

    def parse_json_body(self) -> Any:
        body = self.read_body()
        if not body:
            return {}
        return json.loads(body.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/schema":
                self.send_json(load_schema())
            elif path == "/api/health":
                self.send_json(system_health())
            elif path == "/api/dxf-toolchain":
                query = urllib.parse.parse_qs(parsed.query)
                self.send_json({"ok": True, "toolchain": detect_dxf_toolchain(force=query.get("refresh", ["0"])[0] == "1")})
            elif path == "/api/batch/preannotate/status":
                self.send_json(BATCH_PREANNOTATE_JOB)
            elif path == "/api/batch/cad/status":
                self.send_json(BATCH_CAD_JOB)
            elif path == "/api/vlm/queue":
                # Frontend polls every few seconds from multiple tabs; serve a 1s snapshot
                # so ThreadingHTTPServer does not spawn a worker storm under GIL.
                now_ts = time.time()
                cached = VLM_QUEUE_SNAPSHOT_CACHE.get("payload")
                if cached is not None and now_ts - float(VLM_QUEUE_SNAPSHOT_CACHE.get("checked_at") or 0) < 1.0:
                    self.send_json(cached)
                    return
                with VLM_QUEUE_LOCK:
                    queue_state = dict(VLM_QUEUE_STATE)
                    queue_state["queued"] = VLM_JOB_QUEUE.qsize()
                    queue_state["busy"] = bool(queue_state.get("running") or queue_state["queued"])
                    active = [
                        {
                            "job_id": item.get("job_id"),
                            "status": item.get("status"),
                            "created_at": item.get("created_at"),
                            "started_at": item.get("started_at"),
                            "case_id": (item.get("payload") or {}).get("case_id"),
                            "layer": (item.get("payload") or {}).get("layer"),
                            "task_mode": (item.get("payload") or {}).get("task_mode"),
                        }
                        for item in VLM_JOBS.values()
                        if item.get("status") in {"queued", "running"}
                    ]
                payload = {"ok": True, "queue": queue_state, "active_jobs": active}
                VLM_QUEUE_SNAPSHOT_CACHE["payload"] = payload
                VLM_QUEUE_SNAPSHOT_CACHE["checked_at"] = now_ts
                self.send_json(payload)
            elif path.startswith("/api/vlm/jobs/"):
                job_id = safe_name(path.rsplit("/", 1)[-1])
                with VLM_QUEUE_LOCK:
                    job = dict(VLM_JOBS.get(job_id) or {})
                if not job:
                    self.send_json({"ok": False, "error": "vlm_job_not_found"}, 404)
                else:
                    job.pop("payload", None)
                    self.send_json({"ok": True, **job})
            elif path == "/api/dataset/summary":
                self.send_json({"ok": True, "summary": dataset_summary()})
            elif path == "/api/dxf-uploads":
                query = urllib.parse.parse_qs(parsed.query)
                limit = int(query.get("limit", ["100"])[0] or 100)
                uploads = recent_dxf_uploads(limit)
                self.send_json({"ok": True, "total": len(read_json(DXF_UPLOAD_LOG_PATH, []) or []), "uploads": uploads, "storage": "autodl_server"})
            elif path == "/api/backups":
                backup_dir = DATA_ROOT / "backups"
                backups = []
                if backup_dir.exists():
                    for item in sorted(backup_dir.glob("*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True)[:10]:
                        backups.append({
                            "filename": item.name,
                            "size": item.stat().st_size,
                            "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(item.stat().st_mtime)),
                            "url": f"/exports/backups/{item.name}",
                        })
                self.send_json({"ok": True, "backups": backups})
            elif path == "/api/cases":
                query = urllib.parse.parse_qs(parsed.query)
                status_filter = query.get("status", [""])[0]
                search = query.get("search", [""])[0].strip().lower()
                cases = self.list_cases(status_filter=status_filter)
                if search:
                    cases = [item for item in cases if any(search in str(item.get(key, "")).lower() for key in ("case_id", "title", "customer", "style_name"))]
                total = len(cases)
                page = max(1, int(query.get("page", ["1"])[0] or 1))
                requested_page_size = int(query.get("page_size", ["0"])[0] or 0)
                page_size = min(100, max(1, requested_page_size)) if requested_page_size else max(total, 1)
                start = (page - 1) * page_size
                self.send_json({"cases": cases[start:start + page_size], "total": total, "page": page, "page_size": page_size, "has_more": start + page_size < total, "source": "autodl_live"})
            elif path.startswith("/api/cases/") and path.endswith("/ir"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                ir = build_ir(case)
                write_json(case_path(case_id) / "pattern_ir.json", ir)
                self.send_json(ir)
            elif path.startswith("/api/cases/") and path.endswith("/dxf-report"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                self.send_json({"ok": True, "report": build_dxf_report(case)})
            elif path.startswith("/api/cases/") and path.endswith("/generated-artifacts"):
                case_id = path.split("/")[3]
                index = read_json(case_path(case_id) / "generated-artifacts" / "index.json", {"case_id": case_id, "versions": []})
                self.send_json({"ok": True, "storage": "gpu_server", **index})
            elif path.startswith("/api/cases/") and path.endswith("/dxf-entities"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                dxf = case.get("dxf", {}) if isinstance(case.get("dxf"), dict) else {}
                entities = dxf.get("entities") or []
                self.send_json({
                    "ok": True,
                    "case_id": case_id,
                    "source": "autodl",
                    "entity_count": len(entities),
                    "entities": [self.dxf_entity_summary(entity) for entity in entities],
                    "metadata": dxf.get("metadata", {}),
                    "stats": dxf.get("stats", {}),
                })
            elif path.startswith("/api/cases/") and path.endswith("/original.dxf"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                original = first_dxf_path(case)
                if not original or not original.exists():
                    self.send_error(404)
                    return
                self.send_file(original, "application/dxf")
            elif path.startswith("/api/cases/"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                query = urllib.parse.parse_qs(parsed.query)
                self.send_json(guided_case_view(case) if query.get("view", [""])[0] == "guided" else case)
            elif path.startswith("/files/"):
                _, _, case_id, *rest = path.split("/")
                file_path = case_path(urllib.parse.unquote(case_id)) / urllib.parse.unquote("/".join(rest))
                self.send_file(file_path)
            elif path.startswith("/generated-artifacts/"):
                parts = [urllib.parse.unquote(part) for part in path.split("/") if part]
                if len(parts) != 4:
                    self.send_error(404)
                    return
                _, case_id, version, filename = parts
                artifact_path = case_path(case_id) / "generated-artifacts" / safe_name(version) / safe_name(filename)
                self.send_file(artifact_path)
            elif path.startswith("/exports/") and path.endswith(".svg"):
                case_id = Path(path).stem
                case = self.load_case(case_id)
                query = urllib.parse.parse_qs(parsed.query)
                svg = render_svg(case.get("dxf", {}).get("entities", []), preview=query.get("full", ["0"])[0] != "1")
                out = case_path(case_id) / "dxf_preview.svg"
                out.write_text(svg, encoding="utf-8")
                self.send_file(out, "image/svg+xml")
            elif path.startswith("/exports/backups/"):
                filename = safe_name(urllib.parse.unquote(Path(path).name))
                self.send_file(DATA_ROOT / "backups" / filename, "application/gzip")
            elif path == "/exports/training_dataset.jsonl":
                out = write_training_dataset_jsonl()
                self.send_file(out, "application/x-ndjson; charset=utf-8")
            elif path == "/exports/dataset_summary.json":
                out = DATA_ROOT / "exports" / "dataset_summary.json"
                write_json(out, dataset_summary())
                self.send_file(out, "application/json; charset=utf-8")
            elif path.startswith("/exports/") and path.endswith(".annotated.dxf"):
                filename = urllib.parse.unquote(Path(path).name)
                case_id = filename.removesuffix(".annotated.dxf")
                case = self.load_case(case_id)
                out = write_annotated_dxf(case)
                self.send_file(out, "application/dxf")
            elif path.startswith("/exports/") and path.endswith(".dxf"):
                case_id = Path(path).stem
                case = self.load_case(case_id)
                clean_dxf = case_path(case_id) / "clean.dxf"
                if clean_dxf.exists():
                    self.send_file(clean_dxf, "application/dxf")
                    return
                original = first_dxf_path(case)
                if original:
                    self.send_file(original, "application/dxf")
                    return
                self.send_error(404)
            else:
                if path == "/":
                    static_path = STATIC_ROOT / "guided.html"
                else:
                    static_path = STATIC_ROOT / path.lstrip("/")
                self.send_file(static_path)
        except Exception:
            traceback.print_exc()
            self.send_json({"error": "server_error", "trace": traceback.format_exc()}, 500)

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path == "/api/cases":
                self.create_case()
            elif path == "/api/backup":
                self.send_json({"ok": True, "backup": create_annotation_backup()})
            elif path == "/api/import/local":
                data = self.parse_json_body()
                try:
                    result = run_local_import_job(data)
                except (FileNotFoundError, ValueError) as exc:
                    self.send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self.send_json(result, 200 if result.get("ok") else 500)
            elif path == "/api/batch/preannotate":
                data = self.parse_json_body()
                if BATCH_PREANNOTATE_JOB.get("running"):
                    self.send_json({"ok": False, "error": "batch_preannotate_already_running", "job": BATCH_PREANNOTATE_JOB}, 409)
                    return
                force = bool(data.get("force", False))
                limit = int(data.get("limit", 0) or 0)
                requested_ids = data.get("case_ids") or []
                if requested_ids:
                    case_ids = [safe_name(str(x)) for x in requested_ids]
                else:
                    case_ids = [p.parent.name for p in sorted(CASES_ROOT.glob("*/case.json"))]
                    if not force:
                        filtered: list[str] = []
                        for case_id in case_ids:
                            case = read_json(case_path(case_id) / "case.json", {})
                            if not case.get("vlm", {}).get("ok") and case.get("status") not in {"semantic_reviewed", "approved"}:
                                filtered.append(case_id)
                        case_ids = filtered
                if limit > 0:
                    case_ids = case_ids[:limit]
                thread = threading.Thread(target=batch_preannotate_worker, args=(case_ids, force), daemon=True)
                thread.start()
                self.send_json({"ok": True, "started": len(case_ids), "job": BATCH_PREANNOTATE_JOB})
            elif path == "/api/vlm/dxf-layer":
                data = self.parse_json_body()
                if not isinstance(data.get("entities"), list):
                    self.send_json({"ok": False, "error": "entities_required"}, 400)
                    return
                data["layer"] = resolve_vlm_layer(data)
                try:
                    self.send_json(queued_dxf_layer_vlm(data))
                except Exception as exc:
                    traceback.print_exc()
                    self.send_json({"ok": False, "error": "dxf_vlm_failed", "message": str(exc)}, 502)
            elif path == "/api/vlm/jobs":
                data = self.parse_json_body()
                if not isinstance(data.get("entities"), list):
                    self.send_json({"ok": False, "error": "entities_required"}, 400)
                    return
                data["layer"] = resolve_vlm_layer(data)
                self.send_json({"ok": True, **enqueue_vlm_job(data)}, 202)
            elif path == "/api/vlm/queue/clear":
                data = self.parse_json_body()
                self.send_json(clear_vlm_queue(cancel_running=bool((data or {}).get("cancel_running", True))))
            elif path == "/api/batch/cad":
                data = self.parse_json_body()
                if BATCH_CAD_JOB.get("running"):
                    self.send_json({"ok": False, "error": "batch_cad_already_running", "job": BATCH_CAD_JOB}, 409)
                    return
                force = bool(data.get("force", False))
                limit = int(data.get("limit", 0) or 0)
                requested_ids = data.get("case_ids") or []
                if requested_ids:
                    case_ids = [safe_name(str(x)) for x in requested_ids]
                else:
                    case_ids = []
                    for p in sorted(CASES_ROOT.glob("*/case.json")):
                        case = read_json(p, {})
                        if first_dxf_path(case):
                            case_ids.append(p.parent.name)
                if limit > 0:
                    case_ids = case_ids[:limit]
                thread = threading.Thread(target=batch_cad_worker, args=(case_ids, force), daemon=True)
                thread.start()
                self.send_json({"ok": True, "started": len(case_ids), "job": BATCH_CAD_JOB})
            elif path.startswith("/api/cases/") and path.endswith("/annotations"):
                case_id = path.split("/")[3]
                data = self.parse_json_body()
                case = self.load_case(case_id)
                case["annotations"] = data.get("annotations", case.get("annotations", {}))
                case["dxf"]["entities"] = data.get("entities", case.get("dxf", {}).get("entities", []))
                if "seams" in data:
                    case["dxf"]["seams"] = data.get("seams", [])
                case["status"] = data.get("status", case.get("status", "semantic_reviewed"))
                case["updated_at"] = now_iso()
                case["quality"] = quality_report(case)
                write_json(case_path(case_id) / "case.json", case)
                write_case_list_meta(case)
                if data.get("compact"):
                    self.send_json({
                        "ok": True,
                        "status": case.get("status"),
                        "updated_at": case.get("updated_at"),
                        "quality": case.get("quality", {}),
                    })
                else:
                    self.send_json({"ok": True, "case": case})
            elif path.startswith("/api/cases/") and path.endswith("/annotation-overlay"):
                case_id = path.split("/")[3]
                try:
                    self.save_annotation_overlay(case_id)
                except FileNotFoundError:
                    self.send_json({"ok": False, "error": "case_not_found", "case_id": case_id}, 404)
            elif path.startswith("/api/cases/") and path.endswith("/generated-artifacts"):
                case_id = path.split("/")[3]
                try:
                    result = persist_generated_artifacts(case_id, self.parse_json_body())
                except FileNotFoundError:
                    self.send_json({"ok": False, "error": "case_not_found", "case_id": case_id}, 404)
                    return
                except ValueError as exc:
                    self.send_json({"ok": False, "error": str(exc)}, 400)
                    return
                self.send_json(result, 200)
            elif path.startswith("/api/cases/") and path.endswith("/preannotate"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                self.run_preannotation(case)
                self.send_json({"ok": True, "case": case})
            elif path.startswith("/api/cases/") and path.endswith("/dxf-parse"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                dxf_path = first_dxf_path(case)
                if not dxf_path:
                    self.send_json({"ok": False, "error": "missing_dxf", "report": build_dxf_report(case)}, 400)
                    return
                case["dxf"] = parse_dxf(dxf_path)
                case["quality"] = quality_report(case)
                case["updated_at"] = now_iso()
                (case_path(case_id) / "dxf_preview.svg").write_text(
                    render_svg(case.get("dxf", {}).get("entities", [])),
                    encoding="utf-8"
                )
                write_json(case_path(case_id) / "case.json", case)
                self.send_json({"ok": True, "case": case, "report": build_dxf_report(case)})
            elif path.startswith("/api/cases/") and path.endswith("/cad-preannotate"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                parser_name = case.get("dxf", {}).get("stats", {}).get("parser", "")
                if parser_name != "ezdxf" or dxf_has_mojibake_text(case) or not any(e.get("review") == "approved" for e in case.get("dxf", {}).get("entities", [])):
                    dxf_path = first_dxf_path(case)
                    if dxf_path:
                        case["dxf"] = parse_dxf(dxf_path)
                result = auto_annotate_cad(case)
                write_json(case_path(case_id) / "case.json", case)
                (case_path(case_id) / "dxf_preview.svg").write_text(
                    render_svg(case.get("dxf", {}).get("entities", [])),
                    encoding="utf-8"
                )
                write_json(case_path(case_id) / "pattern_ir.json", build_ir(case))
                self.send_json({"ok": True, "result": result, "case": case})
            elif path.startswith("/api/cases/") and path.endswith("/cad-seam-candidates"):
                case_id = path.split("/")[3]
                case = self.load_case(case_id)
                if not case.get("dxf", {}).get("entities"):
                    dxf_path = first_dxf_path(case)
                    if dxf_path:
                        case["dxf"] = parse_dxf(dxf_path)
                if not any((e.get("semantic", {}) or {}).get("edge_semantic") not in {"", None, "unknown"} for e in case.get("dxf", {}).get("entities", [])):
                    auto_annotate_cad(case)
                result = auto_generate_seam_candidates(case)
                case["quality"] = quality_report(case)
                write_json(case_path(case_id) / "case.json", case)
                write_json(case_path(case_id) / "pattern_ir.json", build_ir(case))
                self.send_json({"ok": True, "result": result, "case": case})
            elif path.startswith("/api/cases/") and path.endswith("/replace-dxf"):
                case_id = path.split("/")[3]
                self.replace_case_dxf(case_id)
            else:
                self.send_error(404)
        except Exception:
            traceback.print_exc()
            self.send_json({"error": "server_error", "trace": traceback.format_exc()}, 500)

    def list_cases(self, status_filter: str = "") -> list[dict[str, Any]]:
        cases = []
        for case_dir in sorted((p for p in CASES_ROOT.iterdir() if p.is_dir()), reverse=True):
            meta_path = case_dir / "case_meta.json"
            row = read_json(meta_path, {}) if meta_path.exists() else {}
            if not row:
                c = read_json(case_dir / "case.json", {})
                if not c:
                    continue
                row = write_case_list_meta(c)
            if status_filter and row.get("status", "collected") != status_filter:
                continue
            cases.append(row)
        return cases

    def load_case(self, case_id: str) -> dict[str, Any]:
        path = case_path(case_id) / "case.json"
        data = read_json(path)
        if data is None:
            raise FileNotFoundError(case_id)
        dxf = data.get("dxf", {}) if isinstance(data.get("dxf"), dict) else {}
        if not dxf.get("entities"):
            external = dxf.get("entities_externalized")
            if external:
                external_path = case_path(case_id) / safe_name(str(external))
                entities = read_json(external_path, None)
                if isinstance(entities, list):
                    data.setdefault("dxf", {})["entities"] = entities
        return data

    def dxf_entity_summary(self, entity: dict[str, Any]) -> dict[str, Any]:
        semantic = entity.get("semantic") if isinstance(entity.get("semantic"), dict) else {}
        source_geometry = entity.get("geometry") if isinstance(entity.get("geometry"), dict) else {}
        geometry = dict(source_geometry)
        if isinstance(entity.get("points"), list) and entity.get("points"):
            geometry["points"] = entity["points"]
        elif not isinstance(geometry.get("points"), list):
            if isinstance(geometry.get("vertices"), list):
                geometry["points"] = geometry["vertices"]
            elif isinstance(geometry.get("control_points"), list):
                geometry["points"] = geometry["control_points"]
            elif isinstance(entity.get("start"), list) and isinstance(entity.get("end"), list):
                geometry["points"] = [entity["start"], entity["end"]]
        if isinstance(entity.get("center"), list):
            geometry["center"] = entity["center"]
        elif isinstance(entity.get("position"), list):
            geometry["center"] = entity["position"]
        elif isinstance(geometry.get("position"), list) and not isinstance(geometry.get("center"), list):
            geometry["center"] = geometry["position"]
        if entity.get("radius") is not None:
            geometry["radius"] = entity["radius"]
        if entity.get("closed") is not None:
            geometry["closed"] = entity["closed"]
        return {
            "id": entity.get("id") or entity.get("dxf_entity_id") or entity.get("handle") or "",
            "dxf_entity_id": entity.get("dxf_entity_id") or entity.get("id") or entity.get("handle") or "",
            "handle": entity.get("handle", ""),
            "parent_handle": entity.get("parent_handle", ""),
            "insert_parent": entity.get("insert_parent", ""),
            "source_entity_ids": entity.get("source_entity_ids", []),
            "layer": entity.get("layer") or entity.get("dxf_layer") or "",
            "dxf_layer": entity.get("dxf_layer") or entity.get("layer") or "",
            "entity_type": entity.get("entity_type") or entity.get("type") or "",
            "geometry": geometry,
            "semantic": semantic,
            "line_role": entity.get("line_role") or semantic.get("line_role") or semantic.get("role") or "unknown",
            "edge_semantic": entity.get("edge_semantic") or semantic.get("edge_semantic") or "unknown",
            "piece_role": entity.get("piece_role") or semantic.get("piece_role") or "unknown",
        }

    def save_annotation_overlay(self, case_id: str) -> None:
        case_id = safe_name(case_id).upper()
        data = self.parse_json_body()
        annotations = data.get("annotations")
        if not isinstance(annotations, dict):
            self.send_json({"ok": False, "error": "annotations_required"}, 400)
            return
        case = self.load_case(case_id)
        updated_at = data.get("updated_at") or now_iso()
        updated_by = safe_name(str(data.get("updated_by") or "unknown"))
        case["annotations"] = annotations
        case["status"] = data.get("status", case.get("status", "semantic_reviewed"))
        case["updated_at"] = updated_at
        # 已完成入库：清掉回炉标签，避免完成池与领口回炉同时挂着同一款。
        if case.get("status") in {"ir_generated", "approved"}:
            case.pop("issue_pool", None)
            case.pop("issue_reason", None)
            case.pop("rework_assignee_batch", None)
        case["annotation_mirror"] = {
            "mirrored_at": now_iso(),
            "updated_at": updated_at,
            "updated_by": data.get("updated_by"),
            "updated_by_name": data.get("updated_by_name"),
            "annotation_batch": data.get("annotation_batch"),
            "source": data.get("source", "vercel_blob_save"),
        }
        # Routine annotation mirrors must stay light: Vercel Blob is source of truth.
        # Rebuilding Pattern IR / rewriting pattern_ir.json on every autosave previously
        # piled up ThreadingHTTPServer workers and made saves feel stuck.
        cdir = case_path(case_id)
        records_dir = cdir / "semantic-records"
        records_dir.mkdir(parents=True, exist_ok=True)
        stamp = re.sub(r"[^0-9A-Za-z_-]+", "-", str(updated_at)).strip("-") or str(int(time.time()))
        label_count = len((annotations.get("manufacturing", {}) or {}).get("entity_labels", {}) or {})
        overlay = {
            "ok": True,
            "case_id": case_id,
            "status": case.get("status"),
            "updated_at": updated_at,
            "updated_by": data.get("updated_by"),
            "updated_by_name": data.get("updated_by_name"),
            "annotation_batch": data.get("annotation_batch"),
            "entity_label_count": label_count,
            "annotations": annotations,
        }
        latest_annotation = records_dir / "latest.annotation.json"
        snapshot_annotation = records_dir / f"{stamp}-{updated_by}.annotation.json"
        write_json(latest_annotation, overlay)
        write_json(snapshot_annotation, overlay)
        # Keep case.json annotations in sync, but skip quality_report/build_ir here.
        # Those run on writeback / completion when the result is actually needed.
        write_json(cdir / "case.json", case)
        # Task list (/api/cases) reads case_meta.json. Without this, completed cases
        # stay stuck outside the completion pool when BFF prefers live AutoDL status.
        write_case_list_meta(case)
        self.send_json({
            "ok": True,
            "stored": True,
            "storage": "gpu_server",
            "case_id": case_id,
            "updated_at": updated_at,
            "entity_label_count": label_count,
            "annotation_path": str(latest_annotation.relative_to(cdir)),
            "snapshot_path": str(snapshot_annotation.relative_to(cdir)),
            "pattern_ir_path": None,
            "ir_deferred": True,
        })

    def parse_multipart(self) -> dict[str, list[Any]]:
        content_type = self.headers.get("Content-Type", "")
        body = self.read_body()
        msg = BytesParser(policy=default).parsebytes(
            f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8") + body
        )
        fields: dict[str, list[Any]] = {}
        for part in msg.iter_parts():
            cd = part.get("Content-Disposition", "")
            name_match = re.search(r'name="([^"]+)"', cd)
            if not name_match:
                continue
            name = name_match.group(1)
            filename = part.get_filename()
            part_content_type = part.get_content_type() or ""
            payload = part.get_payload(decode=True) or b""
            if filename:
                fields.setdefault(name, []).append({
                    "filename": filename,
                    "content": payload,
                    "content_type": part_content_type
                })
            else:
                fields.setdefault(name, []).append(payload.decode("utf-8", errors="ignore"))
        return fields

    def replace_case_dxf(self, case_id: str) -> None:
        case_id = safe_name(case_id).upper()
        case_file = case_path(case_id) / "case.json"
        case = read_json(case_file)
        if not isinstance(case, dict):
            self.send_json({"ok": False, "error": "case_not_found", "case_id": case_id}, 404)
            return
        fields = self.parse_multipart()
        uploads = [item for item in fields.get("dxf", []) if isinstance(item, dict)]
        if len(uploads) != 1:
            self.send_json({"ok": False, "error": "exactly_one_dxf_required"}, 400)
            return
        upload = uploads[0]
        filename = Path(str(upload.get("filename") or "")).name
        content = upload.get("content") or b""
        if Path(filename).suffix.lower() != ".dxf":
            self.send_json({"ok": False, "error": "dxf_extension_required", "filename": filename}, 400)
            return
        style_matches = sorted(set(match.upper() for match in re.findall(r"(?i)(C\d{5,})", Path(filename).stem)))
        if len(style_matches) != 1:
            self.send_json({"ok": False, "error": "filename_must_contain_one_c_style_number", "filename": filename, "detected": style_matches}, 400)
            return
        detected_case_id = style_matches[0]
        if detected_case_id != case_id:
            self.send_json({"ok": False, "error": "style_number_mismatch", "expected": case_id, "detected": detected_case_id}, 409)
            return
        image_files = []
        for paths in case.get("files", {}).values():
            for rel in paths:
                path = case_path(case_id) / rel
                if path.exists() and is_probably_image(path.name, "", file_head(path)):
                    image_files.append(rel)
        if not image_files:
            self.send_json({"ok": False, "error": "matched_case_has_no_image", "case_id": case_id}, 409)
            return
        if len(content) < 32 or b"SECTION" not in content[:10000].upper() or b"ENTITIES" not in content.upper():
            self.send_json({"ok": False, "error": "invalid_dxf_content", "filename": filename}, 400)
            return

        cdir = case_path(case_id)
        incoming_dir = cdir / "incoming-dxf"
        incoming_dir.mkdir(parents=True, exist_ok=True)
        incoming = incoming_dir / f"{uuid.uuid4().hex}.dxf"
        incoming.write_bytes(content)
        parsed_dxf = parse_dxf(incoming)
        entity_count = int(parsed_dxf.get("stats", {}).get("entity_count", 0) or 0)
        if entity_count <= 0:
            incoming.unlink(missing_ok=True)
            self.send_json({"ok": False, "error": "dxf_contains_no_supported_entities", "filename": filename}, 422)
            return

        previous = first_dxf_path(case)
        revision = now_iso()
        revision_token = re.sub(r"\D", "", revision)[:14]
        if previous and previous.exists():
            history_dir = cdir / "dxf-history"
            history_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(previous, history_dir / f"{case_id}.{revision_token}.dxf")
        originals = cdir / "originals"
        originals.mkdir(parents=True, exist_ok=True)
        target = originals / f"{case_id}.dxf"
        shutil.move(str(incoming), str(target))

        cleaned_files: dict[str, list[str]] = {}
        for key, paths in case.get("files", {}).items():
            retained = [rel for rel in paths if Path(rel).suffix.lower() != ".dxf"]
            if retained:
                cleaned_files[key] = retained
        target_rel = target.relative_to(cdir).as_posix()
        cleaned_files["dxf"] = [target_rel]
        case["files"] = cleaned_files
        case["dxf"] = parsed_dxf
        case.setdefault("annotations", {})["manufacturing"] = default_annotations()["manufacturing"]
        case["status"] = "semantic_reviewed"
        case["updated_at"] = revision
        case["dxf_revision"] = {
            "revision": revision_token,
            "uploaded_at": revision,
            "uploaded_filename": filename,
            "matched_case_id": case_id,
            "matched_image_files": image_files,
            "byte_size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
            "entity_count": entity_count,
            "parser": parsed_dxf.get("stats", {}).get("parser", "unknown"),
            "storage": "autodl_server",
            "stored_relative_path": target_rel,
        }
        case["quality"] = quality_report(case)
        write_json(case_file, case)
        (cdir / "dxf_preview.svg").write_text(render_svg(case.get("dxf", {}).get("entities", [])), encoding="utf-8")
        write_json(cdir / "pattern_ir.json", build_ir(case))
        append_dxf_upload_log({
            "event_id": uuid.uuid4().hex,
            "status": "stored",
            "case_id": case_id,
            "uploaded_at": revision,
            "uploaded_filename": filename,
            "stored_relative_path": f"cases/{case_id}/{target_rel}",
            "matched_image_files": image_files,
            "replaced_existing_dxf": bool(previous),
            "byte_size": len(content),
            "sha256": case["dxf_revision"]["sha256"],
            "entity_count": entity_count,
            "parser": case["dxf_revision"]["parser"],
            "storage": "autodl_server",
        })
        self.send_json({
            "ok": True,
            "message": "dxf_replaced_and_reparsed",
            "replacement": case["dxf_revision"],
            "case": guided_case_view(case),
        })

    def create_case(self) -> None:
        fields = self.parse_multipart()
        legacy_title = (fields.get("title", [""])[0] or "").strip()
        legacy_description = (fields.get("description", [""])[0] or "").strip()
        style_no = (fields.get("style_no", [""])[0] or "").strip()
        customer = (fields.get("customer", [""])[0] or "").strip()
        style_name = (fields.get("style_name", [""])[0] or "").strip()
        fabric_text = (fields.get("fabric_text", [""])[0] or "").strip()
        craft_text = (fields.get("craft_text", [""])[0] or "").strip()
        title_parts = [part for part in [style_no, style_name] if part]
        title = " ".join(title_parts) or legacy_title
        description_lines = [
            f"款号：{style_no}" if style_no else "",
            f"客户：{customer}" if customer else "",
            f"款式：{style_name}" if style_name else "",
            f"面料：{fabric_text}" if fabric_text else "",
            f"工艺：{craft_text}" if craft_text else "",
            legacy_description
        ]
        description = "\n".join(line for line in description_lines if line)
        structured_raw = (fields.get("structured_metadata", ["{}"])[0] or "{}").strip()
        try:
            structured_metadata = json.loads(structured_raw)
        except Exception:
            structured_metadata = {}
        case_id = safe_name(fields.get("case_id", [""])[0] if fields.get("case_id") else "")
        if not case_id:
            case_id = time.strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:8]
        cdir = case_path(case_id)
        originals = cdir / "originals"
        originals.mkdir(parents=True, exist_ok=True)

        files: dict[str, Any] = {}
        image_path: Path | None = None
        dxf_path: Path | None = None
        for key, values in fields.items():
            for value in values:
                if not isinstance(value, dict):
                    continue
                fname = safe_name(value["filename"])
                target = originals / fname
                target.write_bytes(value["content"])
                rel = target.relative_to(cdir).as_posix()
                files.setdefault(key, []).append(rel)
                ext = target.suffix.lower()
                if is_probably_image(fname, value.get("content_type", ""), value["content"]) and image_path is None:
                    image_path = target
                if ext == ".dxf" and dxf_path is None:
                    dxf_path = target

        dxf = parse_dxf(dxf_path) if dxf_path else {"entities": [], "stats": {"entity_count": 0, "layers": []}}
        annotations = default_annotations()
        merge_annotations(annotations, structured_metadata)
        normalize_annotations(annotations, load_schema())
        case = {
            "case_id": case_id,
            "title": title or case_id,
            "description": description,
            "collection_fields": {
                "style_no": style_no,
                "customer": customer,
                "style_name": style_name,
                "fabric_text": fabric_text,
                "craft_text": craft_text
            },
            "status": "collected",
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "files": files,
            "annotations": annotations,
            "structured_metadata": structured_metadata,
            "dxf": dxf,
            "vlm": {"ok": False, "error": "not_run"},
            "quality": {}
        }
        self.run_preannotation(case, image_path=image_path)
        case["quality"] = quality_report(case)
        write_json(cdir / "case.json", case)
        svg = render_svg(case.get("dxf", {}).get("entities", []))
        (cdir / "dxf_preview.svg").write_text(svg, encoding="utf-8")
        write_json(cdir / "pattern_ir.json", build_ir(case))
        self.send_json({"ok": True, "case": case})

    def run_preannotation(self, case: dict[str, Any], image_path: Path | None = None) -> None:
        run_case_preannotation(case, image_path=image_path)


def main() -> None:
    ensure_dirs()
    for index in range(VLM_MAX_CONCURRENCY):
        threading.Thread(target=vlm_job_worker, name=f"vlm-worker-{index + 1}", daemon=True).start()
    print(f"AI4Manufacturing annotation platform: http://{HOST}:{PORT}")
    print(f"Data root: {DATA_ROOT}")
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
