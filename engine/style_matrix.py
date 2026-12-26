"""Declarative style recipes for the general production pipeline.

Client profiles decide which atoms are allowed. This module only enumerates,
scores, and samples reusable production recipes.
"""
from __future__ import annotations

import hashlib
import itertools
import random
from dataclasses import dataclass
from typing import Any, Mapping, Sequence


DEFAULT_MATRIX: dict[str, tuple[str, ...]] = {
    "layout": ("full_visual", "split_main_bottom3", "half_sku"),
    "text_style": ("yellow_bold", "white_stroke", "black_pill", "gradient_band"),
    "rhythm": ("open_long", "even", "cta_hold"),
    "transition": ("fade", "smoothleft", "cut"),
    "audio": ("profile_music", "bgm_neutral"),
}

RHYTHM_WEIGHTS: dict[str, tuple[float, ...]] = {
    "open_long": (1.65, 1.0, 0.9, 1.0, 1.05),
    "even": (1.0, 1.0, 1.0, 1.0, 1.0),
    "cta_hold": (1.15, 0.9, 0.9, 1.0, 1.5),
}


@dataclass(frozen=True)
class StyleRecipe:
    layout: str
    text_style: str
    rhythm: str
    transition: str
    audio: str
    score: float
    recipe_id: str

    def to_mapping(self) -> dict[str, Any]:
        return {
            "recipe_id": self.recipe_id,
            "layout": self.layout,
            "text_style": self.text_style,
            "rhythm": self.rhythm,
            "transition": self.transition,
            "audio": self.audio,
            "score": round(self.score, 3),
            "rhythm_weights": list(RHYTHM_WEIGHTS[self.rhythm]),
        }


def _values(planning: Mapping[str, Any], key: str) -> tuple[str, ...]:
    matrix = planning.get("style_matrix") or {}
    values = matrix.get(key) or DEFAULT_MATRIX[key]
    normalized = tuple(dict.fromkeys(str(value) for value in values if str(value).strip()))
    if not normalized:
        raise ValueError(f"style matrix dimension is empty: {key}")
    unknown = set(normalized) - set(DEFAULT_MATRIX[key])
    if unknown:
        raise ValueError(f"style matrix {key} contains unsupported atoms: {sorted(unknown)}")
    return normalized


def _score(parts: tuple[str, str, str, str, str], scene_count: int) -> float:
    layout, text_style, rhythm, transition, audio = parts
    score = 1.0
    if scene_count < 3 and layout == "split_main_bottom3":
        score -= 0.45
    if layout == "split_main_bottom3" and rhythm == "open_long":
        score += 0.18
    if layout == "half_sku" and rhythm == "cta_hold":
        score += 0.08
    if text_style == "gradient_band" and layout == "split_main_bottom3":
        score -= 0.12
    if transition == "cut" and rhythm == "even":
        score += 0.08
    if transition == "smoothleft" and scene_count < 3:
        score -= 0.2
    if audio == "profile_music":
        score += 0.05
    return round(max(0.0, score), 3)


def enumerate_style_recipes(planning: Mapping[str, Any] | None, *, scene_count: int) -> list[StyleRecipe]:
    planning = planning or {}
    dimensions = [_values(planning, key) for key in DEFAULT_MATRIX]
    recipes: list[StyleRecipe] = []
    for parts in itertools.product(*dimensions):
        score = _score(parts, scene_count)
        if score < float(planning.get("minimum_style_score", 0.65)):
            continue
        identity = "|".join(parts)
        recipe_id = "SR-" + hashlib.sha1(identity.encode("utf-8")).hexdigest()[:8].upper()
        recipes.append(StyleRecipe(*parts, score=score, recipe_id=recipe_id))
    if not recipes:
        raise ValueError("style matrix produced no eligible recipes")
    return recipes


def select_style_recipes(planning: Mapping[str, Any] | None, *, count: int, scene_count: int, seed: int | None = None) -> list[StyleRecipe]:
    if count < 1:
        raise ValueError("style recipe count must be positive")
    recipes = enumerate_style_recipes(planning, scene_count=scene_count)
    rng = random.Random(seed)
    grouped: dict[float, list[StyleRecipe]] = {}
    for recipe in recipes:
        grouped.setdefault(recipe.score, []).append(recipe)
    ordered: list[StyleRecipe] = []
    for score in sorted(grouped, reverse=True):
        bucket = grouped[score]
        rng.shuffle(bucket)
        ordered.extend(bucket)
    if count <= len(ordered):
        return ordered[:count]
    return [ordered[index % len(ordered)] for index in range(count)]


def layout_for_scene(recipe: Mapping[str, Any], *, scene_index: int, scene_count: int, phase: str) -> str | None:
    if phase == "cta":
        return None
    layout = str(recipe.get("layout", "full_visual"))
    if layout == "split_main_bottom3":
        return layout if scene_index == 0 and scene_count >= 3 else None
    if layout == "half_sku":
        middle_index = max(1, scene_count // 2)
        return layout if scene_index == middle_index else None
    return None


def rhythm_weights(recipe: Mapping[str, Any], scene_count: int) -> list[float]:
    rhythm = str(recipe.get("rhythm", "even"))
    base: Sequence[float] = recipe.get("rhythm_weights") or RHYTHM_WEIGHTS.get(rhythm, RHYTHM_WEIGHTS["even"])
    values = [float(value) for value in base[:scene_count]]
    values.extend([1.0] * (scene_count - len(values)))
    return values
