#!/bin/bash
# Run the Orion boot screen with the real plymouthd inside a virtual X screen
# and take pictures. Root, needs: plymouth plymouth-themes plymouth-label
# plymouth-x11 xvfb x11-apps imagemagick. Only for a test machine or container.
#
#   boot_screen.sh WIDTHxHEIGHT SCENE OUT.png [mode]
#
# scenes: film start progress password typed question message long two many caps update quit
set -u
SIZE=${1:?size}; SCENE=${2:?scene}; OUT=${3:?picture}; MODE=${4:-boot}
NUM=$((90 + RANDOM % 400))
LOG=${ORION_LOG:-/tmp/plymouth-$NUM.log}
ERR=${ORION_ERR:-/tmp/plymouth-$NUM.err}
export DISPLAY=:$NUM
Xvfb :$NUM -screen 0 "${SIZE}x24" -nolisten tcp >/dev/null 2>&1 & XPID=$!
for _ in $(seq 50); do xdpyinfo >/dev/null 2>&1 && break; sleep 0.1; done

rm -f /run/plymouth/pid
# With DISPLAY set plymouthd wants a controlling terminal (/dev/tty): "script" gives
# it one. Its input must stay open (a named pipe opened for reading and writing), at
# end of file plymouthd would spin at 100 % load.
mkfifo "/tmp/plymouth-$NUM.in"; exec 9<>"/tmp/plymouth-$NUM.in"; rm -f "/tmp/plymouth-$NUM.in"
script -qec "plymouthd --no-daemon --debug --debug-file=$LOG --mode=$MODE --no-boot-log \
    '--kernel-command-line=splash quiet plymouth.ignore-serial-consoles' \
    --pid-file=/run/plymouth/pid-test 2>$ERR" /dev/null <&9 >/dev/null 2>&1 & PPID_=$!
for _ in $(seq 50); do plymouth --ping 2>/dev/null && break; sleep 0.1; done
plymouth show-splash
sleep "${ORION_WAIT:-1}"

shot() { import -silent -window root "PNG24:$1"; }

case $SCENE in
    start)    sleep 1.5 ;;
    film)     for n in 01 02 03 04 05 06 07 08 09 10 11 12 13 14 15 16; do shot "${OUT%.png}-$n.png"; done ;;
    progress) sleep 2; plymouth update --status=x; plymouth system-update --progress=62; sleep 2 ;;
    password) plymouth ask-for-password --prompt="Please unlock disk cryptroot:" >/dev/null & sleep 1 ;;
    typed)    plymouth ask-for-password --prompt="Please unlock disk cryptroot:" >/tmp/pw.out & sleep 0.7
              xdotool type --delay 60 "orion12"; sleep 0.8 ;;
    question) plymouth ask-question --prompt="Which user signs in?" >/tmp/q.out & sleep 0.7
              xdotool type --delay 60 "somebody"; sleep 0.8 ;;
    message)  plymouth display-message --text="Checking the file system on /dev/mmcblk0p2: 43%"; sleep 1.2 ;;
    long)     plymouth display-message --text="The file system was not closed cleanly the last time, so it is being checked now. This can take a few minutes on a large card, please do not switch the power off."; sleep 1.2 ;;
    update)   plymouth system-update --progress=37; sleep 2 ;;
    two)      plymouth display-message --text="First message"; plymouth display-message --text="Second message"
              plymouth display-message --text="Third message"; plymouth hide-message --text="Second message"; sleep 1 ;;
    many)     plymouth ask-for-password --prompt="A very long question from a program that does not care about small screens at all, it goes on and on:" >/dev/null & sleep 0.7
              plymouth display-message --text="No key available with this passphrase."; xdotool type --delay 20 "abcdefghijklmnopqrstuvwxyz"; sleep 1 ;;
    caps)     xdotool key Caps_Lock; plymouth ask-for-password --prompt="Password" >/dev/null & sleep 2 ;;
    quit)     sleep 1.5; plymouth quit --retain-splash; sleep 0.6 ;;
esac
shot "$OUT"
plymouth quit 2>/dev/null
sleep 0.3
kill $PPID_ 2>/dev/null; wait $PPID_ 2>/dev/null
kill $XPID 2>/dev/null; wait $XPID 2>/dev/null
if grep -E "Parser error|Execution error" "$ERR" "$LOG"; then echo "SCRIPT ERRORS"; exit 1; fi
echo "ok $SIZE $SCENE $MODE -> $OUT"
