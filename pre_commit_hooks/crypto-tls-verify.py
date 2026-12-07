#!/usr/bin/env python3
"""Flag explicit Python TLS verification bypasses. No source excerpts or network."""
import ast
from pathlib import Path
import sys


def bypass_lines(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for keyword in node.keywords:
                if keyword.arg in {"verify", "verify_ssl", "ssl"} and (
                    isinstance(keyword.value, ast.Constant) and keyword.value.value is False
                ):
                    yield node.lineno
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
            if node.value.value is False and any(
                isinstance(target, ast.Attribute) and target.attr == "check_hostname"
                for target in node.targets
            ):
                yield node.lineno


def main(paths):
    failed = False
    for name in paths:
        path = Path(name)
        try:
            if path.is_symlink() or path.stat().st_size > 2 * 1024 * 1024:
                raise ValueError("unreviewable source")
            lines = sorted(set(bypass_lines(ast.parse(path.read_bytes()))))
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
