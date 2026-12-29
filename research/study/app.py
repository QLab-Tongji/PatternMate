import os

from flask import Flask, jsonify

from study import admin, auth, participant
from study.db import init_app, migrate_db


def create_app(config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("CHI27_SECRET_KEY", "development-only-change-me"),
        DATABASE=os.path.join(app.instance_path, "study.sqlite3"),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("CHI27_SECURE_COOKIE", "0") == "1",
        REVIEW_MODE=os.environ.get("CHI27_REVIEW_MODE", "0") == "1",
    )
    if config:
        app.config.update(config)
    os.makedirs(app.instance_path, exist_ok=True)
    init_app(app)
    with app.app_context():
        migrate_db()
    app.register_blueprint(auth.bp)
    app.register_blueprint(participant.bp)
    app.register_blueprint(admin.bp)
    app.jinja_env.globals["csrf_token"] = auth.csrf_token

    @app.get("/health")
    def health():
        return jsonify(status="ok")

    @app.get("/")
    def index():
        from flask import g, redirect, url_for
        if app.config["REVIEW_MODE"] and g.user is None:
            return redirect(url_for("review"))
        if g.user is None:
            return redirect(url_for("auth.login"))
        return redirect(url_for("admin.dashboard" if g.user["role"] == "admin" else "participant.dashboard"))

    @app.get("/review")
    def review():
        from flask import render_template
        from study.admin import EXPERIENCE_INTERVIEW_QUESTIONS, WEAR_INTERVIEW_QUESTIONS
        from study.schema import STAGES
        return render_template(
            "review.html",
            stages=STAGES,
            experience_interview_questions=EXPERIENCE_INTERVIEW_QUESTIONS,
            wear_interview_questions=WEAR_INTERVIEW_QUESTIONS,
        )

    return app


app = create_app()
