# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Setup test of clause (8) of regen/decisions/study-protocol.toml: one prompt longer than
the context length is sent to the server, and its answer is archived.

The prompt is the word " word" 200,000 times after "Count:", far more tokens than the
context length of 131,072 that the model is loaded with. It goes to the endpoint of the
driver, /v1/completions of LM Studio on localhost, with max_tokens 8. The script writes
overlong.toml next to itself: the HTTP status, the body of the answer (cut at 4,000
characters), the usage that the server reports, and the seconds. It states no conclusion:
an answer with an error status and no completion shows a server that stops; an answer with
status 200 and a completion shows one that accepts the prompt, and usage.prompt_tokens
then says how much of it was kept. Standard library only.

    .venv/bin/python regen/runs/study/setup/overlong.py
"""

import hashlib
import http.client
import json
import time
from pathlib import Path

MODEL = "qwen3.5-122b-a10b"
CONTEXT_LENGTH = 131072
WORDS = 200_000
PROMPT = "Count:" + " word" * WORDS


def main() -> None:
    body = json.dumps(
        {"model": MODEL, "prompt": PROMPT, "max_tokens": 8, "temperature": 0.0, "seed": 1}
    ).encode()
    started = time.time()
    status, text, error = -1, "", ""
    try:
        connection = http.client.HTTPConnection("127.0.0.1", 1234, timeout=3600)
        connection.request(
            "POST", "/v1/completions", body=body, headers={"Content-Type": "application/json"}
        )
        response = connection.getresponse()
        status = response.status
        text = response.read().decode("utf-8", errors="replace")
        connection.close()
    except Exception as exc:  # the failure itself is the result
        error = f"{type(exc).__name__}: {exc}"
    seconds = round(time.time() - started, 1)
    usage, finish, completion = {}, "", ""
    try:
        reply = json.loads(text)
        usage = reply.get("usage") or {}
        choices = reply.get("choices") or [{}]
        finish = str(choices[0].get("finish_reason", ""))
        completion = str(choices[0].get("text", ""))
    except (ValueError, AttributeError, IndexError):
        pass
    lines = [
        "# Written by overlong.py; see its docstring.",
        f"model = {json.dumps(MODEL)}",
        'endpoint = "http://127.0.0.1:1234/v1/completions"',
        f"context_length = {CONTEXT_LENGTH}",
        f"prompt_words = {WORDS}",
        f"prompt_chars = {len(PROMPT)}",
        f"prompt_sha256 = {json.dumps(hashlib.sha256(PROMPT.encode()).hexdigest())}",
        "max_tokens = 8",
        f"http_status = {status}",
        f"transport_error = {json.dumps(error)}",
        f"seconds = {seconds}",
        f"usage_prompt_tokens = {json.dumps(usage.get('prompt_tokens', -1))}",
        f"usage_completion_tokens = {json.dumps(usage.get('completion_tokens', -1))}",
        f"finish_reason = {json.dumps(finish)}",
        f"completion = {json.dumps(completion)}",
        f"body_chars = {len(text)}",
        f"body = {json.dumps(text[:4000])}",
        "",
    ]
    out = Path(__file__).with_name("overlong.toml")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
