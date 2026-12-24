import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lookup_layout import layout_settings, valid_grid, weights


class LookupLayoutTests(unittest.TestCase):
    def test_only_split_layouts_can_override_the_live_catalog(self):
        choices = {'0': 'Main', '1': 'CH', '2': 'Study'}
        for grid, visible in [([[0]], {}), ([[1]], {}), ([[0,1]], {'0':'Main','1':'CH'}),
                              ([[1,0],[1,2]], choices)]:
            layout = layout_settings({'lookup_grid':grid, 'lookup_pane_groups':choices})
            self.assertEqual(layout['lookup_pane_groups'], visible)

    def test_legacy_split_and_ratio_migrate(self):
        value = layout_settings({'lookup_split': True, 'lookup_ratio': .35})
        self.assertEqual(value['lookup_grid'], [[0, 1]])
        self.assertEqual(value['lookup_column_weights'], [.35, .65])
        self.assertEqual(layout_settings({})['lookup_grid'], [[0]])

    def test_rectangular_grid_keeps_stable_ids(self):
        grid = [[0, 1, 4], [2, 3, 5]]
        self.assertTrue(valid_grid(grid))
        self.assertEqual(layout_settings({'lookup_grid': grid})['lookup_grid'], grid)

    def test_spanning_panes_and_empty_slots(self):
        grid = [[0, 1], [0, 2]]
        self.assertTrue(valid_grid(grid))
        self.assertTrue(valid_grid([[-1, 1], [-1, 2]]))
        self.assertFalse(valid_grid([[0, 0], [0, 1]]))
        value = layout_settings({'lookup_grid': grid, 'lookup_pane_views': {'0': 'capture'}})
        self.assertEqual(value['lookup_grid'], grid)
        self.assertEqual(value['lookup_pane_views'], {'0': 'capture'})

    def test_duplicate_views_prefer_nearer_rows_and_keep_dictionary_queries(self):
        value = layout_settings({'lookup_grid': [[0, 1, 2], [3, 4, 5]],
                                 'lookup_pane_views': {'1': 'capture', '3': 'capture', '5': 'capture'},
                                 'lookup_slot_views': {'1x2': 'capture', '2x1': 'capture', '2x3': 'capture'},
                                 'lookup_slot_queries': {'1x2': '先生', '2x3': '先制'}})
        self.assertEqual(value['lookup_pane_views'], {'3': 'capture'})
        self.assertEqual(value['lookup_slot_views'], {'2x1': 'capture'})
        self.assertEqual(value['lookup_slot_queries'], {'1x2': '先生', '2x3': '先制'})

    def test_primary_pane_can_move_with_its_saved_view(self):
        grid = [[3, 1], [2, 0]]
        value = layout_settings({'lookup_grid': grid, 'lookup_pane_views': {'0': 'stats'}})
        self.assertEqual(value['lookup_grid'], grid)
        self.assertEqual(value['lookup_pane_views'], {'0': 'stats'})

    def test_large_grid_is_not_artificially_capped(self):
        grid = [list(range(row * 11, (row + 1) * 11)) for row in range(11)]
        self.assertTrue(valid_grid(grid))
        self.assertEqual(len(layout_settings({'lookup_grid': grid})['lookup_grid']), 11)

    def test_closing_panes_preserves_empty_slots(self):
        grid = [[None, 4, None], [None, None, None]]
        self.assertTrue(valid_grid(grid))
        self.assertEqual(layout_settings({'lookup_grid': grid})['lookup_grid'], grid)
        self.assertTrue(layout_settings({'lookup_grid': grid})['lookup_split'])
        self.assertTrue(valid_grid([[None, None]]))

    def test_old_collapsed_grid_migrates_to_remembered_views(self):
        grid = [[2, None], [0, 1]]
        value = layout_settings({'lookup_grid': grid, 'lookup_pane_views': {'2': 'capture', '0': 'stats'},
                                 'lookup_slot_views': {'3x1': 'settings', '1x0': 'stats', '2x2': 'translation'},
                                 'lookup_column_weights': [.25, .75], 'lookup_collapsed': True})
        self.assertFalse(value['lookup_split'])
        self.assertEqual(value['lookup_grid'], [[0]])
        self.assertEqual(value['lookup_column_weights'], [1])
        self.assertEqual(value['lookup_pane_views'], {'0': 'capture'})
        self.assertEqual(value['lookup_slot_views'], {'1x1': 'capture', '2x1': 'stats', '3x1': 'settings'})

    def test_invalid_or_duplicate_cells_are_rejected(self):
        for value in ([], [[-1]], [[0, 0]], [[0, 1], [2]], [[0, '1']], [[False]]):
            self.assertFalse(valid_grid(value), value)

    def test_invalid_weights_fall_back_without_nan(self):
        self.assertEqual(weights([float('nan'), 1], 2), [.5, .5])
        self.assertEqual(weights([0, 1], 2), [.5, .5])
        self.assertEqual(weights([1, 3], 2), [.25, .75])
