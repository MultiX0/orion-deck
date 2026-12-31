"""Runs a command in a terminal of its own and answers its questions like a person: keys.py COLSxROWS COMMAND

The answers come from stdin, one per line, as "words on the screen=keys". Prints every question as it looked.
Needs python3-pyte. Ends with 0 when every answer was used and the command succeeded.
"""
import fcntl, os, pty, re, select, struct, sys, termios, time

import pyte

KEYS = {"enter": "\r", "up": "\x1b[A", "down": "\x1b[B", "space": " "}
LONGEST = 900  # seconds

cols, rows = map(int, sys.argv[1].split("x"))
answers = [line.rstrip("\n").split("=", 1) for line in sys.stdin if "=" in line]
screen = pyte.Screen(cols, rows)
stream = pyte.ByteStream(screen)

pid, fd = pty.fork()
if pid == 0:
    os.environ["TERM"] = "xterm"
    os.execvp("bash", ["bash", "-c", sys.argv[2]])
fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

said, given, end = b"", 0, time.time() + LONGEST
while time.time() < end:
    if select.select([fd], [], [], 0.4)[0]:
        try:
            data = os.read(fd, 65536)
        except OSError:  # the command has ended
            break
        if not data:
            break
        said += data
        stream.feed(data)
        continue
    shown = "\n".join(line.rstrip() for line in screen.display).rstrip()
    if given < len(answers) and answers[given][0] in shown:
        print(f"---- {answers[given][0]}: {answers[given][1]}\n{shown}", flush=True)
        for key in answers[given][1].split():
            os.write(fd, KEYS[key].encode())
            time.sleep(0.3)
        given += 1

code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
text = re.sub(r"\x1b\[\?1049h.*?\x1b\[\?1049l", "", said.decode("utf8", "replace"), flags=re.S)  # without the questions
text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)
print("---- the rest\n" + "\n".join(line.rstrip("\r").split("\r")[-1] for line in text.split("\n"))[-6000:])
print(f"---- ended with {code}, {given} of {len(answers)} questions answered")
sys.exit(code or given != len(answers))
