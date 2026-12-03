import uuid
from pathlib import Path

import aiohttp

from tests.prototype_helpers import builtin_id

from .conftest import WEBUI_HEADERS, _assert_delivered, _register_human, _send_mail


async def test_mail_to_agent_lands_in_inbox(tlon_server: tuple[str, Path]) -> None:
    base_url, tlon_home = tlon_server
    token = f"smoke-{uuid.uuid4().hex}"

    async with (
        aiohttp.ClientSession(
            headers=WEBUI_HEADERS, timeout=aiohttp.ClientTimeout(total=30.0)
        ) as http,
        http.post(
            f"{base_url}/admin/config/agents",
            json={
                "prototype": builtin_id("标准智能体"),
                "name": "林知遥",
                "model": "openai/gpt-4o",
            },
        ) as resp,
    ):
        assert resp.status == 200
        agent_id = (await resp.json())["agent_id"]

    async with aiohttp.ClientSession(
        headers=WEBUI_HEADERS, timeout=aiohttp.ClientTimeout(total=30.0)
    ) as http:
        accepted = await _send_mail(http, base_url, token, to=[agent_id], subject="smoke")

    assert accepted
    await _assert_delivered(tlon_home, agent_id, token)


async def test_mail_to_known_human_lands_in_inbox(tlon_server: tuple[str, Path]) -> None:
    base_url, tlon_home = tlon_server
    token = f"smoke-{uuid.uuid4().hex}"

    async with aiohttp.ClientSession(
        headers=WEBUI_HEADERS, timeout=aiohttp.ClientTimeout(total=30.0)
    ) as http:
        _register_human(tlon_home, "bob")
        accepted = await _send_mail(http, base_url, token, to=["bob"], subject="smoke")

    assert accepted
    await _assert_delivered(tlon_home, "human:bob", token)
