# The back half with a power button

The same case with a place for a small push button in the top edge. Only the back half changes, everything else stays as it is. If your deck
is already built, you print this one part.

The guide shows every step for the Raspberry Pi 4 and the Raspberry Pi 5: [English](../guide/power-button-en.pdf),
[العربية](../guide/power-button-ar.pdf).

| | |
|---|---|
| Button | PBS-110, 7 mm, momentary, **normally open (NO)**. The same button is also sold as NC, that one does not work here |
| Wires | two jumper wires, male to female, 40 cm |
| Inserts | 2 x M2.5, 5 long, 3.5 wide, beside the charging socket, as in the normal back half |
| Raspberry Pi 4 | pins 5 and 6, and `dtoverlay=gpio-shutdown` in `config.txt` |
| Raspberry Pi 5 | the two holes `J2` between USB-C and HDMI 0, nothing in `config.txt` |

## What to print

A whole case with the button is these nine files, in three prints:

| Print | Files |
|---|---|
| Front half | [`1_FRONT_black`](../stl/1_FRONT_black.stl), [`1_FRONT_dark_grey`](../stl/1_FRONT_dark_grey.stl), [`1_FRONT_light_blue`](../stl/1_FRONT_light_blue.stl), [`1_FRONT_white`](../stl/1_FRONT_white.stl), together as one object |
| Back half with the button | [`2_BACK_WITH_BUTTON_black`](stl/2_BACK_WITH_BUTTON_black.stl), [`2_BACK_WITH_BUTTON_dark_grey`](stl/2_BACK_WITH_BUTTON_dark_grey.stl), [`2_BACK_WITH_BUTTON_light_blue`](stl/2_BACK_WITH_BUTTON_light_blue.stl), [`2_BACK_WITH_BUTTON_white`](stl/2_BACK_WITH_BUTTON_white.stl), together as one object |
| Small parts | [`3_SMALL_PARTS_dark_grey`](../stl/3_SMALL_PARTS_dark_grey.stl), alone |

Leave out the four files `2_BACK` of the normal case. If your case is already printed, you need only the back half with the button.

## Files

- [`stl`](stl): the four files `2_BACK_WITH_BUTTON`, one per colour. Load them together as one object, with the
  [same settings](../README.md#printing) as the normal case: nozzle 0.4 mm, layers 0.2 mm, 6 walls, no supports. About 117 g of filament
  and 5.8 hours.
- [`step`](step): the shape for any CAD program.
- [`drawings`](drawings): sizes of the button and its place, and the wiring for both boards, in English and Arabic.

![Wiring for the Raspberry Pi 4](drawings/wiring-pi4-en.svg)
![Wiring for the Raspberry Pi 5](drawings/wiring-pi5-en.svg)
![Sizes](drawings/sizes-en.svg)

## Not tried yet

The room around the button, the nut, the wires and the closing of the case were checked in the 3D model, and the part was sliced. It has not
been printed yet. If you build it, tell me how it went.
