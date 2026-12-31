#!/bin/bash
# Installs Orion on an empty system and takes it off again: run.sh pi5|pi4|line|units
# Only for a container that is thrown away afterwards: debian:13 on arm64, as root, with the repository at /src.
# "line" runs the line of the README, so it tests what is online. The others test the files in /src.
set -eo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq curl git procps python3-pyte sudo systemd > /dev/null

useradd -m -s /bin/bash sam
echo 'sam ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/sam
sam() { sudo -u sam -H --preserve-env=ORION_SOURCE "$@"; }
answer() { sam python3 /src/tests/install/keys.py "$1" "$2"; }
must() { echo "check: $*"; "$@" || { echo "FAILED: $*"; exit 1; }; }
has() { grep -qF -- "$2" "$1"; }
hasnt() { ! has "$1" "$2"; }
dive() { dpkg-query -W -f '${Status}' orion-dive 2> /dev/null | grep -q '^install ok'; }
nodive() { ! dive; }

if [ "$1" = line ]; then
    sam bash -c 'curl -fsSL https://raw.githubusercontent.com/MultiX0/orion-deck/main/install.sh | bash -s -- --yes'
    must test -x /home/sam/.local/bin/orion
    exit
fi

# A copy that reads the name of the board from /board, with the two boot files and the tools of a Raspberry Pi.
cp -r /src /work
cd /work
grep -rl '/proc/device-tree/model' install.sh lib | xargs sed -i 's#/proc/device-tree/model#/board/model#g'
rm -rf .git
git init -q -b main
git add -A
git -c user.name=test -c user.email=test@localhost commit -q -m test
git config uploadpack.allowFilter true
git config --system --add safe.directory '*'
chmod -R a+rX /work
export ORION_SOURCE=file:///work
line='curl -fsSL file:///work/install.sh | bash'

mkdir -p /board /boot/firmware
printf '# mine\ndtparam=audio=on\n' > /boot/firmware/config.txt
echo 'console=tty1 root=/dev/mmcblk0p2' > /boot/firmware/cmdline.txt
printf '[all]\nBOOT_ORDER=0xf461\n' > /board/eeprom
printf '#!/bin/sh\nif [ "$1" = --apply ]; then cp "$2" /board/eeprom; else cat /board/eeprom; fi\n' > /usr/bin/rpi-eeprom-config
printf '#!/bin/sh\n' > /usr/bin/rpi-eeprom-update
chmod +x /usr/bin/rpi-eeprom-*
cp /boot/firmware/config.txt /board/config.before
config=/boot/firmware/config.txt orion=/home/sam/.local/bin/orion

case $1 in
pi5)
    printf 'Raspberry Pi 5 Model B Rev 1.1\0' > /board/model
    answer 80x24 "$line -s -- --dry-run" << 'X'
Which Raspberry=enter
What should Orion=enter
Lower the speed=enter
Install Orion Dive=enter
Which wallpapers=enter
X
    must cmp $config /board/config.before
    answer 100x30 "$line" << 'X'
Which Raspberry=enter
What should Orion=enter
Lower the speed=up enter
Install Orion Dive=up enter
Which wallpapers=enter
X
    cat $config /board/eeprom
    must has $config arm_freq=1500
    must has /board/eeprom PSU_MAX_CURRENT
    must dive
    sam $orion check || true
    sam $orion dive off
    must nodive
    sam $orion dive
    must dive
    sam bash /home/sam/.local/share/orion/install.sh uninstall --yes
    must hasnt $config arm_freq=1500
    must hasnt /board/eeprom PSU_MAX_CURRENT
    must has $config dtparam=audio=on
    must nodive
    ;;
pi4)
    printf 'Raspberry Pi 4 Model B Rev 1.5\0' > /board/model
    answer 60x20 "$line -s -- --dry-run" << 'X'
Which Raspberry=enter
What should Orion=enter
Install Orion Dive=enter
Which wallpapers=enter
X
    sam bash -c "$line -s -- --yes"
    must hasnt $config arm_freq=1500
    must nodive
    sam bash /home/sam/.local/share/orion/install.sh --yes --add dive
    must dive
    ;;
units)
    apt-get install -y -qq python3-pil shellcheck > /dev/null
    must python3 tests/test_orion_root.py
    must python3 tests/test_powerbank.py
    must sam bash /work/tests/test_lib.sh
    must shellcheck -S warning -x -P lib install.sh lib/*.sh lib/modules/*.sh bin/orion
    ;;
esac
