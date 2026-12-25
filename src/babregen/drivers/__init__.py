# SPDX-FileCopyrightText: 2026 bartzbeielstein
# SPDX-License-Identifier: AGPL-3.0-or-later

"""Drivers that regenerate one unit with an LLM.

``babregen.drivers.local`` regenerates a unit with a local model in short sessions,
which it asks through ``babregen.drivers.chat``. It is non-deterministic: it never
belongs in ``make guard``. It is not re-exported by `babregen`, so ``import babregen``
stays free of the driver.
"""
