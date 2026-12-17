"""Terminal output and questions."""

from __future__ import annotations

import getpass
import sys

USE_COLOR = sys.stdout.isatty()
COLORS = {"PASS": "32", "TODO": "33", "WARN": "33", "FAIL": "31", "SKIP": "90", "INFO": "36"}


def color(text: str, status: str) -> str:
    code = COLORS.get(status)
    return f"\033[{code}m{text}\033[0m" if USE_COLOR and code else text


def step(title: str) -> None:
    print(f"\n{color('==>', 'INFO')} {title}", flush=True)


def ok(text: str) -> None:
    print(f"    {color('✓', 'PASS')} {text}", flush=True)


def warn(text: str) -> None:
    print(f"    {color('!', 'WARN')} {text}", flush=True)


def fail(text: str) -> None:
    print(f"    {color('✗', 'FAIL')} {text}", file=sys.stderr, flush=True)


def ask(prompt: str, default: str = "", validate=None) -> str:
    while True:
        suffix = f" [{default}]" if default else ""
        value = input(f"{prompt}{suffix}: ").strip() or default
        if not value:
            print("  (required)")
            continue
        if validate:
            err = validate(value)
            if err:
                print(f"  {err}")
                continue
        return value


def ask_secret(prompt: str, confirm: bool = False, allow_empty: bool = False) -> str:
    while True:
        value = getpass.getpass(f"{prompt}: ")
        if not value and not allow_empty:
            print("  (required)")
            continue
        if confirm and value and getpass.getpass("  again: ") != value:
            print("  (did not match, try again)")
            continue
        return value


def ask_yes(prompt: str, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        value = input(f"{prompt} [{hint}]: ").strip().lower()
        if not value:
            return default
        if value in ("y", "yes"):
            return True
        if value in ("n", "no"):
            return False


def confirm(prompt: str, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        fail(f"{prompt}: needs confirmation; run again with --yes")
        return False
    return ask_yes(prompt)
