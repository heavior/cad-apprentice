"""The kit as the Claude and OpenAI plugin directories read it.

Run from the kit folder: python3 -m unittest discover tools
"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
IMAGES = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.ico')

# Files a directory reviewer looks at by hand: a non-image file over 256 KiB, or a binary one. Each is
# here on purpose; a new one fails the test below until it is added with its reason.
HELD = {
    'viewer/three/three.module.min.js': 'three.js, the viewer\'s 3D library, kept in the kit',
    'viewer/test_data/measure/fillet2.stl': 'a binary STL the Measure tests read as a binary STL',
    'viewer/test_data/measure/fillet3.stl': 'the same',
    'viewer/test_data/measure/part24.stl': 'the same',
    'viewer/test_data/measure/part64.stl': 'the same',
}


def tracked():
    """The files git tracks in the kit, or None when the kit isn't a git clone."""
    try:
        out = subprocess.run(['git', '-C', str(KIT), 'ls-files', '-z'], capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    return [f for f in out.decode().split('\0') if f and (KIT / f).is_file()]


def openai():
    return json.loads((KIT / 'plugin.json').read_text())['extensions']['com.openai']


class Files(unittest.TestCase):
    """What the Claude directory holds for a reviewer."""

    def setUp(self):
        self.files = tracked()
        if self.files is None:
            self.skipTest('not a git clone')

    def test_no_new_big_or_binary_file(self):
        found = set()
        for f in self.files:
            if f.lower().endswith(IMAGES):
                continue
            data = (KIT / f).read_bytes()
            if len(data) > 256 * 1024 or b'\0' in data[:8192]:
                found.add(f)
        self.assertEqual(sorted(found - set(HELD)), [],
                         'new files a directory reviewer holds: make them text and small, or add them to HELD with why')
        self.assertEqual(sorted(set(HELD) - found), [], 'HELD lists files that are no longer held: take them out')

    def test_under_512_files(self):
        self.assertLessEqual(len(self.files), 512)


class Sample(unittest.TestCase):
    """The viewer's sample is text, so the directories don't hold it as a binary."""

    def test_the_sample_stls_are_ascii(self):
        stls = sorted((KIT / 'viewer/sample').rglob('*.stl'))
        self.assertEqual(len(stls), 4)
        for f in stls:
            text = f.read_bytes().decode('ascii')  # raises on any byte past ASCII
            self.assertTrue(text.startswith('solid '), f)
            self.assertIn('endsolid', text.rstrip().splitlines()[-1], f)
            self.assertGreater(text.count('facet normal'), 0, f)

    def test_make_sample_writes_what_the_kit_has(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, str(KIT / 'viewer/make_sample.py'), d], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            made = {p.relative_to(d).as_posix(): p.read_bytes() for p in Path(d).rglob('*.stl')}
        kept = {p.relative_to(KIT / 'viewer/sample').as_posix(): p.read_bytes()
                for p in (KIT / 'viewer/sample').rglob('*.stl')}
        self.assertEqual(sorted(made), sorted(kept))
        for name in kept:
            self.assertEqual(made[name], kept[name], '%s: run make_sample.py viewer/sample' % name)


class OpenAIListing(unittest.TestCase):
    """The listing fields in plugin.json, against OpenAI's submission limits."""

    def test_the_text_fields_fit(self):
        ui = openai()['interface']
        self.assertLessEqual(len(ui['shortDescription']), 30)
        self.assertLessEqual(len(ui['longDescription']), 4000)
        caps = ui['capabilities']
        self.assertLessEqual(len(caps), 20)
        for c in caps:
            self.assertTrue(c.strip())
            self.assertLessEqual(len(c), 120, c)

    def test_the_starter_prompts_fit(self):
        prompts = openai()['interface'].get('defaultPrompt', [])
        self.assertLessEqual(len(prompts), 3)
        seen = set()
        for p in prompts:
            self.assertTrue(p.strip())
            self.assertNotIn('\n', p)
            self.assertLessEqual(len(p), 128, p)
            self.assertNotRegex(p, r'(^|\s)@\w', 'no @mention in a starter prompt')
            key = ' '.join(p.split()).casefold()
            self.assertNotIn(key, seen, 'starter prompts must differ')
            seen.add(key)

    def test_the_onboarding_skill_is_a_skill(self):
        path = openai()['onboardingSkill']
        self.assertTrue(path.startswith('./skills/') and path.endswith('/SKILL.md'), path)
        f = KIT / path
        self.assertTrue(f.is_file(), path)
        head = f.read_text().split('---')[1]
        self.assertRegex(head, r'(?m)^name: \S')
        self.assertRegex(head, r'(?m)^description: \S')

    def test_the_pictures_are_there(self):
        ui = openai()['interface']
        for key in ('composerIcon', 'logo'):
            self.assertTrue((KIT / ui[key]).is_file(), ui[key])
        self.assertRegex(ui['brandColor'], r'^#[0-9A-Fa-f]{6}$')

    def test_no_test_cases_and_no_server(self):
        # Left in plugin.json, test cases replace the reviewer's on every upload; the kit has no server.
        o = openai()
        self.assertNotIn('test_cases', o.get('review', {}))
        self.assertFalse((KIT / 'mcp.json').exists() or (KIT / '.mcp.json').exists())
        self.assertTrue(o['publication']['release_notes'].strip())


class Skills(unittest.TestCase):
    """Every skill is named where people and agents look for it."""

    def test_every_skill_is_in_the_readme_and_the_design_skill(self):
        readme = (KIT / 'README.md').read_text()
        row = next(l for l in readme.splitlines() if l.startswith('| Skill files |'))
        design = (KIT / 'skills/cad-apprentice/SKILL.md').read_text()
        others = design.split('## The other skills')[1].split('\n## ')[0]
        for f in sorted(KIT.glob('skills/*/SKILL.md')):
            name = f.parent.name
            self.assertIn('(skills/%s/SKILL.md)' % name, row, '%s: not in the README\'s Skill files row' % name)
            if name != 'cad-apprentice':
                self.assertIn('**%s:**' % name, others, '%s: not in the design skill\'s The other skills' % name)
            head = f.read_text().split('---')[1]
            self.assertIn('name: %s\n' % name, head, '%s: its name is not its folder\'s' % name)


if __name__ == '__main__':
    unittest.main()
