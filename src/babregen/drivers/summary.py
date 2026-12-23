# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""A summary of a study report, written by a local model (``babregen report --summary-model``).

The one function of this module sends the text of a report to a model server on this
machine and returns what the model wrote. It is non-deterministic and never belongs in
``make guard``. The report itself is made without it (`babregen.study`), and the text that
comes back is wrapped by `babregen.study.model_summary`, which names the model and lists
the numbers that the report does not hold. The endpoint must be local, by the rule of
``babregen run``: the text of a study does not leave the machine.
"""

from __future__ import annotations

import json
import re

from babregen._tools import SUMMARY_TOKENS, ConfigurationError, ExternalToolError
from babregen.drivers.local import _FAULTS, _exchange

__all__ = ["INSTRUCTION", "summarise"]

INSTRUCTION = (
    "You write the summary section of the report of a study on regenerative software. "
    "The report follows in the next message. Use only what the report says. Every "
    "number that you write must stand in the report: do not compute a percentage, a "
    "sum or a rate yourself. Write plain text without headings, tables or lists: first "
    "one paragraph of at most 120 words on what was done and what was found, then one "
    "paragraph of at most 120 words on the recommendations in the order of their "
    "priority, each named by its number (R1, R2), and on the deviations, then one "
    "sentence on what the study cannot show. If a recommendation of the priority high "
    "names an intent item and the lines that a repair changes, you may add one "
    "paragraph of at most 60 words that begins with 'Proposal of the model:' and gives "
    "one sentence for the docstring or the intent item, built from that evidence. Do "
    "not praise the study and do not add other advice that the report does not give."
)
"""The system message of the request: what the summary holds and what it must not do."""


def summarise(
    endpoint: str,
    model: str,
    report: str,
    *,
    seed: int = 1,
    temperature: float = 0.2,
    max_tokens: int = SUMMARY_TOKENS,
    timeout: float = 1800.0,
) -> str:
    """Ask a local model for the summary of `report` (``POST /v1/chat/completions``).

    One request is made, with `INSTRUCTION` as the system message and the report as the
    message of the user. The reasoning of a reasoning model is not used: the answer is
    the content of the reply, without a ``<think>`` block.

    Args:
        endpoint: Base URL of the server; ``http://localhost:PORT``,
            ``http://127.0.0.1:PORT`` or ``http://[::1]:PORT``.
        model: The identifier of the model in the server.
        report: The report text.
        seed: The seed of the request. Defaults to 1.
        temperature: The sampling temperature. Defaults to 0.2.
        max_tokens: The upper bound of the reply, the reasoning included. Defaults to
            `babregen._tools.SUMMARY_TOKENS`.
        timeout: Seconds that the whole request may take. Defaults to 1800.0.

    Returns:
        str: The summary, without surrounding blank lines.

    Raises:
        ConfigurationError: If `endpoint` is not plainly local.
        ExternalToolError: If the server cannot be reached, does not answer in time or
            answers with something else than a reply with a text.

    Examples:
        ```{python}
        from babregen._tools import ConfigurationError, ExternalToolError
        from babregen.drivers.summary import summarise

        try:
            summarise("http://127.0.0.1:9", "model", "# Report", timeout=1.0)
        except ExternalToolError as exc:
            print("no server:", "127.0.0.1:9" in str(exc))
        try:
            summarise("http://example.org", "model", "# Report")
        except ConfigurationError as exc:
            print("refused:", "not a local endpoint" in str(exc))
        ```
    """
    body = json.dumps(
        {
            "model": model,
            "messages": [
                {"role": "system", "content": INSTRUCTION},
                {"role": "user", "content": report},
            ],
            "temperature": temperature,
            "seed": seed,
            "max_tokens": max_tokens,
            "stream": False,
        }
    ).encode("utf-8")
    try:
        reply = json.loads(_exchange(endpoint, "/v1/chat/completions", timeout, body))
        text = reply["choices"][0]["message"]["content"] or ""
    except ConfigurationError:
        raise
    except _FAULTS as exc:
        raise ExternalToolError(
            f"no summary from the model {model} at {endpoint.rstrip('/')}: {exc}. "
            "Load the model in LM Studio and start its local server, or leave out "
            "--summary-model: the report does not need it."
        ) from exc
    text = re.sub(r"(?s)<think>.*?</think>", "", str(text)).strip()
    if not text:
        raise ExternalToolError(
            f"the model {model} answered without a text; a reasoning model may need "
            "more tokens for its reply (--summary-tokens)"
        )
    return text
