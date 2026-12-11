#!/usr/bin/env python3
"""Flag explicit Python TLS verification bypasses without source excerpts."""

import ast
from pathlib import Path
import sys


def bypass_lines(tree):
    """Yield the lines of explicit TLS verification bypass candidates."""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for keyword in node.keywords:
                literal_false = isinstance(keyword.value, ast.Constant)
                literal_false = literal_false and keyword.value.value is False
                if keyword.arg in {"verify", "verify_ssl", "ssl"} and literal_false:
                    yield node.lineno
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            for target in node.targets:
                is_hostname = isinstance(target, ast.Attribute)
                is_hostname = is_hostname and target.attr == "check_hostname"
                if node.value.value is False and is_hostname:
                    yield node.lineno
                    break


def main(paths):
    """Return nonzero when source requires review; never execute Python source."""
    failed = False
    # pre-commit lance le hook depuis la racine du dépôt : tout chemin hors de
    # cette racine (../, absolu, lien) est refusé avant lecture.
    root = Path.cwd().resolve()
    for name in paths:
        path = Path(name)
        try:
            resolved = path.resolve()
            if not resolved.is_relative_to(root) or path.is_symlink():
                raise ValueError("path outside repository")
            if resolved.stat().st_size > 2 * 1024 * 1024:
                raise ValueError("unreviewable source")
            lines = sorted(set(bypass_lines(ast.parse(resolved.read_bytes()))))
        except (OSError, SyntaxError, ValueError):
            print(f"{path}: CRYPTO_REVIEW_REQUIRED")
            failed = True
            continue
        for line in lines:
            print(f"{path}:{line}: TLS_VERIFICATION_BYPASS_REVIEW")
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
