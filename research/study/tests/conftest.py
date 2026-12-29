import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from app import create_app
from study.db import get_db, init_db
from study.seed import seed_accounts


@pytest.fixture()
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "SECRET_KEY": "test-secret",
            "DATABASE": str(tmp_path / "study.sqlite3"),
        }
    )
    with application.app_context():
        init_db(get_db())
        seed_accounts(get_db(), 2, admin_password="admin-pass", participant_passwords={"P01": "p01-pass", "P02": "p02-pass"})
    return application


@pytest.fixture()
def client(app):
    return app.test_client()


def login(client, username, password):
    page = client.get("/login")
    token = page.get_data(as_text=True).split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    return client.post("/login", data={"username": username, "password": password, "csrf_token": token})

