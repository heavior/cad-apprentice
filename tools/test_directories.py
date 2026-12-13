"""The kit as the Claude and OpenAI plugin directories read it.

Run from the kit folder: python3 -m unittest discover tools
"""
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unicodedata
import unittest
from pathlib import Path, PurePosixPath

KIT = Path(__file__).resolve().parent.parent
IMAGES = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.svg', '.ico')
SAMPLE = KIT / 'viewer/sample'

# Files a directory reviewer looks at by hand: a non-image file over 256 KiB, a binary one, or minified
# JavaScript. Each is here on purpose; a new one fails the test below until it is added with its reason.
HELD = {
    'viewer/three/three.module.min.js': 'three.js, the viewer\'s 3D library, kept in the kit',
    'viewer/occt/occt-import-js.js': 'the STEP reader\'s loader, the npm package\'s file unchanged (viewer/occt/README.md)',
    'viewer/test_data/measure/fillet2.stl': 'a binary STL the Measure tests read as a binary STL',
    'viewer/test_data/measure/fillet3.stl': 'the same',
    'viewer/test_data/measure/part24.stl': 'the same',
    'viewer/test_data/measure/part64.stl': 'the same',
}


def git(*args):
    return subprocess.run(['git', '-C', str(KIT), *args], capture_output=True, check=True).stdout


def tracked():
    """The files git tracks in the kit, or None when the kit isn't its own git clone."""
    try:
        top = git('rev-parse', '--show-toplevel').decode().strip()
    except (OSError, subprocess.CalledProcessError):
        return None
    if Path(top).resolve() != KIT:
        return None  # the kit unpacked inside some other repository
    return [f for f in git('ls-files', '-z').decode().split('\0') if f]


def openai():
    return json.loads((KIT / 'plugin.json').read_text())['extensions']['com.openai']


def front_matter(path):
    """A SKILL.md's front matter as {key: value}, one line per key, as the kit writes it."""
    text = path.read_text()
    if not text.startswith('---\n'):
        return {}
    head = text[4:].split('\n---\n', 1)[0]
    return dict(line.split(': ', 1) for line in head.splitlines() if ': ' in line)


def skill_names(paths):
    return {PurePosixPath(p).parts[1] for p in paths if re.fullmatch(r'skills/[^/]+/SKILL\.md', p)}


class Files(unittest.TestCase):
    """What the Claude directory holds for a reviewer."""

    def setUp(self):
        self.files = tracked()
        if self.files is None:
            self.skipTest('the kit is not its own git clone')

    def test_no_new_big_or_binary_file(self):
        found = set()
        for f in self.files:
            if f.lower().endswith(IMAGES):
                continue
            # A file deleted here but still tracked is read from git, as a push would send it.
            data = (KIT / f).read_bytes() if (KIT / f).is_file() else git('show', ':' + f)
            try:
                data.decode('utf-8')
                text = b'\0' not in data
            except UnicodeDecodeError:
                text = False
            minified = text and f.endswith(('.js', '.mjs', '.cjs')) and max(map(len, data.splitlines()), default=0) > 1000
            if len(data) > 256 * 1024 or not text or minified:
                found.add(f)
        self.assertEqual(sorted(found - set(HELD)), [],
                         'new files a directory reviewer holds: make them text and small, or add them to HELD with why')
        self.assertEqual(sorted(set(HELD) - found), [], 'HELD lists files that are no longer held: take them out')

    def test_no_attribute_rewrites_content(self):
        """The Claude directory refuses a .gitattributes that changes files on checkout or export."""
        path = KIT / '.gitattributes'
        lines = path.read_text().splitlines() if path.exists() else []
        for line in lines:
            if line.lstrip().startswith('#'):
                continue
            for attr in line.split()[1:]:
                name = attr.lstrip('-!').split('=', 1)[0]
                if attr.startswith('-') or attr.startswith('!'):
                    continue  # turning an attribute off changes nothing
                self.assertNotIn(name, ('text', 'eol', 'crlf', 'filter', 'ident', 'working-tree-encoding',
                                        'export-ignore', 'export-subst'),
                                 '.gitattributes: %r rewrites files, which the Claude directory refuses' % line)

    def test_under_512_files(self):
        self.assertLessEqual(len(self.files), 512, 'the Claude directory holds a plugin of over 512 files')


class Sample(unittest.TestCase):
    """The viewer's sample is text, so the directories don't hold it as a binary."""

    def test_the_sample_stls_are_ascii(self):
        stls = sorted(SAMPLE.rglob('*.stl'))
        self.assertTrue(stls, 'no sample STLs')
        for f in stls:
            try:
                text = f.read_bytes().decode('ascii')
            except UnicodeDecodeError:
                self.fail('%s is not ASCII: run make_sample.py viewer/sample' % f.relative_to(KIT))
            self.assertTrue(text.startswith('solid '), f)
            self.assertIn('endsolid', text.rstrip().splitlines()[-1], f)
            self.assertGreater(text.count('facet normal'), 0, f)

    def test_make_sample_writes_what_the_kit_has(self):
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run([sys.executable, str(KIT / 'viewer/make_sample.py'), d], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            made = {p.relative_to(d).as_posix(): p.read_bytes() for p in Path(d).rglob('*.stl')}
        kept = {p.relative_to(SAMPLE).as_posix(): p.read_bytes() for p in SAMPLE.rglob('*.stl')}
        self.assertEqual(sorted(made), sorted(kept))
        for name in kept:
            self.assertEqual(made[name], kept[name], '%s: run make_sample.py viewer/sample' % name)


class OpenAIListing(unittest.TestCase):
    """The listing fields in plugin.json, against OpenAI's submission limits."""

    def test_the_text_fields_fit(self):
        ui = openai()['interface']
        self.assertLessEqual(len(ui['shortDescription']), 30, 'shortDescription is over 30 characters')
        self.assertLessEqual(len(ui['longDescription']), 4000, 'longDescription is over 4000 characters')
        caps = ui['capabilities']
        self.assertIsInstance(caps, list)
        self.assertLessEqual(len(caps), 20, 'over 20 capabilities')
        for c in caps:
            self.assertTrue(c.strip(), 'an empty capability')
            # 120 each, from OpenAI's submission form.
            self.assertLessEqual(len(c), 120, 'capability over 120 characters: %r' % c)

    def test_the_starter_prompts_fit(self):
        self.assertIn('defaultPrompt', openai()['interface'], 'the OpenAI listing has starter prompts')
        prompts = openai()['interface']['defaultPrompt']
        self.assertIsInstance(prompts, list, 'defaultPrompt is a list of prompts')
        self.assertLessEqual(len(prompts), 3, 'over 3 starter prompts')
        seen = set()
        for p in prompts:
            self.assertTrue(p.strip(), 'an empty starter prompt')
            self.assertEqual(len(p.splitlines()), 1, 'a starter prompt is one line: %r' % p)
            self.assertLessEqual(len(p), 128, 'starter prompt over 128 characters: %r' % p)
            self.assertNotRegex(p, r'(?<![\w.])@[\w-]', 'no @mention in a starter prompt')
            # Unique the way OpenAI compares them: Unicode-normalized, whitespace collapsed.
            norm = ''.join(ch for ch in unicodedata.normalize('NFKC', p) if unicodedata.category(ch) != 'Cf')
            key = ' '.join(norm.split()).casefold()
            self.assertNotIn(key, seen, 'starter prompts must differ: %r' % p)
            seen.add(key)

    def test_the_onboarding_skill_is_a_packaged_skill(self):
        path = openai()['onboardingSkill']
        self.assertTrue(path.startswith('./'), 'onboardingSkill is relative to the plugin root: %r' % path)
        rel = PurePosixPath(path[2:])
        self.assertNotIn('..', rel.parts, path)
        self.assertRegex(str(rel), r'^skills/[^/]+/SKILL\.md$', path)
        self.assertTrue((KIT / rel).is_file(), path)
        files = tracked()
        if files is not None:
            self.assertIn(str(rel), files, '%s is not committed, so it is not in the plugin' % rel)
        head = front_matter(KIT / rel)
        self.assertRegex(head.get('name', ''), r'^[a-z0-9-]{1,64}$', '%s: name' % rel)
        self.assertEqual(head['name'], rel.parts[1], '%s: its name is not its folder\'s' % rel)
        desc = head.get('description', '').strip()
        self.assertTrue(desc and desc[0] not in '>|', '%s: no description on its line' % rel)
        self.assertLessEqual(len(desc), 1024, '%s: description over 1024 characters' % rel)

    def test_the_pictures_are_there(self):
        ui = openai()['interface']
        for key in ('composerIcon', 'logo'):
            self.assertTrue((KIT / ui[key]).is_file(), ui[key])
        self.assertRegex(ui['brandColor'], r'^#[0-9A-Fa-f]{6}$')

    def test_no_test_cases_and_no_server(self):
        # Left in plugin.json, test cases replace the reviewer's on every upload; the kit has no server.
        o = openai()
        self.assertNotIn('review', o, 'a skills-only plugin leaves the review block out')
        self.assertFalse((KIT / 'mcp.json').exists() or (KIT / '.mcp.json').exists())
        self.assertTrue(o['publication']['release_notes'].strip())


class SharedListingTexts(unittest.TestCase):
    """Listing texts that say the same thing hold the same words, so a new pitch is one text copied
    to each place."""

    maxDiff = None

    def setUp(self):
        self.claude = json.loads((KIT / '.claude-plugin/plugin.json').read_text())
        self.root = json.loads((KIT / 'plugin.json').read_text())
        self.market = json.loads((KIT / '.claude-plugin/marketplace.json').read_text())
        self.ui = openai()['interface']

    def tagline(self):
        """The README's first paragraph under the title, its lines joined."""
        text = (KIT / 'README.md').read_text()
        self.assertTrue(text.startswith('# cad-apprentice\n\n'), 'README.md opens with its title')
        return ' '.join(text.split('\n\n')[1].split())

    def test_the_two_manifests_agree(self):
        for key in ('description', 'keywords'):
            self.assertEqual(self.claude[key], self.root[key], 'the two plugin.json files differ on %s' % key)
        self.assertEqual(self.claude['displayName'], self.ui['displayName'],
                         '.claude-plugin/plugin.json displayName is not the OpenAI displayName')
        market = json.loads((KIT / '.agents/plugins/marketplace.json').read_text())
        self.assertTrue(market['plugins'], '.agents/plugins/marketplace.json lists the plugin')
        for plugin in market['plugins']:
            self.assertEqual(plugin['category'], self.ui['category'],
                             '.agents/plugins/marketplace.json category is not the OpenAI category')

    def test_the_marketplace_and_openai_hold_the_full_pitch(self):
        full = self.ui['longDescription']
        self.assertEqual(self.market['description'], full, 'marketplace.json description is not longDescription')
        plugins = [p for p in self.market['plugins'] if p['name'] == self.root['name']]
        self.assertEqual(len(plugins), 1, 'marketplace.json does not list %s once' % self.root['name'])
        self.assertEqual(plugins[0]['description'], full, 'marketplace.json plugin description is not longDescription')

    def test_every_listing_opens_with_the_readme_tagline(self):
        line = self.tagline()
        self.assertTrue(line[:1].isalnum(), 'the first paragraph under the README title is not the tagline: %r' % line)
        for name, text in (('the Claude description', self.claude['description']),
                           ('longDescription', self.ui['longDescription']),
                           ('marketplace.json description', self.market['description'])):
            self.assertTrue(text == line or text.startswith(line + ' '), '%s does not open with %r' % (name, line))
        short = self.ui['shortDescription']
        self.assertTrue(short == line or line.startswith(short + ' '),
                        'shortDescription %r is not the start of %r' % (short, line))


class Skills(unittest.TestCase):
    """Every skill is named where people and agents look for it, and every name there is a skill."""

    def setUp(self):
        files = tracked()
        if files is None:
            files = [p.relative_to(KIT).as_posix() for p in KIT.glob('skills/*/SKILL.md')]
        self.skills = skill_names(files)

    def test_the_readme_lists_every_skill(self):
        rows = [l for l in (KIT / 'README.md').read_text().splitlines() if l.startswith('| Skill files |')]
        self.assertEqual(len(rows), 1, 'README.md has one "| Skill files |" row')
        self.assertEqual(set(re.findall(r'\(skills/([^/)]+)/SKILL\.md\)', rows[0])), self.skills)

    def test_the_design_skill_lists_the_others(self):
        design = (KIT / 'skills/cad-apprentice/SKILL.md').read_text()
        self.assertIn('\n## The other skills\n', design, 'the design skill has a "## The other skills" section')
        others = design.split('\n## The other skills\n')[1].split('\n## ')[0]
        self.assertEqual(set(re.findall(r'^- \*\*([\w-]+):\*\*', others, re.M)), self.skills - {'cad-apprentice'})

    def test_every_skill_is_named_as_its_folder(self):
        for name in sorted(self.skills):
            self.assertEqual(front_matter(KIT / 'skills' / name / 'SKILL.md').get('name'), name)


class GettingStarted(unittest.TestCase):
    """Every way in leads to the start skill, with the same first prompt."""

    START = 'skills/cad-apprentice-start/SKILL.md'

    def test_the_onboarding_skill_is_the_start_skill(self):
        self.assertEqual(openai()['onboardingSkill'], './' + self.START)

    def test_the_start_skill_is_short(self):
        text = (KIT / self.START).read_text(encoding='utf-8')
        self.assertTrue(text.startswith('---\n') and '\n---\n' in text, 'the start skill has front matter')
        body = text.split('\n---\n', 1)[1]
        self.assertLess(len(body.split()), 550, 'the start skill runs on every first session: keep it short')

    def test_one_first_prompt_everywhere(self):
        readme = (KIT / 'README.md').read_text(encoding='utf-8')
        m = re.search(r'`/cad-apprentice:start`\s+does\s+the\s+same\):\s*```\w*\r?\n *(.+?)\r?\n *```', readme)
        self.assertTrue(m, 'README step 1 gives the first prompt after "`/cad-apprentice:start` does the same):"')
        prompt = m.group(1).strip()
        spec = importlib.util.spec_from_file_location('install', KIT / 'tools/cad_apprentice_install.py')
        install = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(install)
        self.assertEqual(install.NEXT.splitlines()[-1].strip(), prompt, "the installer's NEXT")
        self.assertIn('defaultPrompt', openai()['interface'], 'the OpenAI listing has starter prompts')
        self.assertEqual(openai()['interface']['defaultPrompt'][0], prompt, 'the first starter prompt')

    def test_every_command_is_a_skill(self):
        commands = json.loads((KIT / '.claude-plugin/plugin.json').read_text())['commands']
        self.assertIn('start', commands, '.claude-plugin/plugin.json has a start command')
        self.assertEqual(commands['start']['source'], './' + self.START)
        files = tracked()
        for name, c in commands.items():
            rel = PurePosixPath(c['source'][2:])
            self.assertTrue(c['source'].startswith('./') and '..' not in rel.parts,
                            '%s: its source starts with ./ and stays inside the kit' % name)
            self.assertRegex(str(rel), r'^skills/[^/]+/SKILL\.md$', '%s: its source is a skill' % name)
            self.assertTrue((KIT / rel).is_file(), '%s: %s is not there' % (name, rel))
            self.assertEqual(front_matter(KIT / rel).get('name'), rel.parent.name,
                             "%s: the skill's name is its folder's" % name)
            if files is not None:
                self.assertIn(str(rel), files, '%s: %s is not committed' % (name, rel))
            self.assertTrue(c.get('description', '').strip(), '%s: no description' % name)

    def test_every_slash_command_in_the_docs_is_there(self):
        manifest = (KIT / '.claude-plugin/plugin.json').read_text(encoding='utf-8')
        commands = set(json.loads(manifest)['commands'])
        skills = {p.parent.name for p in KIT.glob('skills/*/SKILL.md')}
        docs = ['README.md', 'SETUP.md', 'CHANGELOG.md', '.claude-plugin/plugin.json', '.claude-plugin/marketplace.json',
                'plugin.json', 'tools/cad_apprentice_install.py',
                *(p.relative_to(KIT).as_posix() for p in KIT.glob('skills/*/SKILL.md'))]
        for doc in docs:
            self.assertTrue((KIT / doc).is_file(), '%s is gone: take it out of this list' % doc)
            for name in re.findall(r'/cad-apprentice:([\w-]+)', (KIT / doc).read_text(encoding='utf-8')):
                self.assertIn(name, commands | skills, '%s names /cad-apprentice:%s' % (doc, name))

    def test_the_setup_skill_hands_back_to_start(self):
        setup = ' '.join((KIT / 'skills/cad-apprentice-setup/SKILL.md').read_text(encoding='utf-8').split())
        self.assertIn('cad-apprentice-start', front_matter(KIT / 'skills/cad-apprentice-setup/SKILL.md')['description'])
        self.assertIn('unless the cad-apprentice-start skill sent you here: go back to it instead', setup)

    def test_the_start_skill_sends_to_setup_and_back(self):
        start = ' '.join((KIT / self.START).read_text(encoding='utf-8').split())
        self.assertIn('follow the cad-apprentice-setup skill, and come back here', start)


if __name__ == '__main__':
    unittest.main()
