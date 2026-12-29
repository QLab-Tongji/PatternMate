import csv
import secrets
import string
from pathlib import Path

from werkzeug.security import generate_password_hash


def random_password(length=12):
    alphabet = string.ascii_letters + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(length))


def seed_accounts(connection, participants=20, admin_password=None, participant_passwords=None):
    participant_passwords = participant_passwords or {}
    credentials = []
    admin_password = admin_password or random_password(16)
    connection.execute(
        "INSERT OR IGNORE INTO users(username, password_hash, role) VALUES (?, ?, 'admin')",
        ("admin", generate_password_hash(admin_password)),
    )
    credentials.append(("admin", admin_password, "admin"))
    for index in range(1, participants + 1):
        username = f"P{index:02d}"
        password = participant_passwords.get(username) or random_password()
        connection.execute(
            "INSERT OR IGNORE INTO users(username, password_hash, role) VALUES (?, ?, 'participant')",
            (username, generate_password_hash(password)),
        )
        credentials.append((username, password, "participant"))
    connection.commit()
    return credentials


def ensure_participant_accounts(connection, participants):
    existing = {
        row["username"]
        for row in connection.execute("SELECT username FROM users").fetchall()
    }
    created = []
    for index in range(1, participants + 1):
        username = f"P{index:02d}"
        if username in existing:
            continue
        password = random_password()
        connection.execute(
            "INSERT INTO users(username, password_hash, role) VALUES (?, ?, 'participant')",
            (username, generate_password_hash(password)),
        )
        created.append((username, password, "participant"))
    connection.commit()
    return created


def append_credentials(path, credentials):
    destination = Path(path)
    if not credentials:
        return destination
    text = destination.read_text(encoding="utf-8") if destination.exists() else ""
    with destination.open("a", newline="", encoding="utf-8") as handle:
        if text and not text.endswith("\n"):
            handle.write("\n")
        writer = csv.writer(handle)
        writer.writerows(credentials)
    destination.chmod(0o600)
    return destination


def write_credentials(path, credentials):
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["username", "password", "role"])
        writer.writerows(credentials)
    destination.chmod(0o600)

