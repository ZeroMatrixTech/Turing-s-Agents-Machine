# SPDX-License-Identifier: AGPL-3.0-only
"""Helpers for building deterministic, fully local model responses."""
from .awake import MODEL
from .operations import enc


def call(identity, device, action, **arguments):
    name = "observe" if (device, action) in {
        ("memory", "read"), ("memory", "search")
    } else "act"
    params = dict(device=device, action=action, **arguments)
    return {
        "id": identity,
        "type": "function",
        "function": {"name": name, "arguments": enc(params)},
    }


def reply(*calls, text=""):
    """Match the historical wire format. Usage is synthetic and fixed."""
    message = dict(role="assistant", content=text, tool_calls=list(calls))
    return {
        "model": MODEL,
        "peak": False,
        "usage": {"prompt_tokens": 20, "completion_tokens": 2},
        "choices": [{
            "message": message,
            "finish_reason": "tool_calls" if calls else "stop",
        }],
    }
