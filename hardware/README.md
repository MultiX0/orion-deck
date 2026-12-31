# The case

A printed case around a Raspberry Pi 4 or 5, a five inch touch screen, a small keyboard and a power bank. It is 160 mm wide, 155 mm high
and 43.6 mm thick, lies flat on a desk and closes with five screws.

![The deck taken apart, with its parts numbered](drawings/2-parts.jpg)

## Guides

| Guide | | |
|---|---|---|
| Assembly, every step with a picture | [English](guide/assembly-en.pdf) | [العربية](guide/assembly-ar.pdf) |
| Power button: the part, the button, the wiring | [English](guide/power-button-en.pdf) | [العربية](guide/power-button-ar.pdf) |

The files for the version with a power button are in [`power-button`](power-button/README.md). Only the back half is different: print
`2_BACK_WITH_BUTTON` in place of `2_BACK`, never both.

## Drawings

| Sheet | |
|---|---|
| [General view](drawings/1-general-view.svg) | all six sides, with the outer sizes |
| [Parts](drawings/2-parts.svg) | everything in the order in which it goes together |
| [Inside](drawings/3-inside.svg) | both halves, open |
| [Printed parts](drawings/4-printed-parts.svg) | the six printed parts, inserts and screws |
| [Wireframe](drawings/5-wireframe.svg) | every edge, also the hidden ones |

All five in one file, A3: [orion-deck.pdf](drawings/orion-deck.pdf). For a model you can turn, open one of the files in [stl](stl): GitHub
shows it in 3D and has a wireframe button.

![General view](drawings/1-general-view.jpg)
![Wireframe](drawings/5-wireframe.jpg)

## What you need

| Part | |
|---|---|
| Computer | Raspberry Pi 4, or Raspberry Pi 5 with the Active Cooler |
| Screen | OSOYOO 5 inch DSI touch screen, 800x480, with its two cables (white for the Raspberry Pi 4, black for the Raspberry Pi 5) and four small screws |
| Keyboard | MRSVI A8, 151 x 59 x 12 mm, with touchpad and USB receiver |
| Battery | Anker 533 (A1256), 10000 mAh, 98.6 x 52.3 x 25.6 mm |
| Cable to the Pi | USB-C to USB-C with data wires and straight plugs, 25 to 50 cm; up to 1 m fits |
| Charging | USB-C extension, plug to socket, 0.5 m; the socket end is 12.2 x 6.3 x 32.5 mm |
| Screws | 9 x M2.5x8, 2 x M3x10 |
| Heat-set inserts | 8 x M2.5, 5 long, 3.5 wide; 1 x M2.5, 3 long, 3.5 wide; 2 x M3, 5 long, 5 wide |

The pockets follow these exact models. Another power bank or keyboard needs a changed case.

## Printing

| | |
|---|---|
| Material | matte PLA in dark grey, black, white and light blue |
| Nozzle, layers | 0.4 mm, 0.2 mm |
| Walls | 6, and 4 layers at the top and at the bottom |
| Inside | 10 % grid |
| Supports, brim | none |
| Filament, time | about 210 g and 9.4 hours, calculated by ElegooSlicer for a Centauri Carbon 2. The parts weigh about 195 g, the rest goes into the colour changes |

There are three prints:

1. the four files `1_FRONT`, loaded together as one object,
2. the four files `2_BACK`, loaded together as one object,
3. `3_SMALL_PARTS` alone on its own plate.

Print them at 100 % and as they lie. They are already 0.3 % larger than the drawings, because PLA shrinks a little when it cools. If the
slicer asks whether the files belong to one object, say yes for the halves. Do not merge the small parts with anything: they must not touch.

The strength comes from the walls, not from the grid inside. With three walls and less filling the corners carried twice the stress in my
calculation, so please keep the six.

## Files

- [`stl`](stl): ready to print, one file per colour.
- [`step`](step): the shapes for any CAD program, without the coloured faces. All parts share one origin, so they fall into place when you
  open them together. The closed fields in the floor of the back half are 1.8 mm thick there and 1.4 mm in the printed files.

## Putting it together

This is the short version, for the Raspberry Pi 5. The [assembly guide](guide/assembly-en.pdf) shows every step for both boards.

![Both halves from the inside](drawings/3-inside.jpg)

1. **Inserts.** Press them in with a soldering iron at about 220 °C, slowly and straight, until they are level with the plastic. Front half:
   four M2.5 beside the screen, two in the top corners, two M3 beside the keyboard. Back half: two M2.5 beside the charging socket. Keyboard
   plate: the short M2.5, from the flat side.
2. **Ribbon and Raspberry Pi.** Plug the ribbon into the screen, lead it back between the four brass posts in soft, round bends, and screw
   the Pi onto them with the cooler facing you. The other end goes into `CAM/DISP 1`, the socket next to HDMI. Never fold the ribbon flat: the
   copper inside breaks and the screen stays white. Put the memory card in and **test the screen now**, before anything is closed.
3. **Keyboard.** Take the small USB receiver out of it first. The front half lies on its face, the opening for the keyboard towards you. Lay the
   keyboard in, keys down, put the plate on it about 8 mm too far to the left, and slide it to the right until it stops under the hooks.
4. **Screen.** Lay it in together with the Pi. The two strips hold it with four M2.5x8. The one with the notch goes under the USB end of the Pi,
   beside the white socket of the screen.
5. **Battery.** Plug in both cables: the extension into the inner USB-C port, the cable for the Pi into the outer one. Lay the battery into the
   back half with the ports down.
6. **Charging socket.** Press it into its pocket, put the clamp over it, two M2.5x8. The rest of the cables lies loose in the free bay.
7. **Closing.** Plug the cable into the Pi and fold the front half over like the cover of a book. Two M3x10 beside the keyboard, three M2.5x8 for
   the rest, all from the back.
8. **Receiver** into one of the USB ports on the left.

If the screen stays black, add `dtoverlay=vc4-kms-dsi-7inch` as the last line of `config.txt`.

## Why it is built this way

- **The Pi hangs on the screen.** The screen has four fixed brass posts in the pattern of the Pi. Pillars in the case would have been in their
  way, so the case only holds the screen.
- **The USB ports look out on the left**, because then the USB-C port of the Pi points down into the free bay, and an ordinary straight cable is
  enough. No angled plugs, no adapters.
- **One socket for charging.** The battery sits deep inside. A short extension brings its port to the bottom edge. A lip in front and a stop
  behind the socket take the force of the plug, not the screws.
- **The keyboard plate has hooks instead of screws** in the front, so nothing shows between the keys and the screen.
- **Air** goes through the honeycomb in the back, the window of the USB ports and the slots in the top edge. The last two stay open when the deck
  lies on a desk.
- **Colours only in the first 0.6 mm.** Each half lies on its face while it prints, so the printer has to change filament only in the first
  three layers.
