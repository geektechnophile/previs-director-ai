from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

EntityPrefix = Literal[
    "CHAR", "ANIM", "PLNT", "OBJ", "PROP", "VEH",
    "BLDG", "ROOM", "LOC", "ENV", "MACH", "INFRA",
]

# Rule A.3 & A.4 — Mandatory angles mapped by entity category
MANDATORY_ANGLES_BY_PREFIX: dict[str, list[str]] = {
    "CHAR": ["front", "back", "left", "right", "q34_fl", "q34_fr", "full_body", "detail"],
    "ANIM": ["front", "back", "left", "right", "top", "detail"],
    "PLNT": ["front", "back", "left", "right", "top", "detail"],
    "VEH": ["front", "back", "left", "right", "top", "q34_fl", "interior"],
    "OBJ": ["front", "back", "left", "right", "top", "bottom", "detail"],
    "PROP": ["front", "back", "left", "right", "top", "bottom", "detail"],
    "MACH": ["front", "back", "left", "right", "top", "detail", "interior"],
    "BLDG": ["front", "back", "left", "right", "top", "aerial", "q34_fl", "q34_fr", "q34_rl", "q34_rr"],
    "ROOM": ["wall_north", "wall_south", "wall_east", "wall_west", "ceiling", "floor", "layout"],
    "LOC": ["north", "south", "east", "west", "aerial", "ground_level"],
    "ENV": ["north", "south", "east", "west", "aerial", "ground_level"],
    "INFRA": ["end_a", "end_b", "left", "right", "top", "bottom", "detail"],
}

# Safe legacy prefix mapper (keeps existing runs compatible)
LEGACY_PREFIX_MAP: dict[str, str] = {
    "ENTI": "CHAR",
    "ENVI": "LOC",
    "PROP": "PROP",
}


class DimensionsSpec(BaseModel):
    height_cm: float | None = None
    width_cm: float | None = None
    depth_cm: float | None = None
    known: bool = False
    scale_anchor_id: str | None = None
    notes: str = ""


class MaterialSpec(BaseModel):
    part_name: str
    primary_material: str
    secondary_material: str | None = None
    base_color_hex: str | None = None
    roughness: str = "medium"
    reflectivity: str = "low"
    wear_state: str = "clean"


class ScaleRelationship(BaseModel):
    other_asset_id: str
    ratio_note: str


class SpatialLayout(BaseModel):
    floor_count: int | None = None
    north_orientation: str = "unspecified"
    walls: list[str] = Field(default_factory=list)
    entrances_exits: list[str] = Field(default_factory=list)
    windows: list[str] = Field(default_factory=list)
    connected_loc_ids: list[str] = Field(default_factory=list)


class MasterSheetValidation(BaseModel):
    evidence: bool = False
    dimensional: bool = False
    multi_view: bool = False
    geometry: bool = False
    physics: bool = False

    @property
    def all_passed(self) -> bool:
        return all([self.evidence, self.dimensional, self.multi_view, self.geometry, self.physics])


class GovernedAssetRecord(BaseModel):
    asset_id: str
    prefix: EntityPrefix
    name: str
    description: str
    source_excerpt: str = ""
    dimensions: DimensionsSpec = Field(default_factory=DimensionsSpec)
    materials: list[MaterialSpec] = Field(default_factory=list)
    scale_relationships: list[ScaleRelationship] = Field(default_factory=list)
    spatial_layout: SpatialLayout | None = None
    articulated_states: list[str] = Field(default_factory=list)

    # Dual Master Sheet Authority (Rule A.1)
    angles_rendered: dict[str, str] = Field(default_factory=dict)  # angle -> PNG path/URI
    page_1_sheet_uri: str | None = None  # Orthographic turnaround sheet
    page_2_sheet_uri: str | None = None  # Perspective, 3/4, close-up & states sheet
    validation: MasterSheetValidation = Field(default_factory=MasterSheetValidation)
    status: Literal["incomplete", "draft", "approved", "flagged"] = "incomplete"


def normalize_asset_prefix(raw_id_or_prefix: str) -> str:
    prefix = raw_id_or_prefix.split("_")[0].upper()
    return LEGACY_PREFIX_MAP.get(prefix, prefix)


def get_required_angles(asset_id_or_prefix: str) -> list[str]:
    prefix = normalize_asset_prefix(asset_id_or_prefix)
    return MANDATORY_ANGLES_BY_PREFIX.get(prefix, MANDATORY_ANGLES_BY_PREFIX["OBJ"])
