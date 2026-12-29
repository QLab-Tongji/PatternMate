import json

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .auth import login_required, valid_csrf
from .db import get_db
from .metrics import calculate_sus
from .schema import STAGES, STAGE_ORDER, get_stage_schema, validate_answers

bp = Blueprint("participant", __name__)


def read_answers(user_id, stage):
    row = get_db().execute(
        "SELECT answers_json, status, updated_at FROM responses WHERE user_id = ? AND stage = ?",
        (user_id, stage),
    ).fetchone()
    if not row:
        return {}, "not_started", None
    return json.loads(row["answers_json"]), row["status"], row["updated_at"]


def normalize_form(schema, form):
    answers = {}
    for item in schema["fields"]:
        if item["kind"] == "heading":
            continue
        if item["kind"] == "checkboxes":
            answers[item["name"]] = form.getlist(item["name"])
        elif item["kind"] == "checkbox":
            answers[item["name"]] = form.get(item["name"]) == "yes"
        else:
            answers[item["name"]] = form.get(item["name"], "").strip()
    return answers


def save_response(user_id, stage, answers, status="draft"):
    database = get_db()
    submitted_sql = "CURRENT_TIMESTAMP" if status == "submitted" else "NULL"
    database.execute(
        f"""
        INSERT INTO responses(user_id, stage, answers_json, status, updated_at, submitted_at)
        VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP, {submitted_sql})
        ON CONFLICT(user_id, stage) DO UPDATE SET
            answers_json=excluded.answers_json,
            status=excluded.status,
            updated_at=CURRENT_TIMESTAMP,
            submitted_at={submitted_sql}
        """,
        (user_id, stage, json.dumps(answers, ensure_ascii=False), status),
    )
    database.commit()


def render_study_portal(answers_override=None, contact_override=None, error_stage=None, errors=None):
    rows = get_db().execute(
        "SELECT stage, answers_json, status, updated_at FROM responses WHERE user_id = ?",
        (g.user["id"],),
    ).fetchall()
    statuses = {row["stage"]: dict(row) for row in rows}
    answers_by_stage = {row["stage"]: json.loads(row["answers_json"]) for row in rows}
    if answers_override:
        answers_by_stage.update(answers_override)
    events = get_db().execute("SELECT event_type, created_at FROM events WHERE user_id = ? ORDER BY id", (g.user["id"],)).fetchall()
    interview_phases = {
        row["phase"]
        for row in get_db().execute("SELECT phase FROM interview_records WHERE user_id = ?", (g.user["id"],)).fetchall()
    }
    contact_row = get_db().execute(
        "SELECT recipient, phone, address FROM contacts WHERE user_id = ?",
        (g.user["id"],),
    ).fetchone()
    from .admin import EXPERIENCE_INTERVIEW_QUESTIONS, WEAR_INTERVIEW_QUESTIONS
    return render_template(
        "study_portal.html",
        stages=STAGES,
        statuses=statuses,
        answers_by_stage=answers_by_stage,
        event_types={row["event_type"] for row in events},
        interview_phases=interview_phases,
        experience_interview_questions=EXPERIENCE_INTERVIEW_QUESTIONS,
        wear_interview_questions=WEAR_INTERVIEW_QUESTIONS,
        contact=contact_override if contact_override is not None else (dict(contact_row) if contact_row else {}),
        stage_order=STAGE_ORDER,
        error_stage=error_stage,
        errors=errors or {},
    )


@bp.get("/study")
@login_required
def dashboard():
    if g.user["role"] == "admin":
        return redirect(url_for("admin.dashboard"))
    return render_study_portal()


@bp.route("/study/<stage>", methods=("GET",))
@login_required
def stage_form(stage):
    if g.user["role"] != "participant":
        abort(403)
    if stage == "design":
        return render_template("design_task.html")
    if stage == "contact":
        return contact()
    schema = get_stage_schema(stage)
    if not schema:
        abort(404)
    answers, status, updated_at = read_answers(g.user["id"], stage)
    return render_template("stage_form.html", stage=stage, schema=schema, answers=answers, status=status, updated_at=updated_at, errors={})


@bp.post("/api/stage/<stage>/draft")
@login_required
def save_draft(stage):
    if g.user["role"] != "participant":
        abort(403)
    schema = get_stage_schema(stage)
    if not schema:
        abort(404)
    payload = request.get_json(silent=True) or {}
    if not valid_csrf(payload.get("csrf_token")):
        abort(400)
    _answers, status, _updated = read_answers(g.user["id"], stage)
    if status == "submitted":
        return jsonify(error="submitted stages are locked"), 409
    answers = payload.get("answers")
    if not isinstance(answers, dict):
        return jsonify(error="answers must be an object"), 400
    save_response(g.user["id"], stage, answers)
    return jsonify(saved=True)


@bp.post("/study/<stage>/submit")
@login_required
def submit_stage(stage):
    if g.user["role"] != "participant":
        abort(403)
    schema = get_stage_schema(stage)
    if not schema:
        abort(404)
    if not valid_csrf(request.form.get("csrf_token")):
        abort(400)
    _old_answers, status, _updated = read_answers(g.user["id"], stage)
    if status == "submitted":
        return redirect(url_for("participant.dashboard"))
    answers = normalize_form(schema, request.form)
    errors = validate_answers(stage, answers)
    if errors:
        if request.form.get("from_portal"):
            return render_study_portal(answers_override={stage: answers}, error_stage=stage, errors=errors), 422
        return render_template("stage_form.html", stage=stage, schema=schema, answers=answers, status="draft", updated_at=None, errors=errors), 422
    save_response(g.user["id"], stage, answers, "submitted")
    if stage == "post_system":
        score = calculate_sus(answers)
        get_db().execute("INSERT INTO events(user_id, event_type, payload_json) VALUES (?, 'sus_scored', ?)", (g.user["id"], json.dumps({"score": score})))
        get_db().commit()
    flash("本阶段已提交。", "success")
    return redirect(url_for("participant.dashboard") + "#" + stage)


@bp.post("/api/design-task/<action>")
@login_required
def design_task_event(action):
    if g.user["role"] != "participant" or action not in {"start", "finish"}:
        abort(404)
    payload = request.get_json(silent=True) or {}
    if not valid_csrf(payload.get("csrf_token")):
        abort(400)
    event_type = f"design_{action}"
    exists = get_db().execute("SELECT 1 FROM events WHERE user_id = ? AND event_type = ?", (g.user["id"], event_type)).fetchone()
    if not exists:
        get_db().execute("INSERT INTO events(user_id, event_type) VALUES (?, ?)", (g.user["id"], event_type))
        get_db().commit()
    return jsonify(saved=True)


@bp.route("/study/contact", methods=("GET", "POST"))
@login_required
def contact():
    if g.user["role"] != "participant":
        abort(403)
    if request.method == "POST":
        if not valid_csrf(request.form.get("csrf_token")):
            abort(400)
        values = {key: request.form.get(key, "").strip() for key in ("recipient", "phone", "address")}
        errors = {key: "此项为必填" for key, value in values.items() if not value}
        if errors:
            if request.form.get("from_portal"):
                return render_study_portal(contact_override=values, error_stage="contact", errors=errors), 422
            return render_template("contact.html", contact=values, errors=errors), 422
        get_db().execute(
            """INSERT INTO contacts(user_id, recipient, phone, address) VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET recipient=excluded.recipient, phone=excluded.phone,
            address=excluded.address, updated_at=CURRENT_TIMESTAMP""",
            (g.user["id"], values["recipient"], values["phone"], values["address"]),
        )
        get_db().execute("INSERT OR IGNORE INTO responses(user_id, stage, answers_json, status, submitted_at) VALUES (?, 'contact', '{}', 'submitted', CURRENT_TIMESTAMP)", (g.user["id"],))
        get_db().commit()
        flash("制作与寄送信息已单独保存。", "success")
        return redirect(url_for("participant.dashboard") + "#contact")
    row = get_db().execute("SELECT recipient, phone, address FROM contacts WHERE user_id = ?", (g.user["id"],)).fetchone()
    return render_template("contact.html", contact=dict(row) if row else {}, errors={})
