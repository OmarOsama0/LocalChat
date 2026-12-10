"""Group chat logic (Student 4).

Design decision: a group message is stored ONCE in the messages table with its
group_id. Who can see it is decided by the group_members table, so every member
gets the same single copy. Missed group messages come back through the same
sync_id cursor as private messages, which is why each one arrives exactly once.

Known limit: members are fixed when the group is created (no add / leave).
"""

from server import database

MIN_MEMBERS = 3           # the creator plus at least two other users
MAX_GROUP_NAME_LENGTH = 50


def _as_user_id(value):
    # True/False count as ints in Python, so reject them explicitly.
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def validate_group(creator_id, data):
    """Check a create-group request. Returns (clean, None) or (None, error)."""
    if not isinstance(data, dict):
        return None, "Invalid group format"

    name = data.get("group_name")
    if not isinstance(name, str) or not name.strip():
        return None, "Group name is required"
    name = name.strip()
    if len(name) > MAX_GROUP_NAME_LENGTH:
        return None, f"Group name too long (max {MAX_GROUP_NAME_LENGTH} characters)"

    raw_members = data.get("member_ids")
    if not isinstance(raw_members, list):
        return None, "member_ids must be a list of user ids"

    member_ids = set()
    for raw in raw_members:
        user_id = _as_user_id(raw)
        if user_id is None:
            return None, "member_ids must be a list of user ids"
        member_ids.add(user_id)

    member_ids.add(creator_id)   # the creator is always a member
    if len(member_ids) < MIN_MEMBERS:
        return None, f"A group needs at least {MIN_MEMBERS} members including you"

    known_ids = {user["user_id"] for user in database.get_users()}
    if not member_ids <= known_ids:
        return None, "Unknown user in member_ids"

    return {"group_name": name, "member_ids": sorted(member_ids)}, None


def group_details(group_id, group_name):
    return {
        "group_id": group_id,
        "group_name": group_name,
        "members": database.get_group_members(group_id),
    }


def create_group(creator_id, data):
    """Validate and save a new group. Returns (group, None) or (None, error)."""
    clean, error = validate_group(creator_id, data)
    if error:
        return None, error

    group_id = database.create_group(clean["group_name"], creator_id, clean["member_ids"])
    if group_id is None:
        return None, "Could not create the group"

    return group_details(group_id, clean["group_name"]), None


def list_groups(user_id):
    """All groups the user belongs to, each with its member list."""
    return [
        group_details(group["group_id"], group["group_name"])
        for group in database.get_user_groups(user_id)
    ]
