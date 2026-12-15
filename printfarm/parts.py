"""Bill of materials of the product of the product cell."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Part:
    pos: int
    name: str
    duration: int        # print minutes per piece
    filament_weight: int  # grams per piece
    lotsize: int


PARTS = [
    Part(1, "Housing", 771, 9, 1),
    Part(2, "Plastic shaft", 156, 18, 12),
    Part(3, "Bearing insert 1", 85, 14, 12),
    Part(4, "Bearing insert 2", 81, 13, 12),
    Part(5, "Bearing insert 3", 78, 13, 12),
    Part(6, "Cover A", 42, 9, 6),
    Part(7, "Cover B", 42, 9, 6),
    Part(8, "Fitting ring 1", 20, 3, 12),
    Part(9, "Fitting ring 2", 16, 3, 12),
    Part(10, "Threaded ring", 21, 3, 12),
]

# share of the jobs per part (as in the original simulation)
PART_WEIGHTS = [0.6, 0.08, 0.16, 0.08, 0.16, 0.15, 0.15, 0.083, 0.04, 0.04]

COLORS = ["black", "silver", "grey", "blue", "red", "white"]

# other errors besides "Extruder blocked" and their relative weights
OTHER_ERRORS = ["Empty filament", "Power failure", "Connection interrupted", "Crash detected"]
OTHER_ERROR_WEIGHTS = [0.015, 0.0005, 0.045, 0.0035]

SCRAP_REASONS = ["material breakout", "support structure remains", "under-extrusion", "warpage"]
SCRAP_WEIGHTS = [0.015, 0.045, 0.015, 0.035]
