#!/usr/bin/env python3
"""Deterministic, zero-LLM leads extractor for Punchcard's Prepare once context pack.

Usage:
    python3 leads.py <repo_path> <base_sha> <head_sha>

Outputs a compact markdown block (`## Deterministic Leads`) covering:
  1. Missing git-log co-change partners (Principle 11.4)
  2. Recent fix-commit hotspots per touched file (Principle 11.4)
  3. Newly introduced literals/regexes already present elsewhere in the repo (Principle 1.4)
  4. New import/dependency edges added by the diff (Principle 3.1)
  5. Implementation & call-site counts for newly added abstractions (Principle 3.2)

Stdlib + git only. Never modifies the repository.
"""
from __future__ import annotations

import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

MAX_LOG_COMMITS = 400
MAX_FILES_PER_COMMIT = 25  # skip mega-sweeps / formatting commits
MIN_COCHANGE_SHARED = 3
MIN_COCHANGE_RATIO = 0.40
MAX_COCHANGE_ROWS = 8
MIN_FIX_COMMITS = 2
MAX_HOTSPOT_ROWS = 6
MAX_DUP_LITERAL_ROWS = 8
MAX_DUP_OTHER_FILES = 8  # >8 files usually means ubiquitous keyword, not duplicated secret
MAX_IMPORT_FILES = 10
MAX_ABSTRACTION_ROWS = 10

TEST_PATH_RE = re.compile(
    r"(^|/)(tests?|__tests__|spec|specs|testdata|fixtures|benchmarks?)(/|$)"
    r"|(_test\.go|_test\.rs|_test\.py|\.test\.[jt]sx?|\.spec\.[jt]sx?|test_[^/]+\.py)$",
    re.IGNORECASE,
)
SKIP_FILE_RE = re.compile(
    r"(\.(md|mdx|rst|txt|adoc|lock|json|ya?ml|toml|svg|png|jpg|gif|ico|map|min\.js|css|scss|html|xml)$"
    r"|(^|/)(docs?|content)(/|$)"
    r"|(^|/)(CHANGELOG|LICENSE|README|Makefile|Dockerfile|go\.sum|package-lock\.json|pnpm-lock\.yaml|yarn\.lock|Cargo\.lock|uv\.lock))",
    re.IGNORECASE,
)
FIX_SUBJECT_RE = re.compile(
    r"\b(fix|fixes|fixed|fixing|bug|bugfix|hotfix|revert|regress|regression|patch|crash|panic|broken)\b",
    re.IGNORECASE,
)


def git(repo: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", "-C", str(repo), *args],
        text=True,
        capture_output=True,
        errors="replace",
    )
    if res.returncode != 0:
        return ""
    return res.stdout


def is_test_path(p: str) -> bool:
    return bool(TEST_PATH_RE.search(p))


def is_skip_file(p: str) -> bool:
    return bool(SKIP_FILE_RE.search(p))


def is_prod_code(p: str) -> bool:
    return not is_test_path(p) and not is_skip_file(p)


def changed_files(repo: Path, base: str, head: str) -> list[str]:
    out = git(repo, "diff", "--name-only", f"{base}..{head}")
    return [line.strip() for line in out.splitlines() if line.strip()]


def tracked_files_at(repo: Path, rev: str) -> set[str]:
    out = git(repo, "ls-tree", "-r", "--name-only", rev)
    return {line.strip() for line in out.splitlines() if line.strip()}


def parse_diff_hunks(repo: Path, base: str, head: str) -> dict[str, tuple[list[str], list[str]]]:
    """Return {path: (added_lines, removed_lines)} from unified=0 diff."""
    out = git(repo, "diff", "-U0", "--no-color", f"{base}..{head}")
    per_file: dict[str, tuple[list[str], list[str]]] = {}
    cur: str | None = None
    for line in out.splitlines():
        if line.startswith("+++ b/"):
            cur = line[6:].strip()
            per_file.setdefault(cur, ([], []))
        elif line.startswith("+++ /dev/null"):
            cur = None
        elif cur is not None:
            if line.startswith("+") and not line.startswith("+++"):
                per_file[cur][0].append(line[1:])
            elif line.startswith("-") and not line.startswith("---"):
                per_file[cur][1].append(line[1:])
    return per_file


def lead_cochange_and_hotspots(
    repo: Path, base: str, head: str, touched: list[str], existing_at_head: set[str]
) -> tuple[list[str], list[str]]:
    """Leads 1 & 2: Missing co-change partners + recent fix-commit density."""
    prod_touched = [f for f in touched if is_prod_code(f)]
    if not prod_touched:
        return [], []
    touched_set = set(touched)
    prod_set = set(prod_touched)

    raw = git(
        repo,
        "log",
        f"-n{MAX_LOG_COMMITS}",
        "--no-merges",
        "--format=<<<COMMIT>>>%s",
        "--name-only",
        base,
    )
    file_commits: Counter[str] = Counter()
    file_fixes: Counter[str] = Counter()
    cochange: dict[str, Counter[str]] = defaultdict(Counter)

    for block in raw.split("<<<COMMIT>>>"):
        block = block.strip()
        if not block:
            continue
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        subject = lines[0]
        files = [f for f in lines[1:] if f]
        if not files or len(files) > MAX_FILES_PER_COMMIT:
            continue
        is_fix = bool(FIX_SUBJECT_RE.search(subject))
        matched = [f for f in files if f in prod_set]
        if not matched:
            continue
        for f in matched:
            file_commits[f] += 1
            if is_fix:
                file_fixes[f] += 1
            for partner in files:
                if partner != f and partner not in touched_set and partner in existing_at_head and not is_skip_file(partner):
                    cochange[f][partner] += 1

    partner_rows: list[tuple[float, int, str, str, int]] = []
    for f, partners in cochange.items():
        total = file_commits[f]
        if total < MIN_COCHANGE_SHARED:
            continue
        for p, shared in partners.items():
            ratio = shared / total
            if shared >= MIN_COCHANGE_SHARED and ratio >= MIN_COCHANGE_RATIO:
                partner_rows.append((ratio, shared, f, p, total))
    partner_rows.sort(key=lambda x: (-x[0], -x[1], x[2], x[3]))
    cochange_lines = [
        f"- `{f}` changed without frequent partner `{p}` ({shared}/{total} commits, {int(round(ratio * 100))}%)"
        for ratio, shared, f, p, total in partner_rows[:MAX_COCHANGE_ROWS]
    ]

    hotspot_rows: list[tuple[int, float, str, int]] = []
    for f in prod_touched:
        total = file_commits[f]
        fixes = file_fixes[f]
        if fixes >= MIN_FIX_COMMITS and total >= 3:
            hotspot_rows.append((fixes, fixes / total, f, total))
    hotspot_rows.sort(key=lambda x: (-x[0], -x[1], x[2]))
    hotspot_lines = [
        f"- `{f}`: {fixes} fix commits in last {total} touches ({int(round(ratio * 100))}%)"
        for fixes, ratio, f, total in hotspot_rows[:MAX_HOTSPOT_ROWS]
    ]
    return cochange_lines, hotspot_lines


COMMENT_PREFIX_RE = re.compile(r"^\s*(#|//|/\*|\*|\"\"\"|''')")
IMPORT_LINE_RE = re.compile(r"^\s*(import\s|from\s+\S+\s+import\s|use\s|require\s*\(|export\s+.*from\s)")
STOP_LITERALS = {
    "utf-8", "utf8", "ascii", "latin-1", "localhost", "127.0.0.1", "0.0.0.0",
    "default", "unknown", "undefined", "function", "object", "string", "number",
    "boolean", "application/json", "text/plain", "text/html", "content-type",
    "authorization", "user-agent", "accept", "strict", "warning", "error",
}


def extract_string_literals(line: str, ext: str) -> list[str]:
    """Scan a single code line left-to-right for quoted string literals without crossing quotes."""
    results: list[str] = []
    i = 0
    n = len(line)
    # In Rust, single quotes are lifetimes/char literals, not strings
    quote_chars = ('"',) if ext == ".rs" else ('"', "'", "`")
    while i < n:
        ch = line[i]
        # Stop at inline line comments
        if ext == ".py" and ch == "#":
            break
        if ext in (".js", ".jsx", ".ts", ".tsx", ".go", ".rs") and ch == "/" and i + 1 < n and line[i + 1] == "/":
            break
        if ch in quote_chars:
            # Skip triple quotes
            if i + 2 < n and line[i : i + 3] == ch * 3:
                i += 3
                continue
            q = ch
            i += 1
            start = i
            escaped = False
            while i < n:
                c = line[i]
                if escaped:
                    escaped = False
                elif c == "\\" and q != "`":
                    escaped = True
                elif c == q:
                    body = line[start:i]
                    if 6 <= len(body) <= 72:
                        results.append(body)
                    i += 1
                    break
                i += 1
            else:
                break
        else:
            i += 1
    return results


def looks_like_interesting_literal(s: str) -> bool:
    low = s.strip().lower()
    if low in STOP_LITERALS:
        return False
    if s.count(" ") >= 3:
        return False
    if low.startswith(("http://", "https://")):
        return False
    if any(ch in s for ch in ("\\", "^", "$", "[", "(", ".*", "/", ":", "_", "-", "%", "{", "}", ".", "=")):
        return True
    if len(s) >= 8 and (s.isupper() or (any(c.isupper() for c in s) and any(c.islower() for c in s))):
        return True
    return False


def lead_duplicate_literals(
    repo: Path, head: str, diff_hunks: dict[str, tuple[list[str], list[str]]]
) -> list[str]:
    """Lead 3: New literals/regexes/constants already duplicated elsewhere in repo (1.4)."""
    candidates: dict[str, str] = {}
    for path, (added, removed) in diff_hunks.items():
        if not is_prod_code(path):
            continue
        ext = Path(path).suffix.lower()
        removed_blob = "\n".join(removed)
        for line in added:
            if COMMENT_PREFIX_RE.match(line) or IMPORT_LINE_RE.match(line):
                continue
            for lit in extract_string_literals(line, ext):
                if lit in candidates or lit in removed_blob:
                    continue
                if looks_like_interesting_literal(lit):
                    candidates[lit] = path
                if len(candidates) >= 40:
                    break

    hits: list[tuple[int, str, str, list[str]]] = []
    for lit, src_file in candidates.items():
        out = git(repo, "grep", "-F", "-l", "--", lit, head)
        if not out:
            continue
        other_prod = []
        for raw_line in out.splitlines():
            _, _, fpath = raw_line.partition(":")
            if not fpath or fpath == src_file:
                continue
            if is_prod_code(fpath):
                other_prod.append(fpath)
        if 1 <= len(other_prod) <= MAX_DUP_OTHER_FILES:
            hits.append((len(other_prod), lit, src_file, sorted(other_prod)))

    hits.sort(key=lambda x: (-x[0], x[2], x[1]))
    lines = []
    for cnt, lit, src_file, others in hits[:MAX_DUP_LITERAL_ROWS]:
        shown = ", ".join(f"`{p}`" for p in others[:3])
        if len(others) > 3:
            shown += f" (+{len(others) - 3} more)"
        lines.append(f"- `{lit!r}` added in `{src_file}` also appears in {shown}")
    return lines


PY_IMPORT_RE = re.compile(r"^\s*(?:from\s+([.\w]+)\s+import|import\s+([\w.]+))")
JS_IMPORT_RE = re.compile(r"""(?:from\s+|import\s+|require\s*\(\s*)["']([^"']+)["']""")
GO_IMPORT_RE = re.compile(r"""^\s*(?:import\s+)?(?:[\w.]+\s+)?"([^"]+)"\s*$""")
RS_USE_RE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:use|extern\s+crate)\s+([A-Za-z0-9_:]+)")


def extract_imports(path: str, lines: list[str]) -> set[str]:
    ext = Path(path).suffix.lower()
    found: set[str] = set()
    for ln in lines:
        if ext == ".py":
            m = PY_IMPORT_RE.match(ln)
            if m:
                found.add(m.group(1) or m.group(2))
        elif ext in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"):
            if "import" in ln or "require" in ln or "export" in ln:
                for m in JS_IMPORT_RE.finditer(ln):
                    found.add(m.group(1))
        elif ext == ".go":
            m = GO_IMPORT_RE.match(ln)
            if m and ("/" in m.group(1) or (m.group(1).isalpha() and ln.lstrip().startswith(("import", "\t", " ")))):
                found.add(m.group(1))
        elif ext == ".rs":
            m = RS_USE_RE.match(ln)
            if m:
                mod = m.group(1).rstrip(":")
                parts = [p for p in mod.split("::") if p]
                found.add("::".join(parts[:2]) if len(parts) >= 2 else mod)
    return found


def lead_new_imports(
    repo: Path, base: str, diff_hunks: dict[str, tuple[list[str], list[str]]]
) -> list[str]:
    """Lead 4: New import/dependency edges added by the diff (3.1)."""
    rows: list[str] = []
    for path, (added, removed) in sorted(diff_hunks.items()):
        if not is_prod_code(path):
            continue
        added_imp = extract_imports(path, added)
        if not added_imp:
            continue
        removed_imp = extract_imports(path, removed)
        base_content = git(repo, "show", f"{base}:{path}")
        base_imp = extract_imports(path, base_content.splitlines()) if base_content else set()
        new_edges = sorted(added_imp - removed_imp - base_imp)
        if new_edges:
            joined = ", ".join(f"`{e}`" for e in new_edges[:6])
            if len(new_edges) > 6:
                joined += f" (+{len(new_edges) - 6} more)"
            rows.append(f"- `{path}` -> {joined}")
    return rows[:MAX_IMPORT_FILES]


ABSTRACTION_PATTERNS = {
    ".py": [
        (re.compile(r"^\s*class\s+([A-Z][A-Za-z0-9_]*)\s*(?:\(([^)]*)\))?\s*:"), "class"),
    ],
    ".ts": [
        (re.compile(r"^\s*(?:export\s+)?interface\s+([A-Z][A-Za-z0-9_]*)"), "interface"),
        (re.compile(r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+([A-Z][A-Za-z0-9_]*)"), "class"),
        (re.compile(r"^\s*(?:export\s+)?type\s+([A-Z][A-Za-z0-9_]*)\s*="), "type"),
    ],
    ".tsx": [
        (re.compile(r"^\s*(?:export\s+)?interface\s+([A-Z][A-Za-z0-9_]*)"), "interface"),
        (re.compile(r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+([A-Z][A-Za-z0-9_]*)"), "class"),
    ],
    ".js": [
        (re.compile(r"^\s*(?:export\s+)?class\s+([A-Z][A-Za-z0-9_]*)"), "class"),
    ],
    ".go": [
        (re.compile(r"^\s*type\s+([A-Za-z][A-Za-z0-9_]*)\s+interface\b"), "interface"),
        (re.compile(r"^\s*type\s+([A-Za-z][A-Za-z0-9_]*)\s+struct\b"), "struct"),
    ],
    ".rs": [
        (re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?trait\s+([A-Z][A-Za-z0-9_]*)"), "trait"),
        (re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?struct\s+([A-Z][A-Za-z0-9_]*)"), "struct"),
        (re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?enum\s+([A-Z][A-Za-z0-9_]*)"), "enum"),
    ],
}


def lead_new_abstractions(
    repo: Path, base: str, head: str, diff_hunks: dict[str, tuple[list[str], list[str]]]
) -> list[str]:
    """Lead 5: Implementation & call-site counts for newly added abstractions (3.2)."""
    new_symbols: list[tuple[str, str, str]] = []
    seen_names: set[str] = set()

    for path, (added, removed) in sorted(diff_hunks.items()):
        if not is_prod_code(path):
            continue
        ext = Path(path).suffix.lower()
        pats = ABSTRACTION_PATTERNS.get(ext, [])
        if not pats:
            continue
        removed_blob = "\n".join(removed)
        base_blob = git(repo, "show", f"{base}:{path}")
        for ln in added:
            for pat, kind in pats:
                m = pat.match(ln)
                if not m:
                    continue
                name = m.group(1)
                if name in seen_names or len(name) < 3:
                    continue
                if re.search(rf"\b{re.escape(name)}\b", removed_blob) or re.search(rf"\b{re.escape(name)}\b", base_blob):
                    continue
                seen_names.add(name)
                new_symbols.append((name, kind, path))

    rows: list[tuple[int, str]] = []
    for name, kind, def_path in new_symbols[:MAX_ABSTRACTION_ROWS * 2]:
        out = git(repo, "grep", "-w", "-n", "--", name, head)
        prod_refs = 0
        prod_other_files: set[str] = set()
        test_refs = 0
        impl_hits = 0
        impl_re = re.compile(
            rf"(class\s+\w+\s*\([^)]*\b{re.escape(name)}\b|implements\s+[^{{]*\b{re.escape(name)}\b"
            rf"|extends\s+[^{{]*\b{re.escape(name)}\b|impl(?:<[^>]*>)?\s+{re.escape(name)}\s+for\b)"
        )
        def_re = re.compile(
            rf"\b(?:class|interface|trait|struct|enum|type)\s+{re.escape(name)}\b"
        )
        for raw_ln in out.splitlines():
            parts = raw_ln.split(":", 3)
            if len(parts) < 4:
                continue
            _, fpath, _, text = parts
            if is_skip_file(fpath):
                continue
            if fpath == def_path and def_re.search(text):
                continue
            if is_test_path(fpath):
                test_refs += 1
            else:
                prod_refs += 1
                if fpath != def_path:
                    prod_other_files.add(fpath)
                if impl_re.search(text):
                    impl_hits += 1

        detail = f"{prod_refs} prod ref(s) across {len(prod_other_files)} other file(s), {test_refs} test ref(s)"
        if kind in ("interface", "trait", "class") and impl_hits > 0:
            detail += f", {impl_hits} impl/subclass(es)"
        flag = " — single/zero prod consumer" if prod_refs <= 1 else ""
        rows.append((prod_refs, f"- new {kind} `{name}` in `{def_path}`: {detail}{flag}"))

    rows.sort(key=lambda x: (x[0], x[1]))
    return [line for _, line in rows[:MAX_ABSTRACTION_ROWS]]


def generate_leads(repo: Path, base: str, head: str) -> str:
    touched = changed_files(repo, base, head)
    if not touched:
        return "## Deterministic Leads\n\nNo changed files between base and head.\n"
    existing_at_head = tracked_files_at(repo, head)
    diff_hunks = parse_diff_hunks(repo, base, head)

    cochange_lines, hotspot_lines = lead_cochange_and_hotspots(
        repo, base, head, touched, existing_at_head
    )
    dup_lines = lead_duplicate_literals(repo, head, diff_hunks)
    import_lines = lead_new_imports(repo, base, diff_hunks)
    abs_lines = lead_new_abstractions(repo, base, head, diff_hunks)

    sections = [
        ("Missing co-change partners (git history)", cochange_lines),
        ("Recent fix hotspots (touched files)", hotspot_lines),
        ("New literals/regexes already in other files", dup_lines),
        ("New import edges", import_lines),
        ("New abstractions: implementations & call sites", abs_lines),
    ]

    out = ["## Deterministic Leads", ""]
    any_found = False
    for heading, lines in sections:
        if lines:
            any_found = True
            out.append(f"**{heading}:**")
            out.extend(lines)
            out.append("")
    if not any_found:
        out.append("None triggered by deterministic checks.")
        out.append("")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print("Usage: leads.py <repo_path> <base_sha> <head_sha>", file=sys.stderr)
        return 2
    repo = Path(argv[1]).resolve()
    base, head = argv[2], argv[3]
    print(generate_leads(repo, base, head), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
