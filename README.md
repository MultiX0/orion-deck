<p align="center">
  <img src="docs/pictures/hero.jpg" alt="The Orion deck, and behind it its parts as a line drawing">
</p>

<h1 align="center">Orion Deck</h1>

<p align="center">
  A Linux handheld to print and build yourself: Raspberry Pi 4 or 5, five inch touch screen, keyboard, battery.<br>
  This repository holds all of it: the case, the drawings, the power, and the desktop that runs on it.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/release-alpha-a8ccd8?style=flat-square&labelColor=16161c" alt="Release: alpha">
  <img src="https://img.shields.io/badge/Raspberry%20Pi-4%20and%205-a8ccd8?style=flat-square&labelColor=16161c" alt="Raspberry Pi 4 and 5">
  <img src="https://img.shields.io/badge/case-160%20x%20155%20x%2044%20mm-a8ccd8?style=flat-square&labelColor=16161c" alt="Case, 160 x 155 x 44 mm">
  <img src="https://img.shields.io/badge/print-195%20g%2C%20no%20supports-a8ccd8?style=flat-square&labelColor=16161c" alt="195 grams, printed without supports">
  <img src="https://img.shields.io/badge/licence-MIT-a8ccd8?style=flat-square&labelColor=16161c" alt="MIT licence">
</p>

<p align="center">
  <a href="https://deck.joinorion.io/"><b>Build it step by step in 3D</b></a>
</p>

| The deck | The desktop |
|---|---|
| [What it is made of](#the-deck) | [Install it](#get-it-running) |
| [Case, files and guides](#build-one) | [Orion Dive on the deck](#orion-dive) |
| [Power button](#with-a-power-button) | [Settings](#settings) |
| [Power from a power bank](docs/power-bank.md) | [Trouble](#trouble) |

This is an **alpha**: it works, and things can still break or change. If something does not work, please open an
[issue](https://github.com/MultiX0/orion-deck/issues). The files of a version lie under [releases](https://github.com/MultiX0/orion-deck/releases).

## The deck

<p align="center"><img src="docs/pictures/deck.jpg" alt="The Orion deck from the front, from the left with its USB ports, and from the back"></p>

| | |
|---|---|
| **Computer** | Raspberry Pi 5 with the Active Cooler, or Raspberry Pi 4; four USB ports on the left side |
| **Screen** | five inch touch screen, 800x480 |
| **Keyboard** | 66 keys in thumb size, touchpad, direction pad |
| **Battery** | Anker 533, 10000 mAh, charged through a USB-C socket in the bottom edge |
| **Case** | six printed parts, 15 screws, no supports, no glue |

### Build one

[**hardware**](hardware/README.md) has the files for the printer, the shapes for CAD programs, the list of parts, the settings for the print and the
steps to put it together. The [website](https://deck.joinorion.io/) shows every step in 3D, for a Raspberry Pi 4 or 5, with or without the
power button, and has all files to download.

| Guide, a PDF with a picture for every step | | |
|---|---|---|
| **Assembly** | [English](hardware/guide/assembly-en.pdf) | [Arabic](hardware/guide/assembly-ar.pdf) |
| **Power button** | [English](hardware/guide/power-button-en.pdf) | [Arabic](hardware/guide/power-button-ar.pdf) |

<p align="center"><a href="hardware/README.md"><img src="hardware/drawings/2-parts.jpg" alt="Drawing of the deck taken apart, with nine numbered parts"></a></p>

| Drawings | |
|---|---|
| <a href="hardware/drawings/1-general-view.svg"><img src="hardware/drawings/1-general-view.jpg" alt="General view"></a> | <a href="hardware/drawings/3-inside.svg"><img src="hardware/drawings/3-inside.jpg" alt="Inside"></a> |
| <a href="hardware/drawings/4-printed-parts.svg"><img src="hardware/drawings/4-printed-parts.jpg" alt="Printed parts"></a> | <a href="hardware/drawings/5-wireframe.svg"><img src="hardware/drawings/5-wireframe.jpg" alt="Wireframe"></a> |

### With a power button

The deck has no button of its own: you shut it down from the menu, and it starts when the charger goes in. A second version of the back half has a place for
a small push button in the top edge. One press starts the deck, and while it runs, a press opens the power menu. Only this one part is printed anew,
all others stay the same. The button needs two wires: to the pins of a Raspberry Pi 4, or to the button contacts (J2) of a Raspberry Pi 5.

- Guide: [English](hardware/guide/power-button-en.pdf), [Arabic](hardware/guide/power-button-ar.pdf)
- [Files for the printer, wiring and sizes](hardware/power-button/README.md)

I checked this version in the 3D model and in the slicer. It has not been printed yet, so print it with a bit of care and tell me how it went.

### Power

The Raspberry Pi 5 wants 5 volts, and what arrives from this power bank is 4.7. So the deck asks the bank for 5.3, in the charging language of a phone, over
the data wires of an ordinary cable. No extra parts. [**The whole story**](docs/power-bank.md), with the measurements and what did not work.

## The desktop

Orion is also the desktop of the deck: a floating dock, a launcher, 32 wallpapers and a window for every setting. It is a layer on top of the system you
already have and gives everything the same dark look, from the start screen to the terminal. Your programs, your files and the system itself stay as they are.

You do not need the deck for it. It runs on other computers with Linux and fits a large monitor as well: see [devices](#devices) and
[distributions](#distributions).

## Get it running

1. **Open a terminal** on the desktop and paste this line:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/MultiX0/orion-deck/main/install.sh | bash
   ```

2. **Answer its questions** with the arrow keys and Enter:
   - which Raspberry Pi you have. It looks by itself and has the right line chosen already;
   - which parts you want. Enter takes all of them;
   - on a Raspberry Pi 5, whether it should lower the speed and use the [power bank method](#power-bank). It explains both before you choose Yes or No;
   - whether [Orion Dive](#orion-dive) should come along.
3. **Watch.** The desktop changes while it works.

To take all of it back: `orion uninstall`.

Start it as yourself, without `sudo`. Only the start screen, the login screen, the text console, the power bank and Orion Dive need your password.
The download is about 16 MB; the 4K wallpapers stay on the server until you ask for them.

## Orion Dive

[Orion Dive](https://github.com/MultiX0/orion-dive) controls your other computers from the deck: you say what should happen, see their screen live and take
over with a finger whenever you like. It is a program of its own, also an alpha. On a deck it comes and opens with one command:

```bash
orion dive          # the first time it installs it, later it opens it; "orion dive off" removes it
```

The installer above asks about it as well. The finished package is for 64 bit ARM with Raspberry Pi OS or Debian 13, or Ubuntu 24.04. For Windows and
Android there are files on [its page](https://dive.joinorion.io/).

## A look around

### The dock

It floats at the bottom, and the icons grow under the pointer. Five styles, four edges, any size. On a small screen it steps
aside for a maximised window and comes back when you touch the edge.

<p align="center"><img src="docs/pictures/dock.jpg" alt="The dock close up, and its other four styles: shelf, islands, bar and minimal"></p>

### The launcher

Press the star or the Super key and type. It lists every installed program by category, Flatpak and Snap included.

<p align="center"><img src="docs/pictures/launcher.jpg" alt="The launcher with the programs of Raspberry Pi OS, by category"></p>

### A window for every setting

Each choice has a switch, a slider or a picture to click, and shows at once. The page Services turns Bluetooth, SSH,
printing, screen sharing and other services on and off.

<p align="center"><img src="docs/pictures/settings.jpg" alt="Two pages of the settings window: Dock and Services"></p>

### Quick settings

Network, Bluetooth, sound, brightness, the on-screen keyboard and the power menu in one card. The Bluetooth page looks for
devices nearby and pairs them.

<p align="center"><img src="docs/pictures/cards.jpg" alt="Quick settings, the Bluetooth page with devices nearby, and a pairing code"></p>

### 32 wallpapers

In 800x480 for a small screen and in 3840x2160 for a large one. The chooser also shows every picture of your own.

<p align="center"><img src="docs/pictures/wallpapers.jpg" alt="Orion wallpapers side by side"></p>

### From start to shutdown

The star and the word Orion come up when the machine starts and leave when it shuts down. The login screen, the lock screen,
the terminal, the file manager, fastfetch and neofetch follow.

<p align="center"><img src="docs/pictures/start.jpg" alt="The start animation: the star appears, then the word Orion, letter by letter"></p>

<p align="center"><img src="docs/pictures/programs.jpg" alt="The file manager, and a terminal with the Orion star in fastfetch"></p>

<details>
<summary>The same desktop before</summary>

![Raspberry Pi OS as it comes](docs/pictures/before.png)

</details>

## Devices

| Device | |
|---|---|
| **Raspberry Pi 5, 500** | what Orion is made for |
| **Raspberry Pi 4, 400, Compute Module 4 and 5** | same system, same files; 2 GB of memory or more is comfortable |
| **Raspberry Pi 3, Zero 2 W** | runs the 64 bit system, but memory is short; leave out what you do not need |
| **Other ARM boards**, such as Orange Pi, Radxa and Pine64 | with a desktop from the table below; the start screen depends on the board |
| **PCs, laptops and virtual machines** | the same, on x86 as well as on ARM |

| Screen | |
|---|---|
| **Small, from 800x480** | larger targets, the dock steps aside, wallpapers in the deck size |
| **Large, up to 4K** | wallpapers in 4K, follows the scale of the desktop |
| **Touch** | everything works with a finger; the on-screen keyboard is a button in the dock |

So far the desktop was tested on a Raspberry Pi 5, on the real Raspberry Pi OS in a virtual ARM machine and on other systems in containers,
not yet on every board in the table. Nothing in it is compiled, except one small program for the
[power bank](#power-bank), so the same files run everywhere.

## Distributions

| Distribution | If `git` or `curl` is missing | Tested |
|---|---|---|
| **Raspberry Pi OS** with desktop, 64 bit, Debian 13 | nothing to do, git comes by itself | the real system |
| **Debian** 12, 13 | `sudo apt install -y curl` | yes |
| **Ubuntu** 24.04, 26.04 | `sudo apt install -y curl` | 24.04 |
| **Fedora** | `sudo dnf install -y git` | yes |
| **Arch**, Arch Linux ARM | `sudo pacman -S --needed git` | Arch |
| **openSUSE** Tumbleweed | `sudo zypper install -y git` | yes |
| **Alpine**, postmarketOS | `sudo apk add git bash curl` | Alpine |

Relatives of these, such as Armbian, DietPi, Kali, Linux Mint and Manjaro, use the same tools and should work.

How much of Orion you get depends on the desktop:

| Desktop | Dock, launcher, cards | Wallpapers, theme, icons, terminal | Top bar |
|---|:---:|:---:|:---:|
| **Raspberry Pi OS**, Wayland and X11 | yes | yes | yes |
| **labwc, sway, Hyprland, wayfire, niri** | yes | yes | |
| **Xfce, LXDE, LXQt, MATE** | yes | yes | their own, in Orion colours |
| **GNOME, KDE Plasma, Cinnamon** | they keep theirs | yes | they keep theirs |

Hyprland and Cinnamon are supported but not tested yet. `--dry-run` at the end of the [commands](#parts) shows what would happen on your system
and changes nothing.

## Parts

Everything but Powerbank and Dive is on at the first start; the installer asks about these two by themselves. To change that later, run `bash ~/.local/share/orion/install.sh` again and change the ticks.

| Part | What it changes | For whom |
|---|---|---|
| Wallpapers | puts the 32 pictures into `Pictures/Wallpapers` and shows the first one | you |
| Fonts | Orion Sans, Orion Mono, Orion Display | you |
| Theme | GTK 3 and 4, Qt 5 and 6, X11 programs, icons, pointer | you |
| Windows | window frames, and keys for launcher, lock, sound and light | you |
| Topbar | the thin dark bar at the top | you |
| Shell | the dock, the launcher, quick settings, the settings window, the command `orion` | you |
| Keyboard | the on-screen keyboard, off until you switch it on | you |
| Terminal | colours and typeface for the terminals that are installed | you |
| Prompt | a quiet prompt with the star, for bash, zsh and fish | you |
| Fetch | the star in fastfetch and neofetch | you |
| Tools | colours for small tools such as btop and nano | you |
| Lock | the lock screen | you |
| Boot | the start screen | the whole machine |
| Login | the login screen | the whole machine |
| Console | the colours of the text console | the whole machine |
| Powerbank | steady voltage from an Anker 533, and the speed of the processor; off until you say yes | the whole machine, Raspberry Pi 5 only |
| Dive | [Orion Dive](#orion-dive); off until you say yes | the whole machine, 64 bit ARM |

Without questions, and with your own selection:

```bash
bash ~/.local/share/orion/install.sh --yes                         # everything that fits this system
bash ~/.local/share/orion/install.sh --yes --without "boot login"  # all but these
bash ~/.local/share/orion/install.sh --yes --pictures 4k           # with the 4K wallpapers, 254 MB
bash ~/.local/share/orion/install.sh --yes --add dive              # with Orion Dive
bash ~/.local/share/orion/install.sh --board 5                     # does not ask which Raspberry Pi it is
bash ~/.local/share/orion/install.sh --dry-run                     # only shows what would be changed
```

## Wallpapers

Open the chooser from quick settings, from the launcher, with a right click on the desktop, or with `orion wallpapers`. Click a picture and it is there, on every screen and after every start.

- **Deck or 4K** is one switch at the top of the chooser. The 4K pictures are fetched when you choose them, one by one, and a broken download goes on where it stopped.
- **Your own pictures** go into the same folder, `Pictures/Wallpapers`. The chooser shows whatever lies there, also in folders inside it, and notices new files by itself. You can also drop pictures onto its window.
- **A new picture every hour, day or login** is a setting in the chooser.

```bash
orion wallpaper next              # or: random
orion wallpaper set ~/photo.jpg
orion wallpaper use 4k            # or: deck
```

## Settings

`orion settings` opens the window. The same choices work as words, for scripts and over ssh:

```bash
orion set dock.style shelf        # floating, shelf, bar, islands, minimal
orion set dock.position left      # bottom, top, left, right
orion topbar off                  # the dock then shows time and signs
orion theme off                   # the look from before; "on" brings Orion back
orion names                       # every choice with its values
```

| Keys | |
|---|---|
| <kbd>Super</kbd> | launcher |
| <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>L</kbd> | lock |
| <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>Del</kbd> | power menu |
| <kbd>Ctrl</kbd> <kbd>Alt</kbd> <kbd>T</kbd> | terminal |
| Power button of the Raspberry Pi 5 | power menu, a second press shuts down |

Your choices are kept in `~/.config/orion/orion.json`.

## Power bank

This is the part of the installer for [the power of the deck](#power). It asks an Anker 533 (A1256) for a little more voltage at every
start, and again whenever the bank forgot it. How it works is on [its own page](docs/power-bank.md).

- On a Raspberry Pi 5 the installer explains it and asks with yes or no. The answer is No until you change it. Later it is a switch in the settings, on the page **Power**.
- The page also sets the highest speed of the processor, from 1500 to 2400 MHz. 1500 is what the bank carries under full load.
- The first time, and for a higher speed, the Raspberry Pi needs one restart.

```bash
orion powerbank on       # or: off
orion speed 1500         # up to 2400, in steps of 100
```

It asks for 5.3 V, never for more, and only a bank that says it is an Anker 533. Every other supply is left alone. Use a cable
that carries data, and only one port of the bank at a time. The bank cuts its output for a moment when its own charger is
plugged in, so charge it while the Raspberry Pi is off.

A short dip in the first seconds of a start is too early for any program; `vcgencmd get_throttled` then says `0x50000`, which
means that it happened once, not that it still does.

What it changes: two lines in `config.txt` that only a Raspberry Pi 5 reads, `PSU_MAX_CURRENT` in the bootloader, and the service `orion-powerbank`. Switching
it off takes all of that back.

## On-screen keyboard

Raspberry Pi OS opens a keyboard over the screen as soon as a text field is active and a touch screen is there. With Orion it stays away. The small keyboard in the dock switches it on and off, and in the settings you choose how it behaves:

- **Off.** The default.
- **Automatic, with every text field.** As Raspberry Pi OS does it.
- **Only with this button.** It opens when you press the button in the dock.

## Update and undo

```bash
orion update        # the newest version; your choices and your own changes stay
orion back          # the version before
orion doctor        # looks for problems and says what to do
orion repair        # sets every file to the Orion version again
orion uninstall     # everything as it was before
```

Before the installer changes a file, it writes down what it does and keeps a copy. The uninstall puts back the files, the settings and even the times of the folders. What you changed yourself in the meantime stays. Added packages and your pictures stay too, and it names them.

It also works without a desktop, from a text console or over ssh.

Restarts, system updates and a visit to the Control Centre do not bring the old look back. If another program resets the theme, Orion puts it right within a few seconds.

## What is changed

- **In your home:** links in `~/.themes`, `~/.icons` and `~/.local/bin`, the typefaces in `~/.local/share/fonts/orion`, one marked block each in files such as `~/.config/labwc/rc.xml` and `~/.bashrc`, single keys in the settings of the bar, the desktop and the terminals.
- **On the machine**, only with the parts Boot, Login, Console and Powerbank: `/usr/local/lib/orion`, a theme each in `/usr/share/themes`, `/usr/share/icons` and `/usr/share/plymouth/themes`, a small service that keeps them after system updates.
- **Notes** about all of it are in `~/.local/state/orion`.

Lines of your own in a file with an Orion block belong outside of the two marks. Inside them they are replaced.

## Trouble

**The dock is missing.** `orion doctor` says why, `orion dock restart` starts it.

**A program still looks light.** Close it and open it again. Some programs read the look only when they start.

**`orion: command not found`.** Open a new terminal, or sign out and in once.

**The Raspberry Pi does not start any more after a change to the start screen.** Put the card into another computer, open the small partition, and rename `cmdline.txt.before-orion` to `cmdline.txt`.

**The download breaks off.** Start the same command again, it goes on where it stopped.

**Orion Dive does not install.** `orion dive` tries again and says what is missing. The log is `~/.local/state/orion/install.log`.

## How it is built

| Folder | |
|---|---|
| `install.sh`, `lib/` | the installer; every part is one file in `lib/modules` |
| `shell/` | the dock, the launcher, the cards and windows: Python and GTK 3, no other libraries |
| `theme/` | GTK, Qt, window frames, icons, pointer |
| `system/` | start screen, login screen, text console, power bank |
| `config/` | terminals, prompt, fastfetch and other programs |
| `wallpapers/` | `deck` in 800x480, `4K` in 3840x2160 |
| `tests/` | the tests |
| `hardware/` | the case: files for the printer, CAD shapes, drawings, the two guides |
| `docs/` | the story of the power bank, and the pictures |

A new part needs two functions, `name_about` and `name_apply`. Everything it writes goes through the functions in `lib/lib.sh`, so it can be undone.

## Licence and credits

The code is under the [MIT licence](LICENSE). Typefaces, signs and the people behind them are named in [CREDITS.md](CREDITS.md). Raspberry Pi is a trademark of Raspberry Pi Ltd.
