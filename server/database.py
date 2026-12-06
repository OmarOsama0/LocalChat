import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "localchat.db"
SCHEMA_PATH = BASE_DIR / "schema.sql"

def get_connection():
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_connection()

    try:
        conn.execute("PRAGMA journal_mode = WAL")

        with open(SCHEMA_PATH, "r", encoding="utf-8") as file:
            conn.executescript(file.read())

        conn.commit()
        print("Database initialized successfully.")

    finally:
        conn.close()


def get_users():

    conn = get_connection()

    try:
        users = conn.execute(
            "SELECT user_id, username FROM users ORDER BY username"
        ).fetchall()

        return [dict(user) for user in users]

    finally:
        conn.close()



def save_message(message_id, sender_id, receiver_id, group_id, content):

    conn = get_connection()

    try:
        if group_id is not None:
            member = conn.execute(
                """
                SELECT 1 FROM group_members
                WHERE group_id = ? AND user_id = ?
                """,
                (group_id, sender_id)
            ).fetchone()

            if member is None:
                return None

        conn.execute(
            """
            INSERT INTO messages
            (message_id, sender_id, receiver_id, group_id, content)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(message_id) DO NOTHING
            """,
            (message_id, sender_id, receiver_id, group_id, content)
        )

        message = conn.execute(
            "SELECT rowid AS sync_id, messages.* FROM messages WHERE message_id = ?",
            (message_id,)
        ).fetchone()

        if (
            message["sender_id"] != sender_id
            or message["receiver_id"] != receiver_id
            or message["group_id"] != group_id
            or message["content"] != content
        ):
            conn.rollback()
            return None

        conn.commit()
        return dict(message)

    except sqlite3.IntegrityError:
        conn.rollback()
        return None

    finally:
        conn.close()

def get_chat_history(user_id, other_user_id):

    conn = get_connection()

    try:
        messages = conn.execute(
            """
            SELECT rowid AS sync_id, messages.* FROM messages
            WHERE group_id IS NULL
            AND (
                (sender_id = ? AND receiver_id = ?)
                OR
                (sender_id = ? AND receiver_id = ?)
            )
            ORDER BY timestamp ASC, rowid ASC
            """,
            (user_id, other_user_id, other_user_id, user_id)
        ).fetchall()

        return [dict(message) for message in messages]

    finally:
        conn.close()

def get_missed_messages(user_id, last_message_rowid=0):

    conn = get_connection()

    try:
        messages = conn.execute(
            """
            SELECT messages.rowid AS sync_id, messages.*
            FROM messages
            WHERE messages.rowid > ?
            AND (
                sender_id = ?
                OR receiver_id = ?
                OR group_id IN (
                    SELECT group_id
                    FROM group_members
                    WHERE user_id = ?
                )
            )
            ORDER BY messages.rowid ASC
            """,
            (
                last_message_rowid,
                user_id,
                user_id,
                user_id
            )
        ).fetchall()

        return [dict(message) for message in messages]

    finally:
        conn.close()

def create_group(group_name, created_by, member_ids):

    group_name = group_name.strip()

    if not group_name:
        return None

    members = set(member_ids)
    members.add(created_by)

    if len(members) < 3:
        return None

    conn = get_connection()

    try:
        cursor = conn.execute(
            """
            INSERT INTO groups (group_name, created_by)
            VALUES (?, ?)
            """,
            (group_name, created_by)
        )

        group_id = cursor.lastrowid

        for user_id in members:
            conn.execute(
                """
                INSERT INTO group_members (group_id, user_id)
                VALUES (?, ?)
                """,
                (group_id, user_id)
            )

        conn.commit()
        return group_id

    except sqlite3.IntegrityError:
        conn.rollback()
        return None

    finally:
        conn.close()

def get_group_members(group_id):

    conn = get_connection()

    try:
        members = conn.execute(
            """
            SELECT users.user_id, users.username
            FROM users
            JOIN group_members
            ON users.user_id = group_members.user_id
            WHERE group_members.group_id = ?
            ORDER BY users.user_id
            """,
            (group_id,)
        ).fetchall()

        return [dict(member) for member in members]

    finally:
        conn.close()

def get_user_groups(user_id):

    conn = get_connection()

    try:
        groups = conn.execute(
            """
            SELECT groups.*
            FROM groups
            JOIN group_members
            ON groups.group_id = group_members.group_id
            WHERE group_members.user_id = ?
            ORDER BY groups.group_id
            """,
            (user_id,)
        ).fetchall()

        return [dict(group) for group in groups]

    finally:
        conn.close()

def get_group_history(user_id, group_id):

    conn = get_connection()

    try:
        member = conn.execute(
            """
            SELECT 1 FROM group_members
            WHERE user_id = ? AND group_id = ?
            """,
            (user_id, group_id)
        ).fetchone()

        if member is None:
            return None

        messages = conn.execute(
            """
            SELECT rowid AS sync_id, messages.*
            FROM messages
            WHERE group_id = ?
            ORDER BY rowid ASC
            """,
            (group_id,)
        ).fetchall()

        return [dict(message) for message in messages]

    finally:
        conn.close()

if __name__ == "__main__":
    init_db()