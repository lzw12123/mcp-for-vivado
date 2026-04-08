from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

from .models import DetectedToolchain, SupportedPlatform, normalize_path

_MIN_SUPPORTED_VERSION = (2018, 3)
_VERSION_RE = re.compile(r"^(?P<year>\d{4})\.(?P<minor>\d+)$")


def parse_version(version: str) -> tuple[int, int]:
    match = _VERSION_RE.match(version.strip())
    if not match:
        msg = f"Invalid Vivado version: {version}"
        raise ValueError(msg)
    return int(match.group("year")), int(match.group("minor"))


def is_supported_version(version: str) -> bool:
    return parse_version(version) >= _MIN_SUPPORTED_VERSION


def make_toolchain_id(version: str) -> str:
    year, minor = parse_version(version)
    return f"vivado_{year}_{minor}"


def detect_platform(platform_name: str | None = None) -> SupportedPlatform:
    normalized = (platform_name or sys.platform).lower()
    if normalized.startswith("win"):
        return SupportedPlatform.WINDOWS
    return SupportedPlatform.UBUNTU


class VivadoToolchainDiscovery:
    def __init__(self, env: dict[str, str] | None = None) -> None:
        self.env = env or dict(os.environ)

    def discover(
        self,
        search_paths: list[str] | None = None,
        platform_name: str | None = None,
    ) -> list[DetectedToolchain]:
        platform = detect_platform(platform_name)
        roots = self._candidate_roots(platform, search_paths or [])
        candidates: dict[str, DetectedToolchain] = {}

        for root in roots:
            for candidate in self._discover_from_hint(Path(root), platform):
                candidates[candidate.toolchain_id] = candidate

        return sorted(
            candidates.values(),
            key=lambda item: (parse_version(item.version), item.install_path),
            reverse=True,
        )

    def default_search_roots(self, platform_name: str | None = None) -> list[str]:
        platform = detect_platform(platform_name)
        return [normalize_path(path) for path in self._default_roots(platform)]

    def _candidate_roots(self, platform: SupportedPlatform, search_paths: list[str]) -> list[str]:
        roots: list[str] = []
        seen: set[str] = set()

        def add(path: str | None) -> None:
            if not path:
                return
            normalized = normalize_path(path)
            if normalized in seen:
                return
            seen.add(normalized)
            roots.append(normalized)

        for path in search_paths:
            add(path)
        for env_name in ("XILINX_VIVADO", "VIVADO_HOME"):
            add(self.env.get(env_name))
        for path in self._default_roots(platform):
            add(path)

        which_name = "vivado.bat" if platform is SupportedPlatform.WINDOWS else "vivado"
        resolved = shutil.which(which_name, path=self.env.get("PATH"))
        if resolved:
            add(str(Path(resolved).resolve(strict=False).parent.parent))

        return roots

    def _default_roots(self, platform: SupportedPlatform) -> list[str]:
        if platform is SupportedPlatform.WINDOWS:
            return [
                "C:/Xilinx/Vivado",
                "C:/Program Files/Xilinx/Vivado",
                "D:/Xilinx/Vivado",
            ]
        return [
            "/tools/Xilinx/Vivado",
            "/opt/Xilinx/Vivado",
            str(Path.home() / "Xilinx" / "Vivado"),
        ]

    def _discover_from_hint(
        self,
        hint: Path,
        platform: SupportedPlatform,
    ) -> list[DetectedToolchain]:
        if not hint.exists():
            return []

        if hint.is_file():
            return self._candidate_from_executable(hint, platform)

        executable_name = "vivado.bat" if platform is SupportedPlatform.WINDOWS else "vivado"
        if hint.name.lower() == "bin":
            bin_executable = hint / executable_name
            if bin_executable.exists():
                candidate = self._make_candidate(hint.parent, platform)
                return [candidate] if candidate else []

        direct_executable = hint / "bin" / executable_name
        if direct_executable.exists():
            candidate = self._make_candidate(hint, platform)
            return [candidate] if candidate else []

        candidates: list[DetectedToolchain] = []
        for child in hint.iterdir():
            if not child.is_dir():
                continue
            candidate = self._make_candidate(child, platform)
            if candidate:
                candidates.append(candidate)
        return candidates

    def _candidate_from_executable(
        self,
        executable_path: Path,
        platform: SupportedPlatform,
    ) -> list[DetectedToolchain]:
        install_path = executable_path.parent.parent
        candidate = self._make_candidate(install_path, platform)
        return [candidate] if candidate else []

    def _make_candidate(
        self,
        install_path: Path,
        platform: SupportedPlatform,
    ) -> DetectedToolchain | None:
        executable_name = "vivado.bat" if platform is SupportedPlatform.WINDOWS else "vivado"
        executable_path = install_path / "bin" / executable_name
        if not executable_path.exists():
            return None

        try:
            version = self._extract_version(install_path)
        except ValueError:
            return None
        if not is_supported_version(version):
            return None

        return DetectedToolchain(
            toolchain_id=make_toolchain_id(version),
            tool_name="Vivado",
            version=version,
            install_path=normalize_path(install_path),
            executable_path=normalize_path(executable_path),
            platform=platform,
            capabilities=["project", "sources", "constraints", "build", "reports"],
        )

    def _extract_version(self, install_path: Path) -> str:
        candidates = [install_path.name, install_path.parent.name]
        for candidate in candidates:
            if _VERSION_RE.match(candidate):
                return candidate
        msg = f"Unable to infer Vivado version from path: {install_path}"
        raise ValueError(msg)
