"""The words of the rules and skills: no command runs Bambu Studio by name. Opening, checking and
quitting a slicer go through slicer.py, so they work with whichever slicer the person uses.

Run: python3 3dprinting/tests/run_tests.py, or python3 -m unittest test_words from this folder.
"""
import glob, os, re, unittest

KIT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# What an agent reads and follows.
DOCS = ['README.md', 'rules.md', 'rules/*.md', '3dprinting/rules.md', 'fusion/rules.md', 'fusion/tools/README.md',
        'openscad/README.md', 'openscad/rules.md', 'skills/*/SKILL.md', 'agents/*.md', 'SETUP.md',
        'CONTRIBUTING.md', 'plugin.json', '.claude-plugin/plugin.json', 'openscad/quick.md']
BANNED = [
    (re.compile(r'open\s+-a\s+["\']?[^\s"\']*bambu', re.I), 'opens Bambu Studio by name: use slicer.py --open'),
    (re.compile(r'killall\s+(-\S+\s+)*["\']?bambu', re.I), 'quits Bambu Studio by name: use slicer.py --quit'),
    (re.compile(r'pgrep\b.*bambu', re.I), 'looks for Bambu Studio only: use slicer.py'),
    (re.compile(r'pkill\b.*bambu', re.I), 'quits Bambu Studio by name: use slicer.py --quit'),
    (re.compile(r'open\s+-b\s+["\']?com\.bambulab', re.I), 'opens Bambu Studio by name: use slicer.py --open'),
    (re.compile(r'tell\s+app(lication)?\s+["\']?bambu', re.I), 'quits Bambu Studio by name: use slicer.py --quit'),
    (re.compile(r'quit\s+app\s+(id\s+)?["\']?(bambu|com\.bambulab)', re.I), 'quits Bambu Studio by name: use slicer.py --quit'),
]


def docs():
    for pattern in DOCS:
        for p in sorted(glob.glob(os.path.join(KIT, pattern))):
            yield os.path.relpath(p, KIT), p


class W(unittest.TestCase):
    def test_W1_no_command_names_bambu_studio(self):
        files = list(docs())
        self.assertIn('3dprinting/rules.md', [f for f, _ in files])
        self.assertIn('skills/cad-apprentice-print/SKILL.md', [f for f, _ in files])
        found = []
        for name, path in files:
            with open(path, encoding='utf-8') as f:
                for n, text in enumerate(f, 1):
                    for rx, why in BANNED:
                        if rx.search(text):
                            found.append('%s:%d %s: %s' % (name, n, why, text.strip()[:120]))
        self.assertEqual(found, [], '\n' + '\n'.join(found))

    def test_W2_the_check_catches_the_old_words(self):
        for old in ('`open -a BambuStudio <file>`', "check `pgrep -fl BambuStudio`", '`pgrep -l -i bambu`',
                    """`osascript -e 'quit app "BambuStudio"'`""", 'quit app id "com.bambulab.bambu-studio"',
                    '`open -a /Applications/BambuStudio.app f.3mf`', '`killall BambuStudio`',
                    '`pkill -x BambuStudio`', '`open -b com.bambulab.bambu-studio f.3mf`',
                    """`osascript -e 'tell application "BambuStudio" to quit'`"""):
            with self.subTest(old=old):
                self.assertTrue(any(rx.search(old) for rx, _ in BANNED))
        for fine in ('`python3 <kit>/3dprinting/slicer.py --open <file>`', '`open -a "<slicer app>" <file>`',
                     """`osascript -e 'quit app "<slicer app>"'`""", 'Bambu Studio saves on its own'):
            with self.subTest(fine=fine):
                self.assertFalse(any(rx.search(fine) for rx, _ in BANNED))


if __name__ == '__main__':
    unittest.main()
