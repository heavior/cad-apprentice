"""Takes still frames and captions from a video, for the research skill, and deletes the video.

  python3 <kit>/tools/research_frames.py <video link or local file> --out DIR --id S07
         [--at 0:12,1:30] [--scenes 0.35] [--max 40]

The video goes into a temp folder (a link is downloaded with yt-dlp, at most 720p, with captions
when there are some; a local file is copied first, so the original stays). ffmpeg picks a frame at
each scene change, plus one at each --at time, at most --max in all. Frames are saved to DIR as
`<id>-f01-0m12s.jpg`, captions as `<id>-captions.txt`. One line per frame is printed, ready for
sources.md. A link must start with http:// or https://. --id is letters, digits, - and _ only. The temp
folder is always deleted. Exit 0 done, 1 nothing to show, 2 a tool is missing or an argument is wrong.
Plain Python, standard library only.
"""
import argparse, glob, os, re, shutil, subprocess, sys, tempfile

sys.dont_write_bytecode = True
SAME_SPOT = 0.5   # seconds: a scene frame this close to a requested time is dropped


def parse_time(text):
    """'1:24' -> 84.0, '1:02:03' -> 3723.0, '84' or '84s' -> 84.0. A ValueError for anything else."""
    text = text.strip().lower()
    text = text[:-1] if text.endswith('s') else text
    parts = text.split(':')
    if not 1 <= len(parts) <= 3 or not all(re.fullmatch(r'\d+(\.\d+)?', p) for p in parts):
        raise ValueError('"%s" is not a time such as 1:24, 1:02:03 or 84' % text)
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    return seconds


def show_time(seconds):
    """84 -> '1:24'."""
    s = int(seconds)
    return '%d:%02d' % (s // 60, s % 60) if s < 3600 else '%d:%02d:%02d' % (s // 3600, s % 3600 // 60, s % 60)


def file_time(seconds):
    """84 -> '1m24s', for file names."""
    s = int(seconds)
    return '%dm%02ds' % (s // 60, s % 60)


def vtt_to_text(vtt):
    """WebVTT -> plain lines `[1:24] words`. Auto-captions repeat each line as it scrolls: repeats go."""
    out, recent, start = [], [], None
    for raw in vtt.splitlines():
        line = raw.strip()
        m = re.match(r'(?:(\d+):)?(\d+):(\d+)[.,]\d+\s*-->', line)
        if m:
            start = int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            continue
        if not line or start is None or line.startswith(('WEBVTT', 'Kind:', 'Language:', 'NOTE')):
            continue
        line = re.sub(r'<[^>]*>', '', line).strip()   # inline timing and style tags
        if not line or line in recent:
            continue
        recent = (recent + [line])[-4:]
        out.append('[%s] %s' % (show_time(start), line))
    return '\n'.join(out) + ('\n' if out else '')


def link_at(url, seconds):
    """A YouTube link that opens at the time, else ''. The time goes before a #part, which the page
    keeps to itself."""
    if not re.search(r'(youtube\.com|youtu\.be)/', url):
        return ''
    url, hash_, part = url.partition('#')
    return url + ('&' if '?' in url else '?') + 't=%ds' % int(seconds) + hash_ + part


def find_ytdlp():
    if shutil.which('yt-dlp'):
        return ['yt-dlp']
    if shutil.which('uvx'):
        return ['uvx', 'yt-dlp']
    return None


def spread(items, keep):
    """Keep `keep` items of a list, evenly spaced, in order."""
    if keep <= 0:
        return []
    if len(items) <= keep:
        return list(items)
    step = (len(items) - 1) / max(keep - 1, 1)
    return [items[int(round(i * step))] for i in range(keep)]


def duration_of(video):
    p = subprocess.run(['ffmpeg', '-hide_banner', '-i', video], capture_output=True, text=True)
    m = re.search(r'Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)', p.stderr)
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0


def scene_times(video, threshold):
    p = subprocess.run(['ffmpeg', '-hide_banner', '-i', video, '-vf',
                        "select='gt(scene,%s)',showinfo" % threshold, '-an', '-f', 'null', '-'],
                       capture_output=True, text=True)
    return [float(t) for t in re.findall(r'pts_time:([\d.]+)', p.stderr)]


def choose_times(scenes, at, duration, limit):
    """The times to take: every --at time, then scene changes thinned to fit; evenly spaced if none."""
    if duration > 0:    # a video whose length is unknown keeps the times asked for
        at = [min(t, max(duration - 0.1, 0)) for t in at]
    at = sorted(set(at))[:limit]
    scenes = [t for t in scenes if all(abs(t - a) > SAME_SPOT for a in at)]
    if not scenes and not at and duration > 0:
        scenes = [duration * (i + 0.5) / limit for i in range(limit)]
    return sorted(at + spread(scenes, limit - len(at)))


def grab(video, seconds, path):
    p = subprocess.run(['ffmpeg', '-hide_banner', '-loglevel', 'error', '-y', '-ss', '%.3f' % seconds, '-i', video,
                        '-frames:v', '1', '-q:v', '2', path], capture_output=True, text=True)
    return p.returncode == 0 and os.path.exists(path)


def download(cmd, url, tmp):
    """Fetch the video and captions into tmp. Returns the video path or None."""
    subprocess.run(cmd + ['--no-playlist', '-f', 'bv*[height<=720]+ba/b[height<=720]/b', '--write-subs',
                          '--write-auto-subs', '--sub-langs', 'en.*,.*-orig', '--sub-format', 'vtt',
                          '-o', os.path.join(tmp, 'video.%(ext)s'), '--ignore-config', '--', url])
    for name in sorted(os.listdir(tmp)):
        if name.startswith('video.') and not name.endswith(('.vtt', '.part', '.ytdl')):
            return os.path.join(tmp, name)
    return None


def write_captions(tmp, path):
    files = sorted(glob.glob(os.path.join(tmp, '*.vtt')))
    parts = []
    for f in files:
        with open(f, encoding='utf-8', errors='replace') as fh:
            text = vtt_to_text(fh.read())
        if text:
            lang = os.path.basename(f).split('.')[-2] if f.count('.') >= 2 else ''
            parts.append(('# captions: %s\n' % lang if len(files) > 1 else '') + text)
    if not parts:
        return False
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('\n'.join(parts))
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description='Still frames and captions from a video; deletes the video.')
    ap.add_argument('source', help='video link or local file')
    ap.add_argument('--out', required=True, help='folder for the frames (research/references)')
    ap.add_argument('--id', required=True, help='source id, e.g. S07')
    ap.add_argument('--at', default='', help='times to always take, e.g. 0:12,1:30')
    ap.add_argument('--scenes', type=float, default=0.35, help='scene change threshold (0-1)')
    ap.add_argument('--max', type=int, default=40, help='most frames to keep')
    a = ap.parse_args(argv)
    try:
        at = [parse_time(t) for t in a.at.split(',') if t.strip()]
    except ValueError as e:
        ap.error('--at: %s' % e)
    if not 0 <= a.scenes <= 1:
        ap.error('--scenes is 0 to 1')
    if not re.fullmatch(r'[A-Za-z0-9_-]+', a.id):
        ap.error('--id is letters, digits, - and _ only, such as S07')

    if not shutil.which('ffmpeg'):
        print('ffmpeg is missing, so nothing was downloaded. Install it (macOS: brew install ffmpeg) and run again.')
        return 2
    local = os.path.isfile(a.source)
    cmd = None
    if not local and not re.match(r'https?://', a.source, re.I):
        print('%s is neither a file nor a link starting with http:// or https://. Nothing was downloaded.' % a.source)
        return 2
    if not local:
        cmd = find_ytdlp()
        if not cmd:
            print('yt-dlp is missing, so nothing was downloaded. Install it (macOS: brew install yt-dlp, '
                  'or pip install yt-dlp) and run again.')
            return 2
    tmp = tempfile.mkdtemp(prefix='research-frames-')
    try:
        if local:
            video = os.path.join(tmp, 'video' + os.path.splitext(a.source)[1])
            shutil.copyfile(a.source, video)
        else:
            video = download(cmd, a.source, tmp)
            if not video:
                print('The download gave no video. Nothing saved.')
                return 1
        duration = duration_of(video)
        times = choose_times(scene_times(video, a.scenes), at, duration, max(a.max, 1))
        os.makedirs(a.out, exist_ok=True)
        rel_base = os.path.dirname(os.path.abspath(a.out))
        saved = 0
        for n, t in enumerate(times, 1):
            path = os.path.join(a.out, '%s-f%02d-%s.jpg' % (a.id, n, file_time(t)))
            if not grab(video, t, path):
                continue
            saved += 1
            line = '%s %s %s' % (a.id, show_time(t), os.path.relpath(path, rel_base))
            link = '' if local else link_at(a.source, t)
            print(line + ('  ' + link if link else ''))
        if write_captions(tmp, os.path.join(a.out, a.id + '-captions.txt')):
            print('%s captions: %s' % (a.id, os.path.relpath(os.path.join(a.out, a.id + '-captions.txt'), rel_base)))
        if not saved:
            print('No frames could be taken.')
            return 1
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    sys.exit(main())
