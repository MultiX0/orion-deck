# 5.3 volts from a power bank that gives 5

The deck runs from an Anker 533, model A1256. It has the right size and enough energy, and still the Raspberry Pi 5 complained about low voltage from
the first start. This page tells why, and how the Pi now asks the bank for a little more by itself, over the same cable, without a single extra part.

- [What went wrong](#what-went-wrong)
- [Where the voltage gets lost](#where-the-voltage-gets-lost)
- [Why this bank](#why-this-bank)
- [The way out](#the-way-out)
- [How the Raspberry Pi does it](#how-the-raspberry-pi-does-it)
- [What it brings](#what-it-brings)
- [What did not work](#what-did-not-work)
- [Limits](#limits)

## What went wrong

The lightning sign on the screen, `throttled=0x50000`, and once the Pi was simply off after two minutes. The Pi can measure its own supply:

```bash
vcgencmd pmic_read_adc EXT5V_V
```

It said 4.72 V with almost nothing to do. The first suspect was the cable, so I put the same cable on a wall charger: 4.94 V and no warning. The
cable was fine.

## Where the voltage gets lost

Then I measured four situations, from an idle Pi with a dark screen to four busy cores with the screen at full brightness. The voltage falls in a
straight line with the current. Drawn back to no current at all, the line ends at 4.99 V, and it falls as if there were a resistor of about 0.29 ohm
on the way.

So the bank does give 5 volts, just not at the other end of the cable. At 1 ampere 0.29 V are gone, and more with every bit of extra load. Other
cables and the other ports gave nearly the same figure (0.28 to 0.31 ohm), so most of the loss sits inside the bank.

Two things surprised me. The screen costs more than the processor: full brightness with nothing to do is worse than four busy cores in the
dark. And in these runs the warning came up somewhere between 4.70 and 4.77 V, so there was no room at all.

## Why this bank

Nothing is broken. The bank is made for phones, and a phone has its own converter that does not care whether it gets 5.0 or 4.7 V. The Raspberry Pi 5
does care:

- It feeds the 5 V almost directly to the board and to the USB ports.
- Raspberry Pi recommends [a supply with 5 V and 5 A](https://pip-assets.raspberrypi.com/categories/685-app-notes-guides-whitepapers/documents/RP-009856-WP-1-USB%20Power%20delivery%20on%20Raspberry%20Pi%205.pdf).
  This bank gives 3 A at 5 V. Its 30 W only exist at higher voltages, which the Pi cannot take.
- A wall supply for the Pi starts a little above 5 V to make up for the cable. The bank starts at exactly 5.

The bank could do better: with USB Power Delivery it also offers a finely adjustable voltage from 3.3 to 11 V. But the Pi 5 never asks for that. It
asks for 5 V and takes what comes.

## The way out

USB Power Delivery is not the only language the bank speaks. For phones from Huawei it also knows SCP, which runs over the two data wires of the cable,
D+ and D−. With SCP a device can read and write numbered registers in the bank, and one of them is the voltage:

| Register | What it holds |
|---|---|
| `7E`, `8D` | who the bank is; the Anker 533 says `BC` and `0A` |
| `B0`, `B1` | the highest voltage it allows, here 5500 mV |
| `A1` | a timer that takes everything back when nobody talks for a while |
| `CA` | the voltage we want: (millivolts − 3000) / 10 |
| `C8` | the voltage the bank measures |

I tried it first with a small ESP32 board, because a mistake there costs less than a Raspberry Pi. The bank followed:

| Asked | The bank measured |
|---|---|
| 5.0 V | 5.04 V |
| 5.1 V | 5.17 V |
| 5.2 V | 5.25 V |
| 5.3 V | 5.37 V |

5.3 V minus the loss on the way is about 5 V at the Pi, which is all it wants.

![One message on the data wire: write, register CA, value E6, check sum](pictures/power-signal.png)

This is the one message that matters. Each byte is eight bits and a parity bit, each bit lasts 160 microseconds. Before it comes a long pulse from each
side, after it the bank answers in the same way.

## How the Raspberry Pi does it

The ESP32 should not stay in the deck. The Pi 5 has data wires on its own USB-C socket, but they belong to a USB controller that only knows how to send
USB, and SCP is something else.

Such a controller has test signals, though, made for measuring its electrical quality in a laboratory. Test J puts a high level on D+, Test K puts one
on D−, and a reset lets both wires go. Switched at the right moments that is enough to write bits by hand:

1. **Open the port.** Hold a signal until the bank stops joining the two wires. The USB-C port wants Test K for a bit more than a second, and it must stop
   the moment the port opens. The USB-A port is content with Test J for 1.7 seconds.
2. **Look who is there.** Read `7E`, `8D` and the limit in `B0` and `B1`. If it is not this bank, or if it allows more than 5.5 V, stop and let go.
3. **Ask.** Stop the timer in `A1`, write `E6` to `CA`, and read `C8` to see what comes.
4. **Rest.** Leave D+ slightly raised. If the wire were let go, the bank would return to 5 V.

Timing at this scale is too fast for Python. The small C program [`powerbank-wire.c`](../system/powerbank/powerbank-wire.c) does the pulses, and
[`powerbank`](../system/powerbank/powerbank) decides what to say. It keeps running, looks at the voltage every few seconds, and asks again if the bank
forgot.

Three things have to be set for it, and Orion takes care of them:

- `dtoverlay=dwc2,dr_mode=peripheral` in `config.txt` switches the controller of the USB-C socket on.
- `PSU_MAX_CURRENT=3000` in the bootloader tells the Pi what the supply can do. Then it does not start its own Power Delivery talk, which would be in the way.
- `arm_freq=1500` keeps the processor at a speed the bank carries at full load.

After these were set for the first time, a restart is not enough. The bank holds on to what it agreed with the Pi until the cable is out once: shut
down, pull the cable for ten seconds, plug it in again. The bootloader keeps its settings on the board, not on the card. When it was reset, run
`orion apply powerbank` and pull the cable once more.

## What it brings

![Voltage at the Raspberry Pi before and after, with the number of warnings](pictures/power-volts.png)

With the same work, all four cores busy and the screen at full brightness, the mean went from 4.65 to 5.00 V. Before, every single reading had the
warning on. After, not one of 7336 in seven minutes.

More speed costs voltage again. 1800 and 2000 MHz ran for eight minutes each with 6 warnings and none, 2400 MHz had 123 in one minute. That is why 1500 is
the default, and why the settings let you choose.

One run is not in the picture as its own line: it began 24 seconds after a start, while the desktop was still loading, and 54 of its 990 readings had a
warning. The seconds after a start are the weakest moment.

## What did not work

- **Another cable.** Same loss.
- **A darker screen and a slower processor alone.** Fewer warnings, but still warnings.
- **The ESP32 on one port, the Pi on the other.** As soon as the second port is used, the bank starts over and gives 5 V on both.
- **Quick Charge 3.** The bank answers to it, but I could not prove that the small steps of 0.2 V really arrived.
- **5.5 V.** It is the end of the range that USB allows, with nothing left for a mistake. 5.3 V is enough.

## How full it is

The bank tells nobody how full it is, but the battery in the top bar has to say something, so Orion counts. The Pi measures its own power, and from the
voltage lost on the way follows what the bank gives. I compared it once with the bank's own reading: 5.1 to 5.9 W here, 5.6 W there. A full bank gives
about 30 Wh, and when it charges, about 0.65 percent come back every minute. The bank gives nothing while it charges, so the time without power is the
time it was charged.

The first version asked the bank for its current every 20 seconds. That was a mistake: on the deck the voltage fell to 5 V after such a question, for
about ten seconds. Now nothing is said to the bank once the voltage is up.

## Limits

- **Only this bank.** Every other supply is recognised and left alone. Another bank with SCP may work the same way, but I have only tested an A1256.
- **One port at a time.** With a second device on the bank, both get 5 V.
- **A cable with data wires.** Many charging cables have none.
- **The first six seconds** of a start run on 5 V, before any program can speak. `get_throttled` then remembers `0x50000`. It means that it happened once,
  not that it still does.
- **Charging the bank cuts its output.** Shut the Pi down first.
- The measurements were made with a first version of the program. The one in this repository asks in the same way and is installed on my deck, but its start by
  itself and a long run at full load still have to be checked there.

To switch it on: `orion powerbank on`, or the page **Power** in the settings. `orion powerbank off` puts everything back.
