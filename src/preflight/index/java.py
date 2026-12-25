"""Finds a Java 21 runtime for Pyserini."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterable
from pathlib import Path

HOMEBREW_JDK21 = Path("/opt/homebrew/opt/openjdk@21/libexec/openjdk.jdk/Contents/Home")


def _major_version(java_home: Path) -> int | None:
    java = java_home / "bin" / "java"
    if not java.exists():
        return None
    # `java -version` prints to stderr by convention.
    text = subprocess.run([java, "-version"], capture_output=True, text=True).stderr
    match = re.search(r'version "(\d+)', text)
    return int(match.group(1)) if match else None


def ensure_java21(extra_homes: Iterable[Path] = (HOMEBREW_JDK21,)) -> Path:
    """Point JAVA_HOME at Java 21 for this process only, before Pyserini starts the JVM.

    Set in code, not in the shell profile, because a machine may need another Java
    version for other projects. Pyserini fails obscurely on the wrong version.
    """
    current = os.environ.get("JAVA_HOME")
    for home in ([Path(current)] if current else []) + list(extra_homes):
        if _major_version(home) == 21:
            os.environ["JAVA_HOME"] = str(home)
            return home
    raise RuntimeError("Java 21 not found. Install it with: brew install openjdk@21")
