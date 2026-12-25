"""Monitor xai-org/x-algorithm ranking parameters and reply-spam signals."""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

__version__ = "0.1.0"

REPO_SLUG = "xai-org/x-algorithm"
PARAMS_PATH = "vm-ranker/params.rs"
SIGNALS_PATH = "grox/core/lm/thread.py"
LOGGED_FIELDS_PATH = "grox/flows/reply_spam/task_rank_replies.py"
TRACKED_PATHS = (PARAMS_PATH, SIGNALS_PATH, LOGGED_FIELDS_PATH)

RAW_BASE_URL = f"https://raw.githubusercontent.com/{REPO_SLUG}"
API_COMMIT_URL = f"https://api.github.com/repos/{REPO_SLUG}/commits"

_INT_RE = re.compile(r"^[+-]?\d(?:_?\d)*$")
_FLOAT_RE = re.compile(r"^[+-]?(?:\d(?:_?\d)*\.\d(?:_?\d)*|\d(?:_?\d)*[eE][+-]?\d+)$")
_SIGNAL_LABEL_RE = re.compile(r"^\s*-\s*([^:\n]+):")
_LOGGED_FIELD_RE = re.compile(r"(?<![.\w])([A-Za-z_][A-Za-z0-9_]*)\s*=(?!=)")


def _strip_rust_comments(text: str) -> str:
    """Remove Rust line and block comments while preserving string literals."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == '"':
            out.append(ch)
            i += 1
            while i < n:
                sc = text[i]
                out.append(sc)
                if sc == "\\" and i + 1 < n:
                    i += 1
                    out.append(text[i])
                elif sc == '"':
                    i += 1
                    break
                i += 1
        elif ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
        elif ch == "/" and nxt == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _split_macro_args(body: str) -> list[str]:
    """Split comma-separated macro arguments while respecting quoted strings."""
    args: list[str] = []
    current: list[str] = []
    in_string = False
    i = 0
    n = len(body)
    while i < n:
        ch = body[i]
        if in_string:
            current.append(ch)
            if ch == "\\" and i + 1 < n:
                i += 1
                current.append(body[i])
            elif ch == '"':
                in_string = False
        elif ch == '"':
            in_string = True
            current.append(ch)
        elif ch == ",":
            token = "".join(current).strip()
            if token:
                args.append(token)
            current = []
        else:
            current.append(ch)
        i += 1
    tail = "".join(current).strip()
    if tail:
        args.append(tail)
    return args


def _parse_rust_value(raw: str) -> Any:
    """Convert a Rust literal token into a Python scalar."""
    token = raw.strip()
    if len(token) >= 2 and token[0] == '"' and token[-1] == '"':
        return token[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    if token == "true":
        return True
    if token == "false":
        return False
    if _INT_RE.match(token):
        return int(token.replace("_", ""))
    if _FLOAT_RE.match(token):
        return float(token.replace("_", ""))
    return token


def _format_value(value: Any) -> str:
    """Format a parameter value cleanly for Markdown output."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    return str(value)


def _values_equal(left: Any, right: Any) -> bool:
    """Compare two values while treating numerically equal values as equal."""
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool) and left is right
    left_num = _as_number(left)
    right_num = _as_number(right)
    if left_num is not None and right_num is not None:
        return left_num == right_num
    return left == right


def _as_number(value: Any) -> float | None:
    """Return a float if value represents a non-boolean number."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        cleaned = value.strip().replace("_", "")
        if _INT_RE.match(cleaned) or _FLOAT_RE.match(cleaned):
            return float(cleaned)
    return None


def parse_params(text: str) -> list[dict[str, Any]]:
    """Parse single-line and multi-line param!(...) entries from params.rs."""
    cleaned = _strip_rust_comments(text)
    params: list[dict[str, Any]] = []
    macro_re = re.compile(r"\bparam!\s*\(")
    pos = 0
    while True:
        match = macro_re.search(cleaned, pos)
        if not match:
            break
        start = match.end()
        depth = 1
        in_string = False
        i = start
        while i < len(cleaned) and depth > 0:
            ch = cleaned[i]
            if in_string:
                if ch == "\\" and i + 1 < len(cleaned):
                    i += 1
                elif ch == '"':
                    in_string = False
            elif ch == '"':
                in_string = True
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            i += 1
        if depth != 0:
            break
        body = cleaned[start : i - 1]
        pos = i
        args = _split_macro_args(body)
        if len(args) != 4:
            continue
        name, param_type, raw_switch, raw_value = args
        switch = _parse_rust_value(raw_switch)
        value = _parse_rust_value(raw_value)
        params.append(
            {
                "name": name,
                "type": param_type,
                "switch": str(switch),
                "value": value,
            }
        )
    return params


def _iter_ast_in_source_order(node: ast.AST) -> list[ast.AST]:
    """Return AST descendants sorted in source order."""
    nodes = list(ast.walk(node))
    nodes.sort(key=lambda n: (getattr(n, "lineno", 0), getattr(n, "col_offset", 0)))
    return nodes


def parse_signals(text: str) -> list[str]:
    """Extract reply anti-spam signal labels from ThreadRenderer._render_signals."""
    labels: list[str] = []
    seen: set[str] = set()
    tree = ast.parse(text)
    for node in _iter_ast_in_source_order(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if node.name != "_render_signals":
            continue
        for sub in _iter_ast_in_source_order(node):
            candidate: str | None = None
            if isinstance(sub, ast.JoinedStr) and sub.values:
                first = sub.values[0]
                if isinstance(first, ast.Constant) and isinstance(first.value, str):
                    candidate = first.value
            elif isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                candidate = sub.value
            if candidate is None:
                continue
            match = _SIGNAL_LABEL_RE.match(candidate)
            if match:
                label = match.group(1).strip()
                if label and label not in seen:
                    seen.add(label)
                    labels.append(label)
    return labels


def _extract_fields_from_expr(expr: ast.AST, out: list[str], seen: set[str]) -> None:
    """Collect identifier= field names from string literals inside an AST expression."""
    if isinstance(expr, ast.JoinedStr):
        for part in expr.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                for name in _LOGGED_FIELD_RE.findall(part.value):
                    if name not in seen:
                        seen.add(name)
                        out.append(name)
    elif isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        for name in _LOGGED_FIELD_RE.findall(expr.value):
            if name not in seen:
                seen.add(name)
                out.append(name)
    elif isinstance(expr, ast.BinOp) and isinstance(expr.op, ast.Add):
        _extract_fields_from_expr(expr.left, out, seen)
        _extract_fields_from_expr(expr.right, out, seen)


def parse_logged_fields(text: str) -> list[str]:
    """Extract logged field names from logger.* calls in source order."""
    fields: list[str] = []
    seen: set[str] = set()
    tree = ast.parse(text)
    for node in _iter_ast_in_source_order(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "logger"
        ):
            continue
        for arg in node.args:
            _extract_fields_from_expr(arg, fields, seen)
    return fields


def _get_git_commit(repo_dir: Path) -> str:
    """Return the short HEAD commit SHA from a local git clone, or 'unknown'."""
    try:
        result = subprocess.run(
            ["git", "-C", str(repo_dir), "rev-parse", "HEAD"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    if result.returncode != 0:
        return "unknown"
    sha = result.stdout.strip()
    return sha[:7] if sha else "unknown"


def _fetch_url(url: str, timeout: float, accept: str | None = None) -> str:
    """Fetch UTF-8 text from a URL with a clear error message on failure."""
    headers = {"User-Agent": f"x-algorithm-watch/{__version__}"}
    if accept:
        headers["Accept"] = accept
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Failed to fetch {url}: {exc}") from exc


def load_sources(
    repo_dir: str | None = None,
    ref: str = "main",
    timeout: float = 15.0,
) -> tuple[dict[str, str], str, str]:
    """Load the three tracked files from a local clone or live from GitHub."""
    contents: dict[str, str] = {}
    if repo_dir is not None:
        base = Path(repo_dir)
        if not base.is_dir():
            raise RuntimeError(f"Repository directory not found: {repo_dir}")
        for rel_path in TRACKED_PATHS:
            target = base / rel_path
            if not target.is_file():
                raise RuntimeError(f"Missing tracked file: {rel_path}")
            contents[rel_path] = target.read_text(encoding="utf-8")
        commit = _get_git_commit(base)
        return contents, "local clone", commit

    for rel_path in TRACKED_PATHS:
        url = f"{RAW_BASE_URL}/{ref}/{rel_path}"
        contents[rel_path] = _fetch_url(url, timeout=timeout)

    commit = "unknown"
    try:
        payload = _fetch_url(
            f"{API_COMMIT_URL}/{ref}",
            timeout=timeout,
            accept="application/vnd.github+json",
        )
        data = json.loads(payload)
        sha = data.get("sha")
        if isinstance(sha, str) and sha:
            commit = sha[:7]
    except (RuntimeError, ValueError, KeyError):
        commit = "unknown"

    return contents, f"GitHub ({REPO_SLUG}@{ref})", commit


def diff_snapshots(
    previous: dict[str, Any] | None,
    current: dict[str, Any],
) -> dict[str, Any]:
    """Compare two snapshots and return structured changes."""
    if previous is None:
        return {
            "baseline": True,
            "has_changes": False,
            "params": {"added": [], "removed": [], "changed": []},
            "signals": {"added": [], "removed": []},
            "logged_fields": {"added": [], "removed": []},
        }

    prev_params = {p["name"]: p for p in previous.get("params", [])}
    curr_params = {p["name"]: p for p in current.get("params", [])}

    added_params = [curr_params[name] for name in curr_params if name not in prev_params]
    removed_params = [
        prev_params[name] for name in prev_params if name not in curr_params
    ]
    changed_params: list[dict[str, Any]] = []
    for name, curr in curr_params.items():
        if name not in prev_params:
            continue
        prev = prev_params[name]
        value_changed = not _values_equal(prev.get("value"), curr.get("value"))
        type_changed = prev.get("type") != curr.get("type")
        switch_changed = prev.get("switch") != curr.get("switch")
        if value_changed or type_changed or switch_changed:
            changed_params.append(
                {
                    "name": name,
                    "old": prev.get("value"),
                    "new": curr.get("value"),
                    "old_type": prev.get("type"),
                    "new_type": curr.get("type"),
                    "old_switch": prev.get("switch"),
                    "new_switch": curr.get("switch"),
                }
            )

    prev_signals = list(previous.get("signals", []))
    curr_signals = list(current.get("signals", []))
    added_signals = [s for s in curr_signals if s not in prev_signals]
    removed_signals = [s for s in prev_signals if s not in curr_signals]

    prev_fields = list(previous.get("logged_fields", []))
    curr_fields = list(current.get("logged_fields", []))
    added_fields = [f for f in curr_fields if f not in prev_fields]
    removed_fields = [f for f in prev_fields if f not in curr_fields]

    has_changes = any(
        (
            added_params,
            removed_params,
            changed_params,
            added_signals,
            removed_signals,
            added_fields,
            removed_fields,
        )
    )
    return {
        "baseline": False,
        "has_changes": has_changes,
        "params": {
            "added": added_params,
            "removed": removed_params,
            "changed": changed_params,
        },
        "signals": {"added": added_signals, "removed": removed_signals},
        "logged_fields": {"added": added_fields, "removed": removed_fields},
    }


def _render_changes_lines(diff: dict[str, Any]) -> list[str]:
    """Render the Markdown lines for a diff object."""
    lines: list[str] = ["## Changes", ""]
    if diff.get("baseline"):
        lines.append("Baseline saved. No previous snapshot to compare against.")
        return lines
    if not diff.get("has_changes"):
        lines.append("No changes detected.")
        return lines

    param_diff = diff["params"]
    if param_diff["added"] or param_diff["removed"] or param_diff["changed"]:
        lines.append("### Ranking parameters")
        for item in param_diff["added"]:
            lines.append(f"- Added `{item['name']}` ({item['type']}): {_format_value(item['value'])}")
        for item in param_diff["removed"]:
            lines.append(f"- Removed `{item['name']}` ({item['type']}): {_format_value(item['value'])}")
        for item in param_diff["changed"]:
            details: list[str] = []
            if not _values_equal(item["old"], item["new"]):
                details.append(f"{_format_value(item['old'])} -> {_format_value(item['new'])}")
            if item["old_type"] != item["new_type"]:
                details.append(f"type {item['old_type']} -> {item['new_type']}")
            if item["old_switch"] != item["new_switch"]:
                details.append(f"switch `{item['old_switch']}` -> `{item['new_switch']}`")
            lines.append(f"- Changed `{item['name']}`: " + ", ".join(details))
        lines.append("")

    signal_diff = diff["signals"]
    if signal_diff["added"] or signal_diff["removed"]:
        lines.append("### Reply anti-spam signals")
        for label in signal_diff["added"]:
            lines.append(f"- Added: {label}")
        for label in signal_diff["removed"]:
            lines.append(f"- Removed: {label}")
        lines.append("")

    field_diff = diff["logged_fields"]
    if field_diff["added"] or field_diff["removed"]:
        lines.append("### Logged reply-spam fields")
        for field in field_diff["added"]:
            lines.append(f"- Added: `{field}`")
        for field in field_diff["removed"]:
            lines.append(f"- Removed: `{field}`")
        lines.append("")

    while lines and lines[-1] == "":
        lines.pop()
    return lines


def render_markdown(
    snapshot: dict[str, Any],
    diff: dict[str, Any] | None = None,
    diff_only: bool = False,
) -> str:
    """Render a snapshot (and optional diff) as Markdown."""
    lines: list[str] = [
        "# x-algorithm-watch",
        "",
        f"- Source: {snapshot['source']}",
        f"- Commit: `{snapshot['commit']}`",
        "",
    ]

    if diff_only:
        if diff is None:
            lines.append("## Changes")
            lines.append("")
            lines.append("Baseline snapshot (no previous state provided).")
        else:
            lines.extend(_render_changes_lines(diff))
        return "\n".join(lines) + "\n"

    lines.append(f"## Ranking parameters ({PARAMS_PATH})")
    lines.append("")
    lines.append("| Parameter | Type | Switch | Value |")
    lines.append("| --- | --- | --- | --- |")
    for item in snapshot["params"]:
        lines.append(
            f"| {item['name']} | {item['type']} | `{item['switch']}` | {_format_value(item['value'])} |"
        )
    lines.append("")

    lines.append(f"## Reply anti-spam signals ({SIGNALS_PATH})")
    lines.append("")
    for label in snapshot["signals"]:
        lines.append(f"- {label}")
    lines.append("")

    lines.append(f"## Logged reply-spam fields ({LOGGED_FIELDS_PATH})")
    lines.append("")
    for field in snapshot["logged_fields"]:
        lines.append(f"- `{field}`")

    if diff is not None:
        lines.append("")
        lines.extend(_render_changes_lines(diff))

    return "\n".join(lines) + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="x-algorithm-watch",
        description=(
            f"Track ranking parameters and reply-spam signals in {REPO_SLUG}."
        ),
    )
    parser.add_argument(
        "--repo-dir",
        help="Read tracked files from a local clone instead of fetching from GitHub.",
    )
    parser.add_argument(
        "--ref",
        default="main",
        help="Git branch, tag, or commit SHA for live GitHub fetches (default: main).",
    )
    parser.add_argument(
        "--state",
        help="Path to a JSON snapshot file for baseline storage and diff comparison.",
    )
    parser.add_argument(
        "--no-save",
        action="store_true",
        help="Compare against --state without writing the updated snapshot.",
    )
    parser.add_argument(
        "--format",
        choices=("md", "json"),
        default="md",
        dest="output_format",
        help="Output format (default: md).",
    )
    parser.add_argument(
        "--diff-only",
        action="store_true",
        help="Show only changes instead of full tables.",
    )
    parser.add_argument(
        "--fail-on-change",
        action="store_true",
        help="Exit with code 2 when a previous snapshot exists and changes are detected.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    try:
        contents, source, commit = load_sources(repo_dir=args.repo_dir, ref=args.ref)
        snapshot: dict[str, Any] = {
            "source": source,
            "commit": commit,
            "params": parse_params(contents[PARAMS_PATH]),
            "signals": parse_signals(contents[SIGNALS_PATH]),
            "logged_fields": parse_logged_fields(contents[LOGGED_FIELDS_PATH]),
        }

        previous: dict[str, Any] | None = None
        state_path: Path | None = Path(args.state) if args.state else None
        diff: dict[str, Any] | None = None

        if state_path is not None:
            if state_path.exists():
                try:
                    previous = json.loads(state_path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    raise RuntimeError(
                        f"Failed to read state file {state_path}: {exc}"
                    ) from exc
            diff = diff_snapshots(previous, snapshot)
            if not args.no_save:
                state_path.parent.mkdir(parents=True, exist_ok=True)
                state_path.write_text(
                    json.dumps(snapshot, indent=2) + "\n",
                    encoding="utf-8",
                )

        if args.output_format == "json":
            if args.diff_only:
                payload: dict[str, Any] = {
                    "source": snapshot["source"],
                    "commit": snapshot["commit"],
                    "changes": diff if diff is not None else diff_snapshots(None, snapshot),
                }
            else:
                payload = {
                    **snapshot,
                    "changes": diff if diff is not None else diff_snapshots(None, snapshot),
                }
            print(json.dumps(payload, indent=2))
        else:
            print(
                render_markdown(snapshot, diff=diff, diff_only=args.diff_only),
                end="",
            )

        if args.fail_on_change and diff is not None and not diff["baseline"] and diff["has_changes"]:
            return 2
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
