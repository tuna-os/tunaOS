"""Prose a generator emits must match the prose already committed.

`README.md` is not hand-written: `.github/scripts/update-build-status.sh`
writes its build-status block, and automation commits the result on its own
schedule. So a pull request can change the README's prose without that prose
appearing anywhere in its diff, and the new wording lands days later in a
nightly refresh that nobody reviewed.

The fix is to keep the two in step: whoever edits the generator's sentence
applies the same sentence to the committed file, so the changed bytes are in
the diff where a reviewer can see them.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / ".github/scripts/update-build-status.sh"
README = ROOT / "README.md"

# The one paragraph of static prose the README generator emits. Everything else
# between the markers is a function of live CI state.
_ECHOED = re.compile(r'^\techo "(_Each cell reports.*_)"$', re.MULTILINE)


class TheReadmeParagraphMatchesItsGenerator(unittest.TestCase):
    def setUp(self):
        match = _ECHOED.search(GENERATOR.read_text())
        self.assertIsNotNone(
            match, f"{GENERATOR.name} no longer echoes a '_Each cell reports…_' "
                   "paragraph; if the prose moved, move this test with it")
        self.sentence = match.group(1)

    def test_the_committed_readme_carries_it_verbatim(self):
        self.assertIn(
            self.sentence, README.read_text(),
            "the generator emits a paragraph the committed README does not have. "
            "Apply the same sentence to README.md in this commit, so the change "
            "is in this diff rather than in an unreviewed nightly refresh.")

    def test_it_sits_inside_the_generated_block(self):
        # Outside the markers it would survive regeneration and then disagree
        # with the generator forever.
        block = README.read_text().split("<!-- build-status:start -->")[1]
        block = block.split("<!-- build-status:end -->")[0]
        self.assertIn(self.sentence, block)


if __name__ == "__main__":
    unittest.main()
