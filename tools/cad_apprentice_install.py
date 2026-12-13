"""Install the kit and its skills for agents that read skill folders: Codex, Claude Code and others.

Run it straight from GitHub, with nothing to install first but uv and git:

  uvx --from git+https://github.com/heavior/cad-apprentice@v<version> cad-apprentice install

The kit is installed at its newest release, the newest tag vX.Y.Z, not at whatever its main branch
holds that day. A fork with no releases follows its default branch.

install    clones the kit into a folder (~/cad-apprentice unless --dir), checks out the newest
           release, links each of its skills into
           each agent's skills folder, and writes the kit's folder to kit.txt, where the skills and
           Fusion find it. A kit.txt that already names another kit stays as it is. It installs
           nothing inside Fusion or OpenSCAD: that is the agent's job when you get started (the
           cad-apprentice-start skill), and it asks first. Run again, it changes only what is
           missing.
update     moves the kit to the newest release, links any new skill and removes links to skills the
           kit no longer has. It moves only when nothing of yours is lost: no changed files and no
           commits of your own. A clone on a branch (an older install, which followed main) moves to
           the newest release that comes after it; until then it pulls the branch as before.
uninstall  removes the skill links into the kit, even if the kit folder is gone, and kit.txt if it
           names the kit, with preferences.json (the program and slicer you chose) beside it. It
           leaves the kit folder, which may hold your own changes: delete it yourself.
status     says where the kit is, its version, the release or branch it follows, and which skills
           are linked where.

--agent claude, codex or all picks the agents; without it, each agent whose folder is there
(~/.claude, ~/.codex), and Codex's folder when none is. Claude Code is left out when the kit's
Claude Code plugin is installed, since the plugin already gives it the skills. --repo installs a
fork. The command uses only Python's standard library; uv fetches the build tool, hatchling, from
PyPI the first time.
"""
import argparse, json, os, re, shutil, subprocess, sys
from pathlib import Path

REPO = 'https://github.com/heavior/cad-apprentice'
# A folder is the kit only if it has this file, as the cad-apprentice skill's "Find the kit" says.
MARKER = Path('fusion', 'tools', 'fusion_outputs.py')
# Where each agent reads skills, and the folder that says the agent is installed. Codex reads the
# shared ~/.agents/skills, which other agents read too.
AGENTS = {
    'claude': ('Claude Code', '.claude/skills', '.claude'),
    'codex': ('Codex and other agents that read ~/.agents/skills', '.agents/skills', '.codex'),
}
NEXT = ('Next, in your agent (restart it first if it was open, so it finds the new skills):\n'
        '  Get started with cad-apprentice.')


def home():
    return Path.home()


def kit_file():
    # The same file Fusion's setup writes and the skills read: the kit's folder, one line.
    return home() / 'Library' / 'Application Support' / 'cad-apprentice' / 'kit.txt'


def private(folder):
    """Takes the kit's data folder away from other users; the user's own rights stay as they are.
    Skipped where that fails (and Windows ignores it: the folder is in the user's own profile there)."""
    try:
        os.chmod(folder, os.stat(folder).st_mode & 0o700)
    except OSError:
        pass


def preferences_file():
    # The picks the kit's tools save (tools/preferences.py): the program and the slicer.
    return kit_file().with_name('preferences.json')


def is_kit(folder):
    return (Path(folder) / MARKER).is_file()


def version(kit):
    try:
        return json.loads((Path(kit) / '.claude-plugin' / 'plugin.json').read_text())['version']
    except (OSError, ValueError, KeyError):
        return 'unknown'


def skills(kit):
    return sorted(p.parent.name for p in (Path(kit) / 'skills').glob('*/SKILL.md'))


def read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def plugin_installed():
    """True when Claude Code has the kit's plugin, so it gets the skills from the plugin. Claude Code
    lists enabled plugins in settings.json; where it doesn't, the kit's marketplace being known is
    the best sign there is."""
    enabled = (read_json(home() / '.claude' / 'settings.json') or {}).get('enabledPlugins')
    if isinstance(enabled, dict) and any(k.startswith('cad-apprentice@') for k in enabled):
        return any(v for k, v in enabled.items() if k.startswith('cad-apprentice@'))
    known = read_json(home() / '.claude' / 'plugins' / 'known_marketplaces.json')
    return isinstance(known, dict) and 'cad-apprentice' in known


def agents(choice):
    if choice == 'all':
        return list(AGENTS)
    if choice:
        return [choice]
    found = [a for a, (_, _, marker) in AGENTS.items() if (home() / marker).is_dir()]
    if 'claude' in found and plugin_installed():
        print('Claude Code: left out, it has the cad-apprentice plugin, which gives it the skills '
              '(--agent claude links them anyway)')
        found.remove('claude')
    return found or ['codex']


def same(a, b):
    return os.path.realpath(a) == os.path.realpath(b)


def target(link):
    """Where a link points, as an absolute path, whether or not that is still there."""
    return Path(os.path.normpath(os.path.join(os.path.dirname(link), os.readlink(link))))


def points_into_a_kit(link):
    """True for a link to a skill folder inside a kit, or a broken one that was: one this installer
    made, safe to replace."""
    t = Path(os.path.realpath(link))
    if t.parent.name == 'skills' and is_kit(t.parent.parent):
        return True
    return not os.path.exists(link) and target(link).name == link.name and target(link).parent.name == 'skills'


def links_into(kit, folder):
    """The links in an agent's skills folder that point into this kit's skills folder."""
    if not folder.is_dir():
        return []
    skills_dir = Path(kit) / 'skills'
    return sorted(p for p in folder.iterdir() if p.is_symlink() and
                  (target(p).parent == skills_dir or same(target(p).parent, skills_dir)))


def link(kit, agent):
    name, rel, _ = AGENTS[agent]
    folder = home() / rel
    folder.mkdir(parents=True, exist_ok=True)
    made, kept, left = [], [], []
    for skill in skills(kit):
        src, dest = Path(kit) / 'skills' / skill, folder / skill
        if dest.is_symlink():
            if os.path.realpath(dest) == os.path.realpath(src):
                kept.append(skill)
                continue
            if not points_into_a_kit(dest):
                left.append(skill)
                continue
            dest.unlink()
        elif dest.exists():
            left.append(skill)
            continue
        dest.symlink_to(src)
        made.append(skill)
    stale = [p for p in links_into(kit, folder) if not p.exists()]
    for p in stale:
        p.unlink()
    print('%s, %s: %d linked, %d already linked%s' % (
        name, folder, len(made), len(kept),
        ', %d removed (skills the kit no longer has)' % len(stale) if stale else ''))
    for skill in left:
        print('  left %s alone: it is there from another install. The skill still finds this kit '
              'through kit.txt; remove that copy (for example `npx skills remove %s`) and run this '
              'again to link this one' % (folder / skill, skill))
    return made


def read_kit_file():
    """The folder kit.txt names, or None when it is missing or empty."""
    f = kit_file()
    old = f.read_text().strip() if f.is_file() else ''
    return Path(old) if old else None


def write_kit_file(kit):
    private(kit_file().parent)  # also for a kit.txt kept as it is, from before 1.0.0
    old = read_kit_file()
    if old and same(old, kit):
        print('kit.txt: %s' % old)
        return
    if old and is_kit(old):
        # Another kit is in use (Fusion's setup or the Claude plugin wrote it). Taking it over would
        # move Fusion to this kit, and the plugin's check would move it back.
        print('kit.txt: left as it is, %s: that kit stays the one Fusion and the linked skills use.\n'
              '  To use this one instead: python3 %s setup' % (old, Path(kit) / MARKER))
        return
    f = kit_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    private(f.parent)
    tmp = f.with_name('kit.txt.tmp')
    tmp.write_text(str(kit) + '\n')
    os.replace(tmp, f)
    print('kit.txt: %s (was %s)' % (kit, old or 'not there'))


def git(*args):
    r = subprocess.run(['git', '-c', 'advice.detachedHead=false', *args], capture_output=True, text=True)
    if r.returncode:
        sys.exit('git %s failed:\n%s' % (' '.join(args), (r.stderr or r.stdout).strip()))
    return r.stdout.strip()


def asks(kit, *args):
    """True when a git question about the kit's clone gets a yes (exit 0)."""
    return subprocess.run(['git', '-C', str(kit), *args], capture_output=True).returncode == 0


RELEASE = re.compile(r'v(\d+)\.(\d+)\.(\d+)')


def newest_release(kit):
    """The highest release tag vX.Y.Z in the clone, or None when it has none (a fork)."""
    tags = [(tuple(map(int, m.groups())), t) for t in git('-C', str(kit), 'tag', '--list', 'v*').split()
            if (m := RELEASE.fullmatch(t))]
    return max(tags)[1] if tags else None


def follows(kit):
    """What the clone is on: 'release vX.Y.Z', 'branch <name>', or 'commit <short sha>'."""
    branch = subprocess.run(['git', '-C', str(kit), 'symbolic-ref', '-q', '--short', 'HEAD'],
                            capture_output=True, text=True).stdout.strip()
    if branch:
        return 'branch ' + branch
    r = subprocess.run(['git', '-C', str(kit), 'describe', '--tags', '--exact-match', 'HEAD'],
                       capture_output=True, text=True)
    tag = r.stdout.strip() if r.returncode == 0 else ''
    if RELEASE.fullmatch(tag):
        return 'release ' + tag
    return 'commit ' + git('-C', str(kit), 'rev-parse', '--short', 'HEAD')


def to_release(kit, tag):
    git('-C', str(kit), 'checkout', '--quiet', '--detach', 'refs/tags/' + tag)   # never a branch of that name


def need_git():
    # On a Mac without the Command Line Tools, /usr/bin/git is there but only asks to install them.
    ok = shutil.which('git') and subprocess.run(['git', '--version'], capture_output=True).returncode == 0
    if not ok:
        sys.exit('git is not installed. On a Mac, `xcode-select --install` installs it; then run this again')


def folder(path):
    # Absolute, with links kept, the way Fusion's setup writes the kit's folder.
    return Path(os.path.abspath(os.path.expanduser(str(path))))


def the_kit(a):
    """The kit's folder: --dir, else the one in kit.txt."""
    if a.dir:
        return folder(a.dir)
    kit = read_kit_file()
    if kit:
        return kit
    sys.exit('no kit found: kit.txt is not there. Name the kit with --dir, or run install')


def install(a):
    need_git()
    kit = folder(a.dir or home() / 'cad-apprentice')
    if is_kit(kit):
        print('the kit is already in %s (version %s); `update` gets the latest' % (kit, version(kit)))
        if a.repo != REPO and (kit / '.git').exists():
            r = subprocess.run(['git', '-C', str(kit), 'remote', 'get-url', 'origin'], capture_output=True, text=True)
            if r.stdout.strip() != a.repo:
                print('  it was cloned from %s, not %s: --repo applies only to a new clone' % (r.stdout.strip(), a.repo))
    elif kit.exists() and (not kit.is_dir() or any(kit.iterdir())):
        sys.exit('%s is there and is not the kit. Pick another folder with --dir' % kit)
    else:
        print('cloning %s into %s' % (a.repo, kit))
        git('clone', '--quiet', '--', a.repo, str(kit))
        tag = newest_release(kit)
        if tag:
            to_release(kit, tag)
        if not is_kit(kit):
            sys.exit('%s has no %s: is %s the kit?' % (kit, MARKER, a.repo))
        print('the kit, version %s (%s)' % (version(kit), 'release ' + tag if tag else
              'no release in %s, so its default branch' % a.repo))
    for agent in agents(a.agent):
        link(kit, agent)
    write_kit_file(kit)
    if sys.platform != 'darwin':
        print('The kit was tested on a Mac only; on another system, ask your agent to adapt it')
    print(NEXT)


def update(a):
    need_git()
    kit = the_kit(a)
    if not is_kit(kit):
        sys.exit('%s is not the kit' % kit)
    if not (kit / '.git').exists():
        sys.exit('%s is not a git clone: update it the way you installed it' % kit)
    before, was = version(kit), follows(kit)
    git('-C', str(kit), 'fetch', '--quiet', '--tags', 'origin')
    tag = newest_release(kit)
    clean = not git('-C', str(kit), 'status', '--porcelain', '--untracked-files=no')
    # Moving to the release loses nothing only when the clone's commit is part of it.
    behind = tag and asks(kit, 'merge-base', '--is-ancestor', 'HEAD', tag)
    if tag and behind and clean:
        to_release(kit, tag)
    elif was.startswith('branch ') and clean:
        git('-C', str(kit), 'pull', '--ff-only', '--quiet')
    else:
        print('the kit stays at %s: %s' % (was.split(' ', 1)[1], 'it has changed files of yours; '
              'keep them or undo them, then run update again' if not clean else
              'it is not part of the newest release%s' % (' (%s)' % tag if tag else '')))
    now = follows(kit)
    print('the kit in %s: version %s%s, %s%s' % (
        kit, version(kit), '' if version(kit) == before else ' (was %s)' % before, now,
        ' (was %s)' % was if now != was and not now.startswith('commit') else ''))
    if now.startswith('branch ') and tag:
        print('  it moves to the newest release at the next release after this commit')
    for agent in agents(a.agent):
        link(kit, agent)
    write_kit_file(kit)
    addin = home() / 'Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/CadApprenticeRunner'
    if addin.is_dir():
        r = subprocess.run([sys.executable, str(kit / MARKER), 'setup', '--check'], capture_output=True, text=True)
        if r.returncode:
            print('Fusion: the runner add-in is out of date. Ask your agent to check the setup, or run\n'
                  '  python3 %s setup\nand restart Fusion' % (kit / MARKER))
        else:
            print('Fusion: set up for this kit')


def uninstall(a):
    kit = the_kit(a)
    for name, rel, _ in AGENTS.values():
        gone = links_into(kit, home() / rel)
        for p in gone:
            p.unlink()
        if gone:
            print('%s: removed %d skill links' % (name, len(gone)))
    old = read_kit_file()
    if old and same(old, kit):
        kit_file().unlink()
        print('removed kit.txt')
        # The picks go with the kit that kit.txt named; another kit in use keeps them.
        if preferences_file().exists():
            preferences_file().unlink()
            print('removed preferences.json')
    if kit.exists():
        print('Left: the kit folder %s, which may hold your own changes. Delete it yourself; the rest '
              'is in the kit README, § Uninstall' % kit)
    else:
        print('The rest is in the kit README, § Uninstall')


def status(a):
    kit = the_kit(a)
    print('kit: %s, version %s%s%s' % (kit, version(kit), '' if is_kit(kit) else ' (NOT the kit)',
          ', ' + follows(kit) if (kit / '.git').exists() else ''))
    print('kit.txt: %s' % (read_kit_file() or 'not there'))
    for agent, (name, rel, _) in AGENTS.items():
        linked = [s for s in skills(kit)
                  if os.path.realpath(home() / rel / s) == os.path.realpath(kit / 'skills' / s)]
        print('%s: %d of %d skills linked' % (name, len(linked), len(skills(kit))))


def main(argv=None):
    p = argparse.ArgumentParser(prog='cad-apprentice', description=__doc__.split('\n\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    for cmd, fn in (('install', install), ('update', update), ('uninstall', uninstall), ('status', status)):
        s = sub.add_parser(cmd)
        s.set_defaults(fn=fn)
        s.add_argument('--dir', help='the kit folder (install: ~/cad-apprentice; others: the one in kit.txt)')
        if cmd in ('install', 'update'):
            s.add_argument('--agent', choices=['claude', 'codex', 'all'],
                           help='which agents get the skills (default: the ones installed)')
        if cmd == 'install':
            s.add_argument('--repo', default=REPO, help='the git repository to clone (a fork)')
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == '__main__':
    main()
