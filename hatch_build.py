"""Leave `.gitignore` out of the source archive: hatchling forces it in."""

from typing import Any

# hatchling is only installed while it builds
from hatchling.builders.hooks.plugin import interface  # ty: ignore[import-not-found]


class SdistHook(interface.BuildHookInterface):
    """Drop `.gitignore` from the files hatchling forces into the archive."""

    def initialize(self, version: str, build_data: dict[str, Any]) -> None:
        """Remove it before the files are collected."""
        forced = build_data["force_include"]
        build_data["force_include"] = {
            path: name for path, name in forced.items() if name != ".gitignore"
        }
