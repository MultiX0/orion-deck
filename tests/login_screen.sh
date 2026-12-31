#!/bin/bash
# Show the Raspberry Pi login screen (pi-greeter in its own labwc) without lightdm,
# without a screen and without a real login. For the twin only, run as user pi.
#   login_screen.sh WIDTHxHEIGHT OUT.png [text typed into the password field]
# It uses the installed /etc/lightdm/pi-greeter.conf and /etc/xdg/labwc-greeter.
set -u
SIZE=${1:?size}; OUT=${2:?picture}; TYPED=${3:-}
W=$(mktemp -d); export XDG_RUNTIME_DIR=$W/run HOME=${GREETER_HOME:-$W/home}; mkdir -p "$W/run" "$HOME"; chmod 700 "$W/run"
cp -r /etc/xdg/labwc-greeter "$W/labwc"
cat > "$W/fake.py" <<'PY'
import os, struct, subprocess, sys
# the few messages of the lightdm greeter protocol that a login needs
r1, w1 = os.pipe(); r2, w2 = os.pipe()
env = dict(os.environ, LIGHTDM_TO_SERVER_FD=str(w1), LIGHTDM_FROM_SERVER_FD=str(r2))
p = subprocess.Popen(["/usr/sbin/pi-greeter"], env=env, pass_fds=(w1, r2))
os.close(w1); os.close(r2)
i = lambda n: struct.pack(">I", n)
s = lambda t: i(len(t)) + t.encode()
def send(kind, body): os.write(w2, i(kind) + i(len(body)) + body)
def read(n):
    d = b""
    while len(d) < n:
        x = os.read(r1, n - len(d))
        if not x: sys.exit()
        d += x
    return d
seq = 0; user = ""
while True:
    kind, size = struct.unpack(">II", read(8)); body = read(size)
    if kind == 0:                                   # connect
        hints = {"default-session": "rpd-labwc", "hide-users": "false", "show-manual-login": "false", "select-user": "pi"}
        send(7, i(1) + s("1.32.0") + i(len(hints)) + b"".join(s(k) + s(v) for k, v in hints.items()))
    elif kind == 1:                                 # authenticate: ask for the password
        seq = struct.unpack(">I", body[:4])[0]; n = struct.unpack(">I", body[4:8])[0]; user = body[8:8 + n].decode()
        send(1, i(seq) + s(user) + i(1) + i(1) + s("Password: "))
    elif kind == 3:                                 # answer: always wrong
        send(2, i(seq) + s(user) + i(7))
PY
sed -i "s#^/usr/sbin/pi-greeter.*#python3 $W/fake.py > $W/greeter.log 2>\&1 \&#; /kanshi/d; /sbtest/d" "$W/labwc/autostart"
dbus-daemon --session --address="unix:path=$W/run/bus" --fork --nopidfile; export DBUS_SESSION_BUS_ADDRESS=unix:path=$W/run/bus
env -u WAYLAND_DISPLAY WLR_BACKENDS=headless WLR_RENDERER=pixman WLR_LIBINPUT_NO_DEVICES=1 WLR_HEADLESS_OUTPUTS=1 LANG=en_GB.UTF-8 \
    /usr/bin/labwc -C "$W/labwc/" > "$W/labwc.log" 2>&1 & L=$!
export WAYLAND_DISPLAY=wayland-0
for _ in $(seq 40); do wlr-randr >/dev/null 2>&1 && break; sleep .2; done
wlr-randr --output "$(wlr-randr | awk 'NR==1{print $1}')" --custom-mode "$SIZE"; sleep "${GREETER_WAIT:-4}"
[ -n "$TYPED" ] && { wtype "$TYPED"; sleep 0.7; }
grim "$OUT"; echo "ok $OUT"; grep -v "^$" "$W/greeter.log" | head -"${GREETER_LOG:-8}"
kill $L; sleep 0.5
