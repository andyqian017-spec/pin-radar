"""The workflow files must be valid YAML; one bad line stops the whole radar."""
from pathlib import Path
import unittest

try:
    import yaml
except ImportError:
    raise unittest.SkipTest('needs pyyaml')

ROOT = Path(__file__).resolve().parents[2]


class WorkflowTests(unittest.TestCase):
    def test_valid(self):
        for path in (ROOT / '.github/workflows').glob('*.yml'):
            self.assertIn('jobs', yaml.safe_load(path.read_text()), path.name)


if __name__ == '__main__':
    unittest.main()
