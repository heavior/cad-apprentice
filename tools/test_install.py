"""Tests for the installer, cad_apprentice_install.py, on a throwaway home folder and a small kit in git.

python3 -m unittest discover tools
"""
import contextlib, io, json, os, re, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cad_apprentice_install as ci

KIT = Path(__file__).resolve().parent.parent


def git(cwd, *args):
    subprocess.run(['git', '-c', 'user.name=test', '-c', 'user.email=test@example.com', *args],
                   cwd=cwd, check=True, capture_output=True)


class Installer(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.home = self.tmp / 'home'
        self.home.mkdir()
        patch = mock.patch.dict(os.environ, {'HOME': str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)
        # A small kit in git: the marker file, a version and two skills.
        self.repo = self.tmp / 'repo'
        for f in ('fusion/tools/fusion_outputs.py', 'skills/one/SKILL.md', 'skills/two/SKILL.md'):
            (self.repo / f).parent.mkdir(parents=True, exist_ok=True)
            (self.repo / f).write_text('x\n')
        (self.repo / '.claude-plugin').mkdir()
        (self.repo / '.claude-plugin/plugin.json').write_text('{"version": "1.2.3"}')
        git(self.repo, 'init', '-q', '-b', 'main')
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-q', '-m', 'kit')
        self.kit = (self.home / 'cad-apprentice').resolve()

    def run_it(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ci.main(list(argv))
        return out.getvalue()

    def install(self, *more):
        return self.run_it('install', '--repo', str(self.repo), *more)

    def linked(self, rel):
        folder = self.home / rel
        return sorted(p.name for p in folder.iterdir() if p.is_symlink()) if folder.is_dir() else []

    def test_install_clones_links_and_writes_kit_txt(self):
        (self.home / '.codex').mkdir()
        out = self.install()
        self.assertTrue((self.kit / ci.MARKER).is_file())
        self.assertEqual(self.linked('.agents/skills'), ['one', 'two'])
        self.assertEqual(self.linked('.claude/skills'), [])  # no ~/.claude: no Claude Code
        self.assertEqual(ci.kit_file().read_text(), '%s\n' % self.kit)
        self.assertIn('version 1.2.3', out)
        self.assertIn('Set up cad-apprentice for', out)

    def test_no_agent_found_links_for_codex(self):
        self.install()
        self.assertEqual(self.linked('.agents/skills'), ['one', 'two'])

    def test_a_second_install_changes_nothing(self):
        self.install()
        out = self.install()
        self.assertIn('already in', out)
        self.assertIn('0 linked, 2 already linked', out)

    def test_the_plugin_keeps_claude_code_out(self):
        (self.home / '.claude/plugins').mkdir(parents=True)
        (self.home / '.claude/plugins/known_marketplaces.json').write_text(json.dumps({'cad-apprentice': {}}))
        out = self.install()
        self.assertIn('Claude Code: left out', out)
        self.assertEqual(self.linked('.claude/skills'), [])
        self.install('--agent', 'claude')
        self.assertEqual(self.linked('.claude/skills'), ['one', 'two'])

    def test_another_install_of_a_skill_is_left_alone(self):
        (self.home / '.agents/skills/one').mkdir(parents=True)  # a copy, as `npx skills add` makes
        out = self.install('--agent', 'codex')
        self.assertIn('left %s alone' % (self.home / '.agents/skills/one'), out)
        self.assertFalse((self.home / '.agents/skills/one').is_symlink())
        self.assertEqual(self.linked('.agents/skills'), ['two'])

    def test_a_link_into_another_kit_is_moved_to_this_one(self):
        other = self.tmp / 'old-kit'
        (other / 'skills/one').mkdir(parents=True)
        (other / ci.MARKER).parent.mkdir(parents=True)
        (other / ci.MARKER).write_text('x\n')
        (self.home / '.agents/skills').mkdir(parents=True)
        (self.home / '.agents/skills/one').symlink_to(other / 'skills/one')
        self.install('--agent', 'codex')
        self.assertEqual(os.path.realpath(self.home / '.agents/skills/one'),
                         os.path.realpath(self.kit / 'skills/one'))

    def test_a_folder_that_is_not_the_kit_stops_install(self):
        self.kit.mkdir()
        (self.kit / 'mine.txt').write_text('mine')
        with self.assertRaises(SystemExit) as e, contextlib.redirect_stdout(io.StringIO()):
            self.install()
        self.assertIn('is not the kit', str(e.exception))
        self.assertEqual(os.listdir(self.kit), ['mine.txt'])

    def test_update_pulls_and_links_a_new_skill(self):
        self.install('--agent', 'codex')
        (self.repo / 'skills/three').mkdir()
        (self.repo / 'skills/three/SKILL.md').write_text('x\n')
        (self.repo / '.claude-plugin/plugin.json').write_text('{"version": "1.3.0"}')
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-q', '-m', 'three')
        out = self.run_it('update', '--agent', 'codex')
        self.assertIn('version 1.3.0 (was 1.2.3)', out)
        self.assertEqual(self.linked('.agents/skills'), ['one', 'three', 'two'])

    def test_uninstall_removes_only_its_own_links(self):
        self.install('--agent', 'all')
        (self.home / '.agents/skills/mine').mkdir()
        out = self.run_it('uninstall')
        self.assertEqual(self.linked('.agents/skills'), [])
        self.assertEqual(self.linked('.claude/skills'), [])
        self.assertTrue((self.home / '.agents/skills/mine').is_dir())
        self.assertFalse(ci.kit_file().exists())
        self.assertTrue(self.kit.is_dir())  # the kit folder may hold the person's own changes
        self.assertIn('Delete it yourself', out)

    def test_uninstall_keeps_a_kit_txt_that_names_another_kit(self):
        self.install()
        ci.kit_file().write_text('/somewhere/else\n')
        self.run_it('uninstall', '--dir', str(self.kit))
        self.assertEqual(ci.kit_file().read_text(), '/somewhere/else\n')


class Release(unittest.TestCase):
    """The version every channel reads is one number, and each version has its release notes."""

    def test_the_manifests_agree_on_the_version(self):
        v = json.loads((KIT / '.claude-plugin/plugin.json').read_text())['version']
        self.assertEqual(json.loads((KIT / 'plugin.json').read_text())['version'], v)
        self.assertEqual(ci.version(KIT), v)
        self.assertIn('path = ".claude-plugin/plugin.json"', (KIT / 'pyproject.toml').read_text())

    def test_the_changelog_has_the_version(self):
        v = ci.version(KIT)
        log = (KIT / 'CHANGELOG.md').read_text()
        section = re.search(r'^## %s\n(.+?)(?=^## |\Z)' % re.escape(v), log, re.M | re.S)
        self.assertTrue(section and section.group(1).strip(), 'CHANGELOG.md has no notes under "## %s"' % v)

    def test_every_skill_reads_as_strict_yaml(self):
        # A ': ' inside an unquoted value is a nested mapping to a strict YAML reader, which then skips
        # the whole skill (`npx skills add` did, for the main skill's description).
        for f in sorted(KIT.glob('skills/*/SKILL.md')) + sorted(KIT.glob('agents/*.md')):
            head = f.read_text().split('---')[1]
            for line in head.strip().splitlines():
                key, _, value = line.partition(': ')
                self.assertRegex(key, r'^[a-z-]+$', '%s: %r' % (f, line))
                self.assertNotIn(': ', value, '%s: the %s has ": " in it; reword or quote it' % (f.relative_to(KIT), key))
                self.assertFalse(value.endswith(':') or value.startswith(('"', "'", '[', '{', '&', '*', '!', '|', '>')),
                                 '%s: %r' % (f.relative_to(KIT), line))

    def test_the_installer_needs_nothing_but_python(self):
        self.assertIn('dependencies = []', (KIT / 'pyproject.toml').read_text())
        imports = re.findall(r'^import (.+)$|^from (\S+) import', (KIT / 'tools/cad_apprentice_install.py').read_text(), re.M)
        names = {n.strip() for a, b in imports for n in (a or b).split(',')}
        self.assertLessEqual(names, {'argparse', 'json', 'os', 'shutil', 'subprocess', 'sys', 'pathlib'})


if __name__ == '__main__':
    unittest.main()
