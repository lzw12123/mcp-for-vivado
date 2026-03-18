from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from .models import ProjectSummary, normalize_path

_RTL_SUFFIXES = {".v", ".vh", ".sv", ".svh", ".vhd", ".vhdl", ".xci"}
_CONSTRAINT_SUFFIXES = {".xdc", ".sdc"}


def _resolve_project_file(project_dir: Path, raw_path: str) -> str:
    normalized = raw_path.replace("$PPRDIR", str(project_dir)).replace("\\", "/")
    return normalize_path(normalized)


class VivadoProjectFileParser:
    def get_summary(self, project_path: str) -> ProjectSummary:
        path = Path(project_path)
        if not path.exists():
            msg = f"Project file does not exist: {project_path}"
            raise FileNotFoundError(msg)

        tree = ET.parse(path)
        root = tree.getroot()
        project_dir = path.parent
        part = self._find_option(root, {"part", "partname"})
        board = self._find_option(root, {"boardpart", "board"})
        top = self._find_option(root, {"topmodule", "top", "top_name"})
        sources, constraints = self._collect_files(root, project_dir)
        return ProjectSummary(
            project_path=normalize_path(path),
            project_dir=normalize_path(project_dir),
            project_name=path.stem,
            part=part,
            board=board,
            top=top,
            sources=sources,
            constraints=constraints,
        )

    def list_sources(self, project_path: str) -> list[str]:
        return self.get_summary(project_path).sources

    def list_constraints(self, project_path: str) -> list[str]:
        return self.get_summary(project_path).constraints

    def _find_option(self, root: ET.Element, names: set[str]) -> str | None:
        for element in root.iter():
            option_name = (element.attrib.get("Name") or element.attrib.get("name") or "").lower()
            if option_name not in names:
                continue
            for key in ("Val", "val", "Value", "value"):
                if key in element.attrib:
                    return element.attrib[key]
            if element.text and element.text.strip():
                return element.text.strip()
        return None

    def _collect_files(self, root: ET.Element, project_dir: Path) -> tuple[list[str], list[str]]:
        sources: list[str] = []
        constraints: list[str] = []

        for fileset in root.iter():
            fileset_name = (fileset.attrib.get("Name") or fileset.attrib.get("name") or "").lower()
            if not fileset_name.startswith(("sources", "constrs")):
                continue

            for file_element in fileset.iter():
                raw_path = file_element.attrib.get("Path") or file_element.attrib.get("path")
                if not raw_path:
                    continue
                resolved = _resolve_project_file(project_dir, raw_path)
                suffix = Path(resolved).suffix.lower()
                if fileset_name.startswith("constrs") or suffix in _CONSTRAINT_SUFFIXES:
                    constraints.append(resolved)
                elif suffix in _RTL_SUFFIXES:
                    sources.append(resolved)

        return sorted(set(sources)), sorted(set(constraints))
