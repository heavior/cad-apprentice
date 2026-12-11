"""Install the kit and its skills for agents that read skill folders: Codex, Claude Code and others.

Run it straight from GitHub, with nothing to install first but uv and git:

  uvx --from git+https://github.com/heavior/cad-apprentice cad-apprentice install

install    clones the kit into a folder (~/cad-apprentice unless --dir), links each of its skills into
           each agent's skills folder, and writes the kit's folder to kit.txt, where the skills and
           Fusion find it. It installs nothing inside Fusion or OpenSCAD: that is the agent's
           cad-apprentice-setup skill, which asks first. Run again, it changes only what is missing.
update     pulls the kit's latest version (git pull --ff-only) and links any new skill.
uninstall  removes the skill links into the kit, and kit.txt if it names the kit. It leaves the kit
           folder, which may hold your own changes: delete it yourself.
status     says where the kit is, its version, and which skills are linked where.

--agent claude, codex or all picks the agents; without it, each agent whose folder is there
(~/.claude, ~/.codex), and Codex's folder when none is. Claude Code is left out when the kit's
Claude Code plugin is installed, since the plugin already gives it the skills. --repo installs a
fork. It uses only Python's standard library, so uvx has nothing else to fetch.
"""
import argparse, json, os, shutil, subprocess, sys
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
        '  Set up cad-apprentice for [OpenSCAD | Fusion 360] and check that it works.')


def home():
    return Path.home()


def kit_file():
    # The same file Fusion's setup writes and the skills read: the kit's folder, one line.
    return home() / 'Library' / 'Application Support' / 'cad-apprentice' / 'kit.txt'


def is_kit(folder):
    return (Path(folder) / MARKER).is_file()


def version(kit):
    try:
        return json.loads((Path(kit) / '.claude-plugin' / 'plugin.json').read_text())['version']
    except (OSError, ValueError, KeyError):
        return 'unknown'


def skills(kit):
    return sorted(p.parent.name for p in (Path(kit) / 'skills').glob('*/SKILL.md'))


def plugin_installed():
    """True when Claude Code has the kit's plugin marketplace, so it gets the skills from the plugin."""
    try:
        known = json.loads((home() / '.claude' / 'plugins' / 'known_marketplaces.json').read_text())
    except (OSError, ValueError):
        return False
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


def points_into_a_kit(link):
    """True for a link to a skill folder inside a kit: one this installer made, safe to replace."""
    target = Path(os.path.realpath(link))
    return target.parent.name == 'skills' and is_kit(target.parent.parent)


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
    print('%s, %s: %d linked, %d already linked' % (name, folder, len(made), len(kept)))
    for skill in left:
        print('  left %s alone: it is there from another install. The skill still finds this kit '
              'through kit.txt; remove that copy (for example `npx skills remove %s`) and run this '
              'again to link this one' % (folder / skill, skill))
    return made


def write_kit_file(kit):
    f = kit_file()
    old = f.read_text().strip() if f.is_file() else None
    if old == str(kit):
        print('kit.txt: %s' % kit)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name('kit.txt.tmp')
    tmp.write_text(str(kit) + '\n')
    os.replace(tmp, f)
    print('kit.txt: %s (was %s)' % (kit, old or 'not there'))
    if old and is_kit(old):
        print('  Fusion used the kit in %s until now. If you use Fusion, ask your agent to check the '
              'setup, so Fusion runs this kit' % old)


def git(*args):
    r = subprocess.run(['git', *args], capture_output=True, text=True)
    if r.returncode:
        sys.exit('git %s failed:\n%s' % (' '.join(args), (r.stderr or r.stdout).strip()))
    return r.stdout.strip()


def need_git():
    if not shutil.which('git'):
        sys.exit('git is not installed. On a Mac, `xcode-select --install` installs it; then run this again')


def the_kit(a):
    """The kit's folder: --dir, else the one in kit.txt."""
    if a.dir:
        return Path(a.dir).expanduser().resolve()
    f = kit_file()
    if f.is_file():
        return Path(f.read_text().strip())
    sys.exit('no kit found: kit.txt is not there. Name the kit with --dir, or run install')


def install(a):
    need_git()
    kit = Path(a.dir or home() / 'cad-apprentice').expanduser().resolve()
    if is_kit(kit):
        print('the kit is already in %s (version %s); `update` gets the latest' % (kit, version(kit)))
    elif kit.exists() and (not kit.is_dir() or any(kit.iterdir())):
        sys.exit('%s is there and is not the kit. Pick another folder with --dir' % kit)
    else:
        print('cloning %s into %s' % (a.repo, kit))
        git('clone', '--quiet', a.repo, str(kit))
        if not is_kit(kit):
            sys.exit('%s has no %s: is %s the kit?' % (kit, MARKER, a.repo))
        print('the kit, version %s' % version(kit))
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
    before = version(kit)
    git('-C', str(kit), 'pull', '--ff-only', '--quiet')
    print('the kit in %s: version %s%s' % (kit, version(kit), '' if version(kit) == before else ' (was %s)' % before))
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
    for agent in AGENTS:
        name, rel, _ = AGENTS[agent]
        gone = []
        for skill in skills(kit):
            dest = home() / rel / skill
            if dest.is_symlink() and os.path.realpath(dest) == os.path.realpath(kit / 'skills' / skill):
                dest.unlink()
                gone.append(skill)
        if gone:
            print('%s: removed %d skill links' % (name, len(gone)))
    f = kit_file()
    if f.is_file() and f.read_text().strip() == str(kit):
        f.unlink()
        print('removed kit.txt')
    print('Left: the kit folder %s, which may hold your own changes. Delete it yourself; the rest is '
          'in the kit README, § Uninstall' % kit)


def status(a):
    kit = the_kit(a)
    print('kit: %s, version %s%s' % (kit, version(kit), '' if is_kit(kit) else ' (NOT the kit)'))
    f = kit_file()
    print('kit.txt: %s' % (f.read_text().strip() if f.is_file() else 'not there'))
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
