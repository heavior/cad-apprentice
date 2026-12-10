"""Run a program so that, if it crashes, the Mac's "quit unexpectedly" box never pops up.

    python3 nocrash.py /path/to/openscad args...      (a python3 from python.org or Homebrew, not Apple's)

Why: OpenSCAD on the Mac sometimes crashes as it starts (a segfault in localeconv_l: its locale setup
races a Qt thread that checks the app's code signature; seen 6 times on 2026-12-10). scad.py already
runs a crashed call once more, but each crash also put up macOS's "OpenSCAD quit unexpectedly" box on
the person's screen, in the middle of their work.

How: macOS's crash reporter hears of a crash through the crashed task's Mach exception port, and a
child inherits its parent's ports through fork and exec. This small process takes EXC_CRASH and
EXC_CORPSE_NOTIFY on a port of its own, starts the program, and answers each crash message "handled",
so the crash reporter never hears of it: no box and no report in ~/Library/Logs/DiagnosticReports.
Checked 2026-12-10 on macOS 26.6.2 (arm64): a test app that crashes put up the box on its own and
none under this wrapper, and OpenSCAD killed with SIGSEGV mid-render left no report.

It is its own process, not code in scad.py, so a crash of the Python that runs the kit is still
reported as usual, and this can never hang it.

Exit code: the program's own; 128 + the signal when the program died of one (as a shell reports it),
with one line on stderr. On anything but a Mac, or if the port can't be set, it just runs the program.

Run it with a Python from python.org or Homebrew. Apple's own python3 (/usr/bin/python3, from Xcode or
the Command Line Tools) is a guarded system program: macOS kills it, with a crash report, when it sets
its crash ports. Under it the wrapper says so and runs the program as it is. scad.py picks a Python
that isn't Apple's for the wrapper, and runs OpenSCAD without it when it finds none.
"""
import ctypes, ctypes.util, os, platform, signal, struct, subprocess, sys, threading

EXC_MASK = (1 << 10) | (1 << 13)          # EXC_MASK_CRASH | EXC_MASK_CORPSE_NOTIFY
BEHAVIOR = 1 | 0x80000000                # EXCEPTION_DEFAULT | MACH_EXCEPTION_CODES
RAISE_ID = 2405                          # mach_exception_raise; the reply's id is this + 100

# Apple's own Pythons (/usr/bin/python3 is Xcode's or the Command Line Tools') are guarded system programs:
# the kernel kills one that sets its crash ports (EXC_GUARD), and that leaves a crash report. Never try there.
APPLE = ('/usr/bin/', '/System/', '/Library/Developer/CommandLineTools/')


def apple_python(exe=None):
    """True for Apple's own python3: this one, or the program at exe (judged by its real path alone)."""
    paths = [os.path.realpath(exe)] if exe else [os.path.realpath(sys.executable or ''), sys.base_prefix]
    return any(x.startswith(APPLE) or '.app/Contents/Developer/' in x for x in paths if x)


def _take_crashes():
    # Point this task's crash ports at a port of our own and answer on it in a thread. False if not possible.
    if sys.platform != 'darwin':
        return False
    if apple_python():
        sys.stderr.write("nocrash: Apple's own python3 can't hold crashes back; running %s as it is. Run nocrash.py "
                         "with another Python (one from python.org or Homebrew)\n"
                         % os.path.basename(sys.argv[1] if len(sys.argv) > 1 else 'the program'))
        return False
    try:
        lib = ctypes.CDLL(ctypes.util.find_library('System'))
        task = ctypes.c_uint.in_dll(lib, 'mach_task_self_').value
        port = ctypes.c_uint(0)
        if lib.mach_port_allocate(task, 1, ctypes.byref(port)) != 0:               # MACH_PORT_RIGHT_RECEIVE
            return False
        if lib.mach_port_insert_right(task, port, port, 20) != 0:                  # MACH_MSG_TYPE_MAKE_SEND
            return False
        flavor = 5 if platform.machine() == 'arm64' else 13                         # THREAD_STATE_NONE
        if lib.task_set_exception_ports(task, EXC_MASK, port, BEHAVIOR, flavor) != 0:
            return False
    except (OSError, AttributeError, ValueError):
        return False

    def serve():
        buf = ctypes.create_string_buffer(1024)
        while True:
            if lib.mach_msg(buf, 2, 0, 1024, port, 0, 0) != 0:                      # MACH_RCV_MSG
                continue
            _bits, _size, remote, _local, _voucher, mid = struct.unpack_from('<6I', buf, 0)
            if mid == RAISE_ID:
                # The message carries send rights to the crashed thread and task: give them back.
                for off in (28, 40):
                    lib.mach_port_deallocate(task, struct.unpack_from('<I', buf, off)[0])
            # Reply: header (move the send-once right back), NDR record, KERN_SUCCESS.
            reply = ctypes.create_string_buffer(
                struct.pack('<6I', 18, 36, remote, 0, 0, mid + 100) + bytes([0, 0, 0, 0, 1, 0, 0, 0]) +
                struct.pack('<i', 0), 36)
            lib.mach_msg(reply, 1, 36, 0, 0, 0, 0)                                    # MACH_SEND_MSG

    threading.Thread(target=serve, daemon=True).start()
    return True


def main(argv):
    if not argv:
        raise SystemExit('usage: nocrash.py program [args...]')
    held = _take_crashes()
    p = subprocess.Popen(argv)
    # Ctrl-C and a plain kill reach this process; pass them on so the program never runs on alone.
    for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(s, lambda n, _f: p.send_signal(n))
    code = p.wait()
    if code < 0:
        name = signal.Signals(-code).name if -code in signal.valid_signals() else str(-code)
        sys.stderr.write('nocrash: %s died of %s%s\n' % (os.path.basename(argv[0]), name,
                                                        '; the Mac crash box was held back' if held else ''))
        return 128 - code
    return code


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
