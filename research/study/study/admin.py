import csv
import io
import json

from flask import Blueprint, Response, abort, flash, redirect, render_template, request, url_for

from .auth import admin_required, valid_csrf
from .db import get_db
from .metrics import calculate_sus
from .schema import STAGE_ORDER

bp = Blueprint("admin", __name__, url_prefix="/admin")

EXPERIENCE_INTERVIEW_QUESTIONS = [
    ("e1", "请讲一次你最近买衣服的经历：你怎么决定买或不买？"),
    ("e2", "店里没有合适的时候，你通常怎么办？有没有试过改衣服或找人做？"),
    ("e3", "进系统之前，有没有哪个想法你觉得可能说不清楚，或系统大概做不到？"),
    ("e4", "使用过程中，有没有一个瞬间你改变了原来的想法？当时发生了什么？"),
    ("e5", "你是怎么跟系统「说话」的？和跟店员或裁缝沟通有什么不一样？"),
    ("e6", "哪个决定你坚持自己说了算？哪个其实是跟着系统给的结果走的？"),
    ("e7", "研究人员在场时，你有没有问他们而不是问系统？为什么？"),
    ("e8", "第一次看到生成结果时，你先注意到什么？接下来做了什么？"),
    ("e9", "请举一个你改过的地方，以及一个你没改、但后来有点后悔的地方。"),
    ("e10", "如果当时没有研究人员在旁边，你觉得自己能不能独立做完？会卡在哪？"),
    ("e11", "设计的时候，你有没有想过这件衣服之后怎么被裁、被缝、寄到你手上？"),
    ("e12", "如果下一位参与者来用，你会提醒他注意什么？"),
]

WEAR_INTERVIEW_QUESTIONS = [
    ("w1", "第一次拿到成衣时，和你记忆里屏幕上的方案差在哪里？面料、重量、垂感都可以谈。"),
    ("w2", "刚穿上和穿了一段时间之后，感觉有没有变化？"),
    ("w3", "两轮之间你最希望改的是什么？第二轮改到点子上了吗？有没有改丢的东西？"),
    ("w4", "请讲一次具体动作或场景（坐下、举手、通勤、吃饭等），衣服当时怎么样？"),
    ("w5", "如果穿着出门见人，你觉得别人会注意到什么？你自己在意什么？"),
    ("w6", "做成真衣之后，你对「自己参与设计、再交给制作」这件事的看法有没有变化？"),
    ("w7", "如果还要做第三轮，你现在会怎么跟制作的人把要求说清楚？"),
    ("w8", "从设计到穿上，有没有哪个环节特别不确定，或特别有成就感？"),
    ("w9", "问卷里没写到、但穿着时你很在意的事还有哪些？"),
]

INTERVIEW_PHASES = {
    "experience": {
        "title": "第一阶段：设计体验访谈",
        "intro": "问卷已问过期待、满意度和功能建议。访谈请谈具体经历：怎么买衣、怎么跟系统说话、哪个决定自己做主。",
        "questions": EXPERIENCE_INTERVIEW_QUESTIONS,
    },
    "wear": {
        "title": "第二阶段：成衣穿着访谈",
        "intro": "穿着问卷已分别打过分。访谈请谈问卷不好勾选的事：拿到真衣、具体场景、两轮怎么改、做成之后的想法。",
        "questions": WEAR_INTERVIEW_QUESTIONS,
    },
}


@bp.get("")
@admin_required
def dashboard():
    participants = get_db().execute(
        """SELECT u.id, u.username,
        SUM(CASE WHEN r.status='submitted' THEN 1 ELSE 0 END)
        + (SELECT COUNT(*) FROM interview_records i WHERE i.user_id=u.id) submitted_count,
        MAX(r.updated_at) last_update
        FROM users u LEFT JOIN responses r ON r.user_id=u.id
        WHERE u.role='participant' GROUP BY u.id ORDER BY u.username"""
    ).fetchall()
    return render_template("admin/dashboard.html", participants=participants, stage_count=len(STAGE_ORDER))


@bp.get("/participant/<int:user_id>")
@admin_required
def participant_detail(user_id):
    user = get_db().execute("SELECT id, username FROM users WHERE id=? AND role='participant'", (user_id,)).fetchone()
    if not user:
        abort(404)
    rows = get_db().execute("SELECT stage, answers_json, status, updated_at FROM responses WHERE user_id=? ORDER BY id", (user_id,)).fetchall()
    responses = []
    for row in rows:
        item = dict(row)
        item["answers"] = json.loads(item.pop("answers_json"))
        if item["stage"] == "post_system":
            item["sus_score"] = calculate_sus(item["answers"])
        responses.append(item)
    return render_template("admin/participant.html", participant=user, responses=responses)


@bp.get("/interview/<int:user_id>")
@admin_required
def interview_legacy(user_id):
    return redirect(url_for("admin.interview", user_id=user_id, phase="experience"))


@bp.route("/interview/<int:user_id>/<phase>", methods=("GET", "POST"))
@admin_required
def interview(user_id, phase):
    interview_schema = INTERVIEW_PHASES.get(phase)
    if not interview_schema:
        abort(404)
    user = get_db().execute("SELECT id, username FROM users WHERE id=? AND role='participant'", (user_id,)).fetchone()
    if not user:
        abort(404)
    if request.method == "POST":
        if not valid_csrf(request.form.get("csrf_token")):
            abort(400)
        answers = {key: request.form.get(key, "").strip() for key, _label in interview_schema["questions"]}
        answers["summary"] = request.form.get("summary", "").strip()
        get_db().execute(
            """INSERT INTO interview_records(user_id, phase, answers_json) VALUES (?, ?, ?)
            ON CONFLICT(user_id, phase) DO UPDATE SET
            answers_json=excluded.answers_json, updated_at=CURRENT_TIMESTAMP""",
            (user_id, phase, json.dumps(answers, ensure_ascii=False)),
        )
        get_db().commit()
        flash("访谈记录已保存。", "success")
        return redirect(url_for("admin.interview", user_id=user_id, phase=phase))
    row = get_db().execute(
        "SELECT answers_json FROM interview_records WHERE user_id=? AND phase=?",
        (user_id, phase),
    ).fetchone()
    answers = json.loads(row["answers_json"]) if row else {}
    return render_template(
        "admin/interview.html",
        participant=user,
        phase=phase,
        interview_schema=interview_schema,
        questions=interview_schema["questions"],
        answers=answers,
    )


@bp.post("/reopen/<int:user_id>/<stage>")
@admin_required
def reopen(user_id, stage):
    if not valid_csrf(request.form.get("csrf_token")):
        abort(400)
    if stage not in STAGE_ORDER or stage.endswith("_interview"):
        abort(404)
    get_db().execute("UPDATE responses SET status='draft', submitted_at=NULL, updated_at=CURRENT_TIMESTAMP WHERE user_id=? AND stage=?", (user_id, stage))
    get_db().execute("INSERT INTO events(user_id, event_type, payload_json) VALUES (?, 'stage_reopened', ?)", (user_id, json.dumps({"stage": stage})))
    get_db().commit()
    flash("阶段已重新开放。", "success")
    return redirect(request.referrer or url_for("admin.dashboard"))


def csv_response(filename, headers, rows):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(headers)
    writer.writerows(rows)
    return Response("\ufeff" + stream.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={filename}"})


@bp.get("/export/responses.csv")
@admin_required
def export_responses():
    rows = get_db().execute("SELECT u.username, r.stage, r.status, r.updated_at, r.answers_json FROM responses r JOIN users u ON u.id=r.user_id ORDER BY u.username, r.stage").fetchall()
    keys = sorted({key for row in rows for key in json.loads(row["answers_json"]).keys()})
    output = []
    for row in rows:
        answers = json.loads(row["answers_json"])
        output.append([row["username"], row["stage"], row["status"], row["updated_at"], *[json.dumps(answers.get(key, ""), ensure_ascii=False) if isinstance(answers.get(key), list) else answers.get(key, "") for key in keys]])
    return csv_response("chi27_responses.csv", ["participant", "stage", "status", "updated_at", *keys], output)


@bp.get("/export/contacts.csv")
@admin_required
def export_contacts():
    rows = get_db().execute("SELECT u.username, c.recipient, c.phone, c.address, c.updated_at FROM contacts c JOIN users u ON u.id=c.user_id ORDER BY u.username").fetchall()
    return csv_response("chi27_contacts.csv", ["participant", "recipient", "phone", "address", "updated_at"], [list(row) for row in rows])


@bp.get("/export/events.csv")
@admin_required
def export_events():
    rows = get_db().execute("SELECT u.username, e.event_type, e.payload_json, e.created_at FROM events e LEFT JOIN users u ON u.id=e.user_id ORDER BY e.id").fetchall()
    return csv_response("chi27_events.csv", ["participant", "event_type", "payload", "created_at"], [list(row) for row in rows])


@bp.get("/export/backup.json")
@admin_required
def export_backup():
    database = get_db()
    data = {}
    for table in ("users", "responses", "events", "interviews", "interview_records"):
        rows = database.execute(f"SELECT * FROM {table}").fetchall()
        data[table] = [dict(row) for row in rows]
    for user in data["users"]:
        user.pop("password_hash", None)
    return Response(json.dumps(data, ensure_ascii=False, indent=2), mimetype="application/json", headers={"Content-Disposition": "attachment; filename=chi27_backup.json"})
