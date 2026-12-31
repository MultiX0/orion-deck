#!/usr/bin/env python3
"""Check a Plymouth script theme without starting Plymouth.

    python3 tools/lint_plymouth.py system/plymouth/orion     exit code 0 = clean

Plymouth ignores most mistakes silently (an unknown function or name is simply
"nothing"), so this finds: unknown functions and names, wrong brackets, missing
pictures, functions of newer Plymouth versions that are used without a test,
fonts that do not exist in an initramfs, pictures Plymouth cannot read well and
mistakes in the .plymouth file that make the initramfs hook skip the theme.
"""
import os
import re
import struct
import sys

WORDS = {"if", "else", "while", "do", "for", "fun", "return", "break", "continue",
         "NULL", "INFINITY", "NAN", "global", "local", "this", "extends"}
API = {
    "Image": {"Text"},
    "Window": {"GetWidth", "GetHeight", "GetX", "GetY",
               "SetBackgroundTopColor", "SetBackgroundBottomColor"},
    "Math": {"Abs", "Min", "Max", "Clamp", "Pi", "Cos", "Sin", "Tan", "ATan2", "Sqrt",
             "Int", "Random"},
    "Plymouth": {"SetRefreshFunction", "SetRefreshRate", "SetBootProgressFunction",
                 "SetRootMountedFunction", "SetKeyboardInputFunction",
                 "SetUpdateStatusFunction", "SetDisplayNormalFunction",
                 "SetDisplayPasswordFunction", "SetDisplayQuestionFunction",
                 "SetDisplayPromptFunction", "SetDisplayHotplugFunction",
                 "SetValidateInputFunction", "SetDisplayMessageFunction",
                 "SetHideMessageFunction", "SetMessageFunction", "SetQuitFunction",
                 "GetCapslockState", "GetMode", "SetSystemUpdateFunction"},
}
# not in every version that is still in use: test before the call
NEWER = {"SetRefreshRate", "SetDisplayPromptFunction", "SetDisplayHotplugFunction",
         "SetValidateInputFunction", "SetHideMessageFunction", "GetCapslockState",
         "SetSystemUpdateFunction"}
METHODS = {"GetWidth", "GetHeight", "Scale", "Rotate", "Crop", "Tile", "SetImage", "SetX",
           "SetY", "SetZ", "SetPosition", "SetOpacity", "GetX", "GetY", "GetZ",
           "GetOpacity", "GetImage", "Length", "CharAt", "SubString"}
CLASSES = {"Image", "Sprite", "String", "Window", "Math", "Plymouth"}
TOKEN = re.compile(r'''(?P<skip>\s+|\#[^\n]*|//[^\n]*|/\*.*?\*/)|(?P<str>"(?:\\.|[^"\\])*")|
    (?P<num>\d+\.?\d*)|(?P<id>[A-Za-z_]\w*)|(?P<op>\+\+|--|[-+*/%|&<>=!]=|\|\||&&|[-+*/%<>=!|&(){}\[\].,;?:])''',
                   re.X | re.S)


def tokens(text, bad):
    pos, out = 0, []
    while pos < len(text):
        m = TOKEN.match(text, pos)
        line = text.count("\n", 0, pos) + 1
        if not m:
            bad(line, "unreadable character %r" % text[pos])
            return out
        if m.lastgroup != "skip":
            out.append((m.lastgroup, m.group(), line))
        pos = m.end()
    return out


def lint_script(path, given, bad):
    text = open(path, encoding="utf-8").read()
    toks = tokens(text, bad)
    stack = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for _, v, line in toks:
        if v in "([{" and len(v) == 1:
            stack.append((v, line))
        elif v in pairs:
            if not stack or stack.pop()[0] != pairs[v]:
                bad(line, "bracket %s does not fit" % v)
                return
    if stack:
        bad(stack[-1][1], "bracket %s is never closed" % stack[-1][0])
        return

    functions = {toks[i + 1][1] for i, t in enumerate(toks[:-1])
                 if t[1] == "fun" and toks[i + 1][0] == "id"}
    # split into the top level and the bodies of the functions
    top, bodies, i = [], [], 0
    while i < len(toks):
        if toks[i][1] == "fun":
            name = toks[i + 1][1] if toks[i + 1][0] == "id" else "(nameless)"
            while toks[i][1] != "(":
                i += 1
            params = set()
            while toks[i][1] != ")":
                if toks[i][0] == "id":
                    params.add(toks[i][1])
                i += 1
            while toks[i][1] != "{":
                i += 1
            depth, start = 0, i
            while True:
                depth += {"{": 1, "}": -1}.get(toks[i][1], 0)
                i += 1
                if depth == 0:
                    break
            bodies.append((name, params, toks[start:i]))
        else:
            top.append(toks[i])
            i += 1

    def assigned(body):
        """Names that get a value here: x = ..., x.y = ..., x[1] = ..., x++."""
        names = set()
        for k, (kind, v, _) in enumerate(body):
            if kind != "id" or v in WORDS or (k and body[k - 1][1] == "."):
                continue
            j = k + 1
            while j < len(body) and body[j][1] in (".", "["):
                if body[j][1] == ".":
                    j += 2
                else:
                    depth = 0
                    while True:
                        depth += {"[": 1, "]": -1}.get(body[j][1], 0)
                        j += 1
                        if depth == 0:
                            break
            if j < len(body) and body[j][1] in ("=", "++", "--", "+=", "-=", "*=", "/=", "|="):
                names.add(v)
        return names

    globals_ = assigned(top) | functions | given
    called = set()

    def check(body, known, where):
        have = set(known)
        plain = {t[1] for t, n in zip(body, body[1:]) if t[0] == "id" and n[1] == "="} | params_of.get(where, set())
        for k, (kind, v, line) in enumerate(body):
            before = body[k - 1][1] if k else ""
            after = body[k + 1][1] if k + 1 < len(body) else ""
            if kind != "id" or v in WORDS:
                continue
            if before == ".":
                owner = body[k - 2][1]
                if owner in API:
                    if v not in API[owner]:
                        bad(line, "%s.%s does not exist" % (owner, v))
                    elif owner == "Plymouth" and v in NEWER and after == "(":
                        guard = "Plymouth.%s" % v
                        near = "".join(t[1] for t in body[max(0, k - 60):k - 2])
                        if guard not in near:
                            bad(line, "%s is newer, test it with if (%s) first" % (guard, guard))
                elif after == "(" and v not in METHODS:
                    bad(line, "unknown method .%s ()" % v)
                continue
            if after == "(" and v not in CLASSES:
                called.add(v)
                if v not in functions:
                    bad(line, "function %s () is not defined" % v)
                continue
            if v in functions:
                called.add(v)
            if after == "." and v not in globals_ and v not in CLASSES and v not in plain:
                bad(line, "%s is not a name of the top level, its value is lost after %s" % (v, where))
                plain.add(v)
            if v not in have and v not in CLASSES:
                bad(line, "%s is used in %s before it has a value" % (v, where))
                have.add(v)

    params_of = {"%s ()" % n: p for n, p, _ in bodies}
    check(top, globals_, "the top level")
    for name, params, body in bodies:
        check(body, globals_ | params | assigned(body), "%s ()" % name)
    for name in sorted(functions - called):
        bad(0, "function %s () is never used" % name)

    # pictures: literal names and names that end with a number
    folder = os.path.dirname(path)
    sizes = [int(x) for x in re.findall(r"SIZES\[\d+\]\s*=\s*(\d+)", text)]
    for name in re.findall(r'Image \("([^"]+\.png)"\)', text):
        if not os.path.exists(os.path.join(folder, name)):
            bad(0, "picture %s is missing" % name)
    limit = int((re.findall(r"LARGEST_GLOW = (\d+)", text) or [10 ** 6])[0])
    for name in set(re.findall(r'Image \("([\w-]+-)" \+', text)):
        for n in sizes:
            if name.startswith("glow") and n > limit:
                continue
            if not os.path.exists(os.path.join(folder, "%s%d.png" % (name, n))):
                bad(0, "picture %s%d.png is missing" % (name, n))
    for font in re.findall(r'"([A-Z][\w ]*?) "\s*\+\s*pixels', text):
        if font not in ("Sans", "Monospace"):
            bad(0, "font %s does not exist in an initramfs, use Sans" % font)


def lint_png(path, bad):
    head = open(path, "rb").read(33)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        bad(0, "is not a PNG picture")
        return
    w, h, bits, colour, _, _, lace = struct.unpack(">IIBBBBB", head[16:29])
    if bits != 8 or colour not in (2, 6):
        bad(0, "should be 8 bit RGB or RGBA (is %d bit, type %d)" % (bits, colour))
    if lace:
        bad(0, "is interlaced")
    if w * h > 1500 * 1500:
        bad(0, "is very large (%dx%d)" % (w, h))


def main():
    folder = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
    name = os.path.basename(folder)
    problems = []

    def reporter(where):
        return lambda line, what: problems.append("%s%s: %s" % (where, ":%d" % line if line else "", what))

    conf = os.path.join(folder, name + ".plymouth")
    given = set()
    if not os.path.exists(conf):
        problems.append("%s.plymouth is missing (it must have the name of the folder)" % name)
    else:
        bad, text = reporter(name + ".plymouth"), open(conf, encoding="utf-8").read()
        if not re.search(r"^ModuleName=script$", text, re.M):
            bad(0, "needs the line ModuleName=script without blanks, the initramfs hook reads it")
        if len(re.findall(r"ImageDir *= *", text)) != 1:
            bad(0, "needs exactly one ImageDir line, the initramfs hook reads it")
        for key in ("ImageDir", "ScriptFile"):
            m = re.search(r"^%s=(.*)$" % key, text, re.M)
            if not m or not m.group(1).startswith("/usr/share/plymouth/themes/"):
                bad(0, "%s must be inside /usr/share/plymouth/themes" % key)
        section = text.split("[script-env-vars]")
        if len(section) > 1:
            given = set(re.findall(r"^(\w+)=", section[1], re.M))
    for f in sorted(os.listdir(folder)):
        path = os.path.join(folder, f)
        if f.endswith(".script"):
            lint_script(path, given, reporter(f))
        elif f.endswith(".png"):
            lint_png(path, reporter(f))
    for p in problems:
        print(p)
    print("%s: %s" % (name, "%d problems" % len(problems) if problems else "clean"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
