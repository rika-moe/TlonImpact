from uuid import uuid4


def new_prototype_id() -> str:
    return f"p-{uuid4().hex}"


def new_member_id() -> str:
    return f"m-{uuid4().hex}"
