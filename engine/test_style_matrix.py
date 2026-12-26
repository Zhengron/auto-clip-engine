from __future__ import annotations

import unittest

from style_matrix import enumerate_style_recipes, layout_for_scene, rhythm_weights, select_style_recipes


class StyleMatrixTests(unittest.TestCase):
    def test_default_matrix_is_cartesian_and_stable(self):
        recipes = enumerate_style_recipes({}, scene_count=4)
        self.assertEqual(216, len(recipes))
        self.assertEqual(len(recipes), len({recipe.recipe_id for recipe in recipes}))

    def test_seeded_selection_is_reproducible_and_diverse(self):
        first = select_style_recipes({}, count=5, scene_count=4, seed=42)
        second = select_style_recipes({}, count=5, scene_count=4, seed=42)
        self.assertEqual([item.recipe_id for item in first], [item.recipe_id for item in second])
        self.assertEqual(5, len({item.recipe_id for item in first}))

    def test_profile_restricts_dimensions(self):
        planning = {"style_matrix": {
            "layout": ["full_visual"], "text_style": ["white_stroke"],
            "rhythm": ["even"], "transition": ["cut"], "audio": ["bgm_neutral"],
        }}
        self.assertEqual(1, len(enumerate_style_recipes(planning, scene_count=3)))

    def test_cta_never_receives_multi_picture_layout(self):
        recipe = {"layout": "split_main_bottom3"}
        self.assertEqual("split_main_bottom3", layout_for_scene(recipe, scene_index=0, scene_count=4, phase="opening"))
        self.assertIsNone(layout_for_scene(recipe, scene_index=3, scene_count=4, phase="cta"))

    def test_invalid_atom_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unsupported atoms"):
            enumerate_style_recipes({"style_matrix": {"layout": ["unknown"]}}, scene_count=4)

    def test_empty_dimension_and_over_strict_score_fail(self):
        with self.assertRaisesRegex(ValueError, "dimension is empty"):
            enumerate_style_recipes({"style_matrix": {"layout": [""]}}, scene_count=4)
        with self.assertRaisesRegex(ValueError, "no eligible recipes"):
            enumerate_style_recipes({"minimum_style_score": 9}, scene_count=2)

    def test_small_scene_penalties_repeat_selection_and_layout_branches(self):
        recipes = enumerate_style_recipes({}, scene_count=2)
        self.assertTrue(recipes)
        repeated = select_style_recipes({"style_matrix": {
            "layout": ["full_visual"], "text_style": ["yellow_bold"], "rhythm": ["even"],
            "transition": ["cut"], "audio": ["bgm_neutral"],
        }}, count=3, scene_count=2, seed=1)
        self.assertEqual(3, len(repeated))
        self.assertEqual(1, len({item.recipe_id for item in repeated}))
        self.assertEqual("half_sku", layout_for_scene({"layout": "half_sku"}, scene_index=2, scene_count=4, phase="middle"))
        self.assertIsNone(layout_for_scene({"layout": "half_sku"}, scene_index=1, scene_count=4, phase="middle"))
        self.assertIsNone(layout_for_scene({}, scene_index=0, scene_count=4, phase="opening"))

    def test_invalid_count_and_rhythm_padding(self):
        with self.assertRaisesRegex(ValueError, "positive"):
            select_style_recipes({}, count=0, scene_count=4)
        self.assertEqual([2.0, 1.0, 1.0], rhythm_weights({"rhythm_weights": [2]}, 3))


if __name__ == "__main__":
    unittest.main(verbosity=2)
