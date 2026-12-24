import pathlib
import sys
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "dot_config/herdr-app/mods/sheet-pane-prefix"))
import equalize  # noqa: E402


def pane(weight):
    return {"type": "block", "id": "p", "size": {"weight": weight}}


class EqualizeTest(unittest.TestCase):
    def test_repeated_splits_become_equal_widths(self):
        root = {"type": "row", "children": [pane(0.5), pane(0.25), pane(0.125), pane(0.125)]}
        equalize.equalize(root)
        self.assertEqual([c["size"]["weight"] for c in root["children"]], [0.25] * 4)

    def test_stacked_panes_count_as_one_column_and_keep_heights(self):
        stack = {"type": "column", "size": {"weight": 0.5}, "children": [pane(0.7), pane(0.3)]}
        nested = {"type": "row", "size": {"weight": 0.5}, "children": [pane(0.9), pane(0.1)]}
        root = {"type": "row", "children": [stack, nested]}
        equalize.equalize(root)
        self.assertEqual(stack["size"]["weight"], 1 / 3)
        self.assertEqual(nested["size"]["weight"], 2 / 3)
        self.assertEqual([c["size"]["weight"] for c in stack["children"]], [0.7, 0.3])
        self.assertEqual([c["size"]["weight"] for c in nested["children"]], [0.5, 0.5])


if __name__ == "__main__":
    unittest.main()
