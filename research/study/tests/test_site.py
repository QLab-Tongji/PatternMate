import csv
import io
import json
import os

from study.db import get_db
from study.seed import ensure_participant_accounts, seed_accounts, write_credentials

from conftest import login
from app import create_app
from study.metrics import calculate_sus


def test_health_and_authentication_are_available(client):
    assert client.get("/health").json == {"status": "ok"}
    assert login(client, "P01", "wrong").status_code == 401
    response = login(client, "P01", "p01-pass")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/study")


def test_participant_can_save_resume_and_submit_own_stage(client):
    login(client, "P01", "p01-pass")
    page = client.get("/study/pre")
    assert page.status_code == 200
    token = page.get_data(as_text=True).split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    draft = {"age_group": "25-34", "garment_type": "shirt", "design_intent": "通勤时穿的宽松白衬衫"}
    saved = client.post("/api/stage/pre/draft", json={"csrf_token": token, "answers": draft})
    assert saved.json["saved"] is True
    assert "宽松白衬衫" in client.get("/study/pre").get_data(as_text=True)

    submitted = client.post("/study/pre/submit", data={"csrf_token": token, **draft})
    assert submitted.status_code == 302
    locked = client.post("/api/stage/pre/draft", json={"csrf_token": token, "answers": {"age_group": "18-24"}})
    assert locked.status_code == 409


def test_participants_cannot_access_admin_or_other_records(client):
    login(client, "P01", "p01-pass")
    assert client.get("/admin").status_code == 403
    assert client.get("/admin/participant/2").status_code == 403


def test_contact_details_are_excluded_from_research_export(client):
    login(client, "P01", "p01-pass")
    page = client.get("/study/contact")
    token = page.get_data(as_text=True).split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    assert client.post(
        "/study/contact",
        data={"csrf_token": token, "recipient": "测试用户", "phone": "13800000000", "address": "上海市测试路1号"},
    ).status_code == 302
    client.get("/logout")
    login(client, "admin", "admin-pass")

    research = client.get("/admin/export/responses.csv").get_data(as_text=True)
    contacts = client.get("/admin/export/contacts.csv").get_data(as_text=True)
    assert "13800000000" not in research
    assert "13800000000" in contacts


def test_admin_can_record_two_interview_phases_without_overwriting(client):
    login(client, "P01", "p01-pass")
    page = client.get("/study/pre")
    token = page.get_data(as_text=True).split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    draft = {"age_group": "25-34", "garment_type": "tshirt", "design_intent": "日常穿着"}
    client.post("/study/pre/submit", data={"csrf_token": token, **draft})
    client.get("/logout")
    login(client, "admin", "admin-pass")
    experience = client.get("/admin/interview/2/experience")
    assert experience.status_code == 200
    experience_html = experience.get_data(as_text=True)
    assert "第一阶段：设计体验访谈" in experience_html
    assert "请讲一次你最近买衣服的经历" in experience_html
    token = experience_html.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    saved = client.post(
        "/admin/interview/2/experience",
        data={"csrf_token": token, "e1": "期待舒适和好搭配", "summary": "系统表达顺利"},
    )
    assert saved.status_code == 302

    wear = client.get("/admin/interview/2/wear")
    wear_html = wear.get_data(as_text=True)
    assert "第二阶段：成衣穿着访谈" in wear_html
    assert "第一次拿到成衣时" in wear_html
    token = wear_html.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    assert client.post(
        "/admin/interview/2/wear",
        data={"csrf_token": token, "w1": "比数字方案更有质感", "summary": "成衣可穿"},
    ).status_code == 302

    assert "期待舒适和好搭配" in client.get("/admin/interview/2/experience").get_data(as_text=True)
    assert "比数字方案更有质感" in client.get("/admin/interview/2/wear").get_data(as_text=True)
    assert client.get("/admin/interview/2/not-a-phase").status_code == 404

    reopened = client.post("/admin/reopen/2/pre", data={"csrf_token": token})
    assert reopened.status_code == 302


def test_participant_progress_uses_the_seven_approved_nodes(client):
    login(client, "P01", "p01-pass")
    html = client.get("/study").get_data(as_text=True)
    labels = ["知情同意", "设计前", "系统体验", "设计访谈", "寄送信息", "穿着反馈", "穿着访谈"]
    positions = [html.index(f">{label}</a>") for label in labels]
    assert positions == sorted(positions)
    assert 'data-study-portal' in html
    assert html.count('data-progress-target=') == 7
    assert 'action="/study/consent/submit"' in html
    assert 'action="/study/pre/submit"' in html
    assert 'action="/study/post_system/submit"' in html
    assert 'action="/study/contact"' in html
    assert 'action="/study/wear/submit"' in html
    assert "先完成服装设计任务" in html
    assert "我已阅读研究说明，并自愿参加本研究" in html
    assert "用于学术用途（Academic Use）" in html
    assert "请在此签署姓名" in html
    assert "本次希望设计的服装" not in html
    assert "请讲一次你最近买衣服的经历" in html
    assert "第一次拿到成衣时" in html
    assert "第一轮成衣（上一件）" in html
    assert "第二轮成衣" in html
    assert "请标出这件衣服不合适的位置" in html
    assert html.count('name="r1_unfit_parts"') >= 1
    assert html.count('name="r2_unfit_parts"') >= 1
    assert 'name="r1_heading"' not in html
    assert 'name="preferred_round"' in html
    assert "访谈由研究人员记录" in html
    assert "data-autosave-url" not in html
    assert "自动保存草稿" not in html
    assert "local_draft.js" in html
    assert "data-local-draft" in html
    assert 'data-participant="P01"' in html
    assert html.count("提交本板块") == 4
    assert "提交寄送信息" in html


def test_stage_page_only_writes_after_explicit_submit(client):
    login(client, "P01", "p01-pass")
    html = client.get("/study/pre").get_data(as_text=True)
    assert "data-autosave-url" not in html
    assert "study.js" not in html
    assert "提交本板块" in html


def test_normal_mode_requires_login_and_allows_question_preview(client):
    landing = client.get("/")
    assert landing.status_code == 302
    assert landing.headers["Location"].endswith("/login")
    login_html = client.get("/login").get_data(as_text=True)
    assert 'href="/review"' in login_html
    assert ">Review<" in login_html
    review = client.get("/review")
    html = review.get_data(as_text=True)
    assert review.status_code == 200
    assert "设计前问卷" in html
    assert "先完成服装设计任务" in html
    assert "输入身体尺寸与穿着需求" in html
    assert "填写不会写入研究数据" in html
    assert "提交本板块" not in html


def test_sus_uses_standard_zero_to_one_hundred_scoring():
    neutral = {f"sus_{index}": 3 for index in range(1, 11)}
    assert calculate_sus(neutral) == 50.0


def test_login_and_forms_have_accessibility_landmarks(client):
    html = client.get("/login").get_data(as_text=True)
    assert '<html lang="zh-CN">' in html
    assert 'name="viewport"' in html
    assert 'class="skip-link"' in html
    assert "<main" in html
    assert '<label for="username">' in html


def test_design_timer_does_not_duplicate_start_or_finish_events(app, client):
    login(client, "P01", "p01-pass")
    page = client.get("/study/design").get_data(as_text=True)
    token = page.split("window.CSRF_TOKEN=", 1)[1].split(";", 1)[0].strip('"')
    for action in ("start", "start", "finish", "finish"):
        assert client.post(f"/api/design-task/{action}", json={"csrf_token": token}).status_code == 200
    with app.app_context():
        events = get_db().execute("SELECT event_type FROM events WHERE user_id=2 AND event_type LIKE 'design_%'").fetchall()
    assert [row["event_type"] for row in events] == ["design_start", "design_finish"]


def test_seed_produces_twenty_unique_participants_and_private_credentials(app, tmp_path):
    with app.app_context():
        database = get_db()
        database.execute("DELETE FROM users")
        database.commit()
        credentials = seed_accounts(database, 20, admin_password="known-admin")
        users = database.execute("SELECT username, role FROM users ORDER BY username").fetchall()
    assert len(users) == 21
    assert {row["username"] for row in users if row["role"] == "participant"} == {f"P{i:02d}" for i in range(1, 21)}
    assert len({password for _username, password, _role in credentials}) == 21
    destination = tmp_path / "credentials.csv"
    write_credentials(destination, credentials)
    assert os.stat(destination).st_mode & 0o777 == 0o600


def test_ensure_accounts_adds_missing_participants_without_changing_existing(app):
    with app.app_context():
        database = get_db()
        before = {
            row["username"]: row["password_hash"]
            for row in database.execute("SELECT username, password_hash FROM users")
        }
        created = ensure_participant_accounts(database, 24)
        after = {
            row["username"]: row["password_hash"]
            for row in database.execute("SELECT username, password_hash FROM users")
        }
        participants = {
            row["username"]
            for row in database.execute("SELECT username FROM users WHERE role='participant'")
        }
    assert [username for username, _password, _role in created] == [f"P{i:02d}" for i in range(3, 25)]
    assert participants == {f"P{i:02d}" for i in range(1, 25)}
    for username, password_hash in before.items():
        assert after[username] == password_hash


def test_required_consent_cannot_be_submitted_unchecked(client):
    login(client, "P01", "p01-pass")
    page = client.get("/study/consent").get_data(as_text=True)
    token = page.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    response = client.post("/study/consent/submit", data={"csrf_token": token})
    assert response.status_code == 422
    assert "此题为必填项" in response.get_data(as_text=True)


def test_invalid_portal_submit_stays_on_portal_and_does_not_write(app, client):
    login(client, "P01", "p01-pass")
    token = client.get("/study").get_data(as_text=True).split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    response = client.post("/study/consent/submit", data={"csrf_token": token, "from_portal": "1"})
    html = response.get_data(as_text=True)
    assert response.status_code == 422
    assert 'data-study-portal' in html
    assert "此题为必填项" in html
    with app.app_context():
        assert get_db().execute("SELECT COUNT(*) AS n FROM responses").fetchone()["n"] == 0


def test_submitted_stage_is_kept_when_another_stage_fails(app, client):
    login(client, "P01", "p01-pass")
    token = client.get("/study").get_data(as_text=True).split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    saved = client.post("/study/consent/submit", data={"csrf_token": token, "from_portal": "1", "participate": "yes"})
    assert saved.status_code == 302
    failed = client.post("/study/pre/submit", data={"csrf_token": token, "from_portal": "1"})
    assert failed.status_code == 422
    assert "我已阅读研究说明" in failed.get_data(as_text=True)
    with app.app_context():
        rows = get_db().execute("SELECT stage, status FROM responses ORDER BY stage").fetchall()
    assert [(row["stage"], row["status"]) for row in rows] == [("consent", "submitted")]


def test_secure_cookie_can_be_required_by_deployment_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("CHI27_SECURE_COOKIE", "1")
    application = create_app({"TESTING": True, "DATABASE": str(tmp_path / "secure.sqlite3")})
    assert application.config["SESSION_COOKIE_SECURE"] is True


def test_review_mode_is_public_read_only_and_does_not_expose_admin(monkeypatch, tmp_path):
    monkeypatch.setenv("CHI27_REVIEW_MODE", "1")
    application = create_app({"TESTING": True, "DATABASE": str(tmp_path / "review.sqlite3")})
    client = application.test_client()
    landing = client.get("/")
    assert landing.status_code == 302
    assert landing.headers["Location"].endswith("/review")
    review = client.get("/review")
    html = review.get_data(as_text=True)
    assert review.status_code == 200
    assert "设计前问卷" in html
    assert "系统使用体验问卷" in html
    assert "先完成服装设计任务" in html
    assert "输入身体尺寸与穿着需求" in html
    assert "成衣穿着后问卷" in html
    assert "用于学术用途（Academic Use）" in html
    assert "请在此签署姓名" in html
    assert "第一轮成衣（上一件）" in html
    assert "第二轮成衣" in html
    assert "请标出这件衣服不合适的位置" in html
    assert "两轮相比，你更愿意日常穿着哪一件" in html
    assert "半结构化访谈" in html
    assert "本页面用于研究团队和老师审核题目" not in html
    assert "只读审核" not in html
    assert "READ-ONLY REVIEW" not in html
    assert 'type="radio"' in html
    assert 'type="checkbox"' in html
    assert "<textarea" in html
    assert "回答形式：" not in html
    assert "选项：" not in html
    assert "提交" not in html
    assert 'aria-label="问卷进度"' in html
    assert 'id="review-progress-fill"' in html
    assert 'data-progress-target="consent"' in html
    assert 'data-progress-target="experience_interview"' in html
    assert 'data-progress-target="wear_interview"' in html
    assert 'review.js' in html
    ordered_headings = [
        "知情同意",
        "设计前问卷",
        "系统使用体验问卷",
        "第一阶段：设计体验访谈",
        "制作与寄送信息",
        "成衣穿着后问卷",
        "第二阶段：成衣穿着访谈",
    ]
    positions = [html.index(heading) for heading in ordered_headings]
    assert positions == sorted(positions)
    assert "请讲一次你最近买衣服的经历" in html
    assert "第一次拿到成衣时，和你记忆里屏幕上的方案差在哪里" in html
    assert client.get("/admin").status_code == 302
