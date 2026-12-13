"""Tests for the installer, cad_apprentice_install.py, on a throwaway home folder and a small kit in git.

python3 -m unittest discover tools
"""
import contextlib, io, json, os, re, shutil, subprocess, sys, tempfile, textwrap, unittest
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
        self.addCleanup(shutil.rmtree, self.tmp, True)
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
        self.kit = self.home / 'cad-apprentice'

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
        self.assertEqual(ci.kit_file().parent.stat().st_mode & 0o777, 0o700)   # the data folder: this user's only
        self.assertIn('version 1.2.3', out)
        self.assertIn(ci.NEXT, out)

    def test_a_kit_txt_kept_as_it_is_still_makes_the_folder_private(self):
        # An install from before 1.0.0 left the folder open to other users; kit.txt stays the same.
        self.install()
        ci.kit_file().parent.chmod(0o755)
        self.install()
        self.assertEqual(ci.kit_file().parent.stat().st_mode & 0o777, 0o700)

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

    def test_a_disabled_plugin_does_not_keep_claude_code_out(self):
        (self.home / '.claude/plugins').mkdir(parents=True)
        (self.home / '.claude/plugins/known_marketplaces.json').write_text(json.dumps({'cad-apprentice': {}}))
        (self.home / '.claude/settings.json').write_text(json.dumps({'enabledPlugins': {'cad-apprentice@cad-apprentice': False}}))
        self.install()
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

    def release(self, ver, skill=None):
        """A new commit in the kit's repo with this version, tagged v<ver> as the release workflow does."""
        self.commit(ver, skill)
        git(self.repo, 'tag', 'v' + ver)

    def commit(self, ver, skill=None):
        if skill:
            (self.repo / 'skills' / skill).mkdir()
            (self.repo / 'skills' / skill / 'SKILL.md').write_text('x\n')
        (self.repo / '.claude-plugin/plugin.json').write_text('{"version": "%s"}' % ver)
        git(self.repo, 'add', '.')
        git(self.repo, 'commit', '-q', '-m', ver)

    def test_install_takes_the_newest_release_not_main(self):
        git(self.repo, 'tag', 'v1.2.3')
        self.release('1.10.0')       # newer than 1.9.0, though it sorts before it as text
        git(self.repo, 'tag', 'v1.9.0', 'HEAD~1')
        self.commit('1.11.0-wip', 'unreleased')
        out = self.install('--agent', 'codex')
        self.assertIn('version 1.10.0 (release v1.10.0)', out)
        self.assertEqual(ci.follows(self.kit), 'release v1.10.0')
        self.assertEqual(self.linked('.agents/skills'), ['one', 'two'])
        self.assertIn('release v1.10.0', self.run_it('status'))

    def test_update_moves_to_the_next_release_only(self):
        git(self.repo, 'tag', 'v1.2.3')
        self.install('--agent', 'codex')
        self.commit('1.3.0-wip', 'wip')
        out = self.run_it('update', '--agent', 'codex')
        self.assertIn('version 1.2.3, release v1.2.3', out)
        self.assertEqual(self.linked('.agents/skills'), ['one', 'two'])
        self.release('1.3.0', 'three')
        out = self.run_it('update', '--agent', 'codex')
        self.assertIn('version 1.3.0 (was 1.2.3), release v1.3.0 (was release v1.2.3)', out)
        self.assertEqual(self.linked('.agents/skills'), ['one', 'three', 'two', 'wip'])

    def test_an_old_install_on_main_moves_to_the_next_release(self):
        self.install('--agent', 'codex')                 # no release yet: it follows main
        self.assertEqual(ci.follows(self.kit), 'branch main')
        self.release('1.3.0')
        out = self.run_it('update', '--agent', 'codex')
        self.assertIn('release v1.3.0 (was branch main)', out)

    def test_an_old_install_ahead_of_the_release_keeps_pulling_main(self):
        git(self.repo, 'tag', 'v1.2.3')
        git(self.repo, 'checkout', '-q', '-b', 'old')     # install the way the old installer did: main's tip
        self.commit('1.3.0-wip')
        git(self.repo, 'checkout', '-q', 'main')
        git(self.repo, 'merge', '-q', '--ff-only', 'old')
        subprocess.run(['git', 'clone', '-q', str(self.repo), str(self.kit)], check=True)
        self.commit('1.3.1-wip', 'four')
        out = self.run_it('update', '--dir', str(self.kit), '--agent', 'codex')
        self.assertIn('version 1.3.1-wip (was 1.3.0-wip), branch main', out)
        self.assertIn('moves to the newest release at the next release', out)

    def test_update_never_loses_your_changes(self):
        git(self.repo, 'tag', 'v1.2.3')
        self.install('--agent', 'codex')
        (self.kit / 'skills/one/SKILL.md').write_text('mine\n')
        self.release('1.3.0')
        out = self.run_it('update', '--agent', 'codex')
        self.assertIn('stays at v1.2.3: it has changed files of yours', out)
        self.assertEqual((self.kit / 'skills/one/SKILL.md').read_text(), 'mine\n')

    def test_a_kit_on_a_branch_with_your_changes_stays(self):
        self.install('--agent', 'codex')                 # no release: it follows main
        (self.kit / 'skills/one/SKILL.md').write_text('mine\n')
        self.commit('1.3.0-wip', 'wip')
        out = self.run_it('update', '--agent', 'codex')
        self.assertIn('stays at main: it has changed files of yours', out)
        self.assertIn('version 1.2.3, branch main', out)
        self.assertEqual((self.kit / 'skills/one/SKILL.md').read_text(), 'mine\n')

    def test_a_branch_named_like_the_release_is_not_taken(self):
        git(self.repo, 'tag', 'v1.2.3')
        self.install('--agent', 'codex')
        git(self.kit, 'branch', 'v1.3.0')               # a local branch with the release's name
        self.release('1.3.0', 'three')
        out = self.run_it('update', '--agent', 'codex')
        self.assertIn('version 1.3.0 (was 1.2.3), release v1.3.0', out)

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

    def test_uninstall_removes_the_saved_picks_with_kit_txt(self):
        self.install('--agent', 'codex')
        ci.preferences_file().write_text('{"cad": "fusion", "slicer": "/Applications/OrcaSlicer.app"}\n')
        cad_txt = ci.kit_file().with_name('cad.txt')
        cad_txt.write_text('fusion\n')  # from an older kit: never deleted
        out = self.run_it('uninstall')
        self.assertFalse(ci.preferences_file().exists())
        self.assertIn('removed preferences.json', out)
        self.assertTrue(cad_txt.exists())

    def test_a_broken_link_from_an_old_install_is_replaced(self):
        self.install('--agent', 'codex')
        shutil.rmtree(self.kit)  # the person deleted the kit, then installs it somewhere else
        new = self.tmp / 'kits' / 'ca'
        out = self.install('--agent', 'codex', '--dir', str(new))
        self.assertIn('2 linked', out)
        self.assertTrue(ci.same(self.home / '.agents/skills/one', new / 'skills/one'))
        self.assertEqual(ci.kit_file().read_text(), '%s\n' % new)

    def test_update_removes_links_to_skills_the_kit_no_longer_has(self):
        self.install('--agent', 'codex')
        git(self.repo, 'rm', '-q', '-r', 'skills/two')
        git(self.repo, 'commit', '-q', '-m', 'no two')
        out = self.run_it('update', '--agent', 'codex')
        self.assertIn('1 removed', out)
        self.assertEqual(self.linked('.agents/skills'), ['one'])

    def test_uninstall_works_when_the_kit_folder_is_gone(self):
        self.install('--agent', 'all')
        shutil.rmtree(self.kit)
        out = self.run_it('uninstall')
        self.assertEqual(self.linked('.agents/skills') + self.linked('.claude/skills'), [])
        self.assertFalse(ci.kit_file().exists())
        self.assertNotIn('Delete it yourself', out)

    def test_a_kit_txt_naming_another_kit_stays(self):
        # The Claude plugin's kit or a clone Fusion's setup points at: taking it over would move Fusion.
        other = self.tmp / 'plugin-kit'
        (other / ci.MARKER).parent.mkdir(parents=True)
        (other / ci.MARKER).write_text('x\n')
        ci.kit_file().parent.mkdir(parents=True)
        ci.kit_file().write_text('%s\n' % other)
        out = self.install('--agent', 'codex')
        self.assertIn('left as it is', out)
        self.assertEqual(ci.kit_file().read_text(), '%s\n' % other)
        self.assertEqual(self.linked('.agents/skills'), ['one', 'two'])

    def test_a_kit_behind_a_link_keeps_its_path_in_kit_txt(self):
        # Fusion's setup writes the path with links kept; the installer must write the same one.
        real = self.tmp / 'clones' / 'cad-apprentice'
        self.install('--agent', 'codex', '--dir', str(real))
        ci.kit_file().unlink()
        (self.home / 'ca').symlink_to(real)
        out = self.install('--agent', 'codex', '--dir', str(self.home / 'ca'))
        self.assertEqual(ci.kit_file().read_text(), '%s\n' % (self.home / 'ca'))
        self.assertIn('already linked', out)

    def test_an_empty_kit_txt_is_no_kit(self):
        ci.kit_file().parent.mkdir(parents=True)
        ci.kit_file().write_text('\n')
        with self.assertRaises(SystemExit) as e:
            self.run_it('status')
        self.assertIn('kit.txt is not there', str(e.exception))

    def test_uninstall_keeps_a_kit_txt_that_names_another_kit(self):
        self.install()
        ci.kit_file().write_text('/somewhere/else\n')
        ci.preferences_file().write_text('{"cad": "fusion"}\n')
        self.run_it('uninstall', '--dir', str(self.kit))
        self.assertEqual(ci.kit_file().read_text(), '/somewhere/else\n')
        self.assertTrue(ci.preferences_file().exists())  # the other kit's picks


class Release(unittest.TestCase):
    """The version every channel reads is one number, and each version has its release notes."""

    def test_the_manifests_agree_on_the_version(self):
        v = json.loads((KIT / '.claude-plugin/plugin.json').read_text())['version']
        self.assertEqual(json.loads((KIT / 'plugin.json').read_text())['version'], v)
        self.assertEqual(ci.version(KIT), v)
        self.assertIn('path = ".claude-plugin/plugin.json"', (KIT / 'pyproject.toml').read_text())

    def notes(self, version, changelog):
        """Run the release workflow's own notes script on a CHANGELOG."""
        yml = (KIT / '.github/workflows/release.yml').read_text()
        script = textwrap.dedent(re.search(r"<<'PY'\n(.+?)\n\s*PY\n", yml, re.S).group(1))
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'CHANGELOG.md').write_text(changelog)
            return subprocess.run([sys.executable, '-c', script, version], cwd=d, capture_output=True, text=True)

    def test_the_changelog_has_the_version(self):
        r = self.notes(ci.version(KIT), (KIT / 'CHANGELOG.md').read_text())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.strip())

    def test_the_newest_changelog_version_is_the_manifests(self):
        # A bump without its notes, or notes under a number nobody bumped to, fails here.
        heads = re.findall(r'^## (\d+\.\d+\.\d+)\b', (KIT / 'CHANGELOG.md').read_text(), re.M)
        self.assertEqual(heads[0], ci.version(KIT))
        self.assertIn('## Unreleased', (KIT / 'CHANGELOG.md').read_text().split('## ' + heads[0])[0],
                      'CHANGELOG.md keeps "## Unreleased" above the newest version')

    def test_the_notes_script_takes_only_its_own_section(self):
        log = '# Changes\n\n## 1.1.0 - 2027-01-05\n\n- new\n\n## 1.0.0\n\n- old\n'
        self.assertEqual(self.notes('1.1.0', log).stdout.strip(), '- new')
        self.assertEqual(self.notes('1.0.0', log).stdout.strip(), '- old')
        self.assertNotEqual(self.notes('1.0', log).returncode, 0)
        self.assertNotEqual(self.notes('1.2.0', log).returncode, 0)

    def previous(self, version, tags):
        """Run the release workflow's own pick of the release before this one on a list of tags."""
        yml = (KIT / '.github/workflows/release.yml').read_text()
        script = re.search(r'python3 -c "(.+?)" "\$version"\)', yml).group(1)
        r = subprocess.run([sys.executable, '-c', script, version], input='\n'.join(tags) + '\n',
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def test_the_previous_release_is_the_highest_below(self):
        tags = ['v1.2.0', 'v1.10.0', 'v2.0.0', 'v1.3.0-rc', 'junk', 'v1.9.9']
        self.assertEqual(self.previous('1.10.1', tags), 'v1.10.0')     # by number, not by text
        self.assertEqual(self.previous('1.3.0', tags), 'v1.2.0')       # an old line's fix skips the newer line
        self.assertEqual(self.previous('3.0.0', tags), 'v2.0.0')
        self.assertEqual(self.previous('1.2.0', tags), '')             # nothing below: no compare link
        self.assertEqual(self.previous('0.6.1', []), '')

    def test_every_skill_reads_as_strict_yaml(self):
        # A ': ' inside an unquoted value is a nested mapping to a strict YAML reader, which then skips
        # the whole skill (`npx skills add` did, for the main skill's description).
        for f in sorted(KIT.glob('skills/*/SKILL.md')) + sorted(KIT.glob('agents/*.md')):
            head = f.read_text().split('---')[1]
            for line in head.strip().splitlines():
                key, _, value = line.partition(': ')
                self.assertRegex(key, r'^[a-z-]+$', '%s: %r' % (f, line))
                self.assertNotIn(': ', value, '%s: the %s has ": " in it; reword or quote it' % (f.relative_to(KIT), key))
                self.assertNotIn(' #', value, '%s: the %s has " #" in it, which starts a YAML comment' % (f.relative_to(KIT), key))
                self.assertFalse(value.endswith(':') or value.startswith(('"', "'", '[', '{', '&', '*', '!', '|', '>', '`', '@', '%', '#')),
                                 '%s: %r' % (f.relative_to(KIT), line))

    def test_the_install_lines_name_this_release(self):
        # The README's installer runs the installer of the release it names: bump it with the version.
        v = ci.version(KIT)
        for f in ('README.md', 'tools/cad_apprentice_install.py', 'pyproject.toml'):
            for ref in re.findall(r'git\+https://github\.com/heavior/cad-apprentice(\S*)', (KIT / f).read_text()):
                self.assertIn(ref, ('@v' + v, '@v<version>'), '%s: the installer line names %r, not @v%s' % (f, ref, v))

    def test_the_installer_needs_nothing_but_python(self):
        self.assertIn('dependencies = []', (KIT / 'pyproject.toml').read_text())
        imports = re.findall(r'^import (.+)$|^from (\S+) import', (KIT / 'tools/cad_apprentice_install.py').read_text(), re.M)
        names = {n.strip() for a, b in imports for n in (a or b).split(',')}
        self.assertLessEqual(names, {'argparse', 'json', 're', 'os', 'shutil', 'subprocess', 'sys', 'pathlib'})


if __name__ == '__main__':
    unittest.main()
