from dataclasses import dataclass, field
import os

@dataclass
class Adapters:
    osm: object
    places: object
    worldpop: object
    mode: str = "live"          # live | replay

def get_adapters(mode=None, disable=()):
    mode = (mode or os.environ.get("SOURCES", "live")).lower()
    if mode == "replay":
        from .replay import ReplayOsm, ReplayPlaces, ReplayWorldPop
        return Adapters(ReplayOsm(), ReplayPlaces(zero="zero" in disable), ReplayWorldPop(), "replay")
    from .osm_mcp import OsmMcp
    from .places import GooglePlaces
    from .worldpop import WorldPop
    return Adapters(OsmMcp(), GooglePlaces(), WorldPop(), "live")
