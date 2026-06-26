from __future__ import annotations

import importlib
import pkgutil
import sys
from pathlib import Path

from hatchling.metadata.plugin.interface import MetadataHookInterface
from hatchling.plugin import hookimpl

from climplicit.core import REGISTRY


@hookimpl
def hatch_register_metadata_hook():
    return ClimlicitMetadataHook


class ClimlicitMetadataHook(MetadataHookInterface):
    PLUGIN_NAME = "climplicit"

    def update(self, metadata: dict) -> None:
        where = Path(self.config.get("where", self.root)).resolve()
        sys.path.insert(0, str(where.parent))
        sys.path.insert(0, str(where))

        for info in pkgutil.walk_packages(path=[str(where)], onerror=lambda _: None):
            try:
                importlib.import_module(info.name)
            except Exception:
                pass

        if REGISTRY:
            metadata["scripts"] = {
                name: entry["entry_point"] for name, entry in REGISTRY.items()
            }
