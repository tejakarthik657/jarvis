"""Bridge to the user's phone. The backend sends `phone.command` events over the live stream; the Android
accessibility service (which keeps its own connection, even with the app closed) executes them and POSTs the
result back. Commands are request/response with a timeout, so a missing or locked phone fails cleanly."""

from __future__ import annotations

import asyncio
from typing import Any

from . import db, devices
from .events import bus

_waiting: dict[str, asyncio.Future] = {}
_device: dict[str, Any] = {"online": False, "last_seen": 0.0, "info": {}}
ONLINE_WINDOW_S = 75


class PhoneUnavailable(RuntimeError):
    pass


def hello(info: dict) -> dict:
    _device.update(online=True, last_seen=db.now(), info=info)
    return status()


def status() -> dict:
    online = _device["online"] and db.now() - _device["last_seen"] < ONLINE_WINDOW_S
    return {"online": online, "last_seen": _device["last_seen"], "info": _device["info"]}


async def command(op: str, args: dict | None = None, *, task_id: str | None = None, agent_id: str | None = None,
                  timeout: float = 25) -> dict:
    if devices.pc_only():
        raise PhoneUnavailable(devices.PC_ONLY_MESSAGE)
    if not status()["online"]:
        raise PhoneUnavailable("Your phone isn't connected — open Jarvis on the phone and turn on 'Phone hands'.")
    cmd_id = db.new_id("cmd")
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    _waiting[cmd_id] = fut
    bus.publish("phone.command", {"cmd_id": cmd_id, "op": op, "args": args or {}}, task_id=task_id, agent_id=agent_id,
                actor="phone")
    try:
        res = await asyncio.wait_for(fut, timeout)
    except asyncio.TimeoutError:
        raise PhoneUnavailable(f"The phone didn't answer '{op}' within {int(timeout)} s (screen locked or service off).")
    finally:
        _waiting.pop(cmd_id, None)
    if not res.get("ok"):
        raise RuntimeError(res.get("error") or f"phone could not {op}")
    return res.get("data") or {}


def result(cmd_id: str, payload: dict) -> bool:
    _device.update(online=True, last_seen=db.now())
    fut = _waiting.get(cmd_id)
    if fut and not fut.done():
        fut.set_result(payload)
        return True
    return False
