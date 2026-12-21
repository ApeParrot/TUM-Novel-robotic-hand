# ForceScope • Three-finger force measurement

The hand map shows when the thumb, index and middle fingers make contact. Each colored pad follows one sensor. The graph places all three forces on the same time axis so you can compare their timing and magnitude.

[Open ForceScope](ForceScope.html) · [Wiring diagram](Teensy40-Wiring.pdf) · [Installation](SETUP.md)

## 01 • Read a grip

Open [ForceScope](https://apeparrot.github.io/TUM-Novel-robotic-hand/ForceScope.html) in desktop Chrome or Edge to explore a simulated grip. The screenshot and plot in this guide show a separate ten-second trial recorded with the sensors. The raw CSV stays local.

![ForceScope at the thumb peak with a bright blue thumb and green index finger](media/scope.png)

In the screenshot at **9.743 s**, the thumb reads **40.23 N**, the index **29.78 N**, and the middle finger **0.06 N**. The index reaches its own peak of **30.11 N** 21 ms later. The numbers above the graph show the selected sample. Each smaller peak value covers the visible interval.

| Control | How to use it |
|---|---|
| Play and speed | Drag the slider to just before a peak and use 0.25× to follow the grip. |
| Graph and slider | Select a point on the graph or drag the slider to inspect a sample. |
| Peak | Move to the strongest positive force across the whole trial. |
| Color saturation | Choose the force at which the fingertip reaches full color. The default is 40 N. Lower it for light touches. |
| Open CSV | Load another ForceScope recording or a desktop window export. |

Color increases linearly with positive force. A negative reading remains visible in the number and trace, while the pad stays pale. Values above the color limit remain visible numerically. Changing the color scale has no effect on the measurements. The ring and little fingers have no sensors.

## 02 • Fit the sensors

![Back of the hand with the three numbered sensor ribbons](media/straps.jpeg)

![Palm view showing the three bands and exposed fingertips](media/palm.jpeg)

Follow the numbered ribbons before fastening the bands. **Area 1** goes to the thumb, **area 2** to the index and **area 3** to the middle finger. The back view shows how the ribbons reach the module at the wrist. The palm view shows where the bands sit. Leave enough slack for finger movement.

### Worn demonstration • 9.6 seconds

[Watch the worn demonstration](media/worn.mp4)

- [00:01.9](media/worn.mp4#t=1.9) The other hand presses the thumb band.
- [00:04.0](media/worn.mp4#t=4) The contact moves to the index band.
- [00:06.7](media/worn.mp4#t=6.7) The middle band is pressed separately.

Repeat the sequence while watching the map. A single press should brighten the corresponding pad. If the wrong finger responds, trace the area label through to its terminal and Teensy pin.

## 03 • Connect the Teensy

![Sensor terminal block and six wires leading to the Teensy 4.0](media/wiring.jpeg)

Disconnect USB before wiring. In the photo the yellow wire carries the reference, the three blue wires carry the measured signals, and the red and black wires supply power and ground. Follow the terminal labels to distinguish the blue wires.

| Sensor terminal | Teensy 4.0 | Function |
|---|---|---|
| ANA4 | A0 • pin 14 | Shared reference |
| ANA3 | A1 • pin 15 | Middle finger |
| ANA2 | A2 • pin 16 | Index finger |
| ANA1 | A3 • pin 17 | Thumb |
| GND | GND | Common ground |
| 3.3–5V | 3.3V | Sensor supply |

**Use the Teensy 3.3 V rail for this direct connection.** The module’s supply marking includes 5 V, but all four Teensy analog inputs must stay between 0 and 3.3 V. Leave VIN disconnected. The photographed harness uses the ground terminal next to the supply and leaves Out and the second GND unused. See the [PJRC electrical specifications](https://www.pjrc.com/store/teensy40.html).

### Bench demonstration • 34.3 seconds

[Watch the bench demonstration](media/bench.mp4)

- [00:00](media/bench.mp4#t=0) Follow the cable from the Teensy to the module and three sensing areas.
- [00:10.3](media/bench.mp4#t=10.3) The nearest pad is pressed while the laptop displays the signals.
- [00:13.7](media/bench.mp4#t=13.7) The hand moves to the central pad.
- [00:17.1](media/bench.mp4#t=17.1) The far pad is tested.
- [00:24.0](media/bench.mp4#t=24) Two pads are loaded together.
- [00:32.0](media/bench.mp4#t=32) The hand lifts away and the recent traces remain visible.

The worn and bench demonstrations show the desktop plotter. Each video has its own timeline. The ten-second CSV is a separate trial.

## 04 • Run a live trial

For board installation, Python dependencies and USB troubleshooting, see the [setup guide](SETUP.md).

1. If the board needs firmware, open [ReadFourChannels.ino](ReadFourChannels/ReadFourChannels.ino) in Arduino IDE. Select Teensy 4.0 and USB Type → Serial, then upload. Earlier firmware needs an update for FS1. See the legacy options below if you cannot flash it yet.
2. Leave all three fingers unloaded for two seconds after power-up. The Teensy settles for 400 ms and averages 1,000 filtered samples per finger.
3. Close the desktop plotter and Arduino Serial Monitor. Open [ForceScope](ForceScope.html) in desktop Chrome or Edge. Select **Connect Teensy** and choose the board in the browser prompt. Only one application can hold the serial port.
4. With the bands fitted and unloaded, select **Zero all fingers**. Keep the hand still until confirmation appears. The board updates all three offsets together without restarting.
5. Press each finger separately to check the assignment. Select **Start recording**, perform the trial, then select **Stop recording**. The browser downloads a timestamped CSV. Use **Save last CSV** if the download was blocked.
6. Confirm the file is saved before closing the tab. Select **Disconnect**, then **Open CSV** to replay the trial.

**Serial integrity.** Both interfaces request FS1 by default. Each sample begins with $FS1, carries a CRC-16 checksum and ends with a newline. A corrupted sample is discarded. Check the invalid and missed counters before accepting a trial. The videos show the earlier interface.

For older boards select **Legacy firmware (no CRC)** before connecting, or set FORCESCOPE_LEGACY=1 for the desktop app. See the [serial protocol and ROS instructions](SETUP.md) for a worked packet, checksums and Linux commands.

The browser buffers the recording in memory until you stop. Keep the tab open and the computer awake. For long sessions, use the [desktop plotter](ForceScope.pyw), which writes to disk during acquisition. Zeroing is disabled while recording.

### Browser demonstration • 37.3 seconds

[Watch the browser demonstration](media/browser.mp4)

- [00:00](media/browser.mp4#t=0) ForceScope opens on a paused replay. The hand shows the forces at the selected instant.
- [00:03.3](media/browser.mp4#t=3.3) Select the Teensy in the browser’s serial port chooser. The live readings settle near zero.
- [00:10.0](media/browser.mp4#t=10) Press the thumb pad. Follow the blue peaks as the pad is pressed and released.
- [00:16.7](media/browser.mp4#t=16.7) Press the index pad and watch the green trace rise.
- [00:26.7](media/browser.mp4#t=26.7) Press the middle pad and check the orange trace.
- [00:30.0](media/browser.mp4#t=30) The index and middle pads are pressed together. Both fingertips light up while the thumb stays near zero.

## 05 • Verify the measurement

The Teensy reads the four inputs in sequence once per millisecond. Each input uses eight ADC conversions. For each finger the firmware subtracts ANA4, takes the moving median of the latest five differences, and subtracts that finger’s unloaded baseline.

**Force in N = 80 × (filtered voltage difference − unloaded voltage difference)**, with both voltage terms in volts. The manufacturer specifies 0.1 N per 1.25 mV. A sustained step passes the five-sample median after about 2 ms. The 1 kHz scan rate describes Teensy acquisition. The manufacturer mentions operation at 200 Hz, but the sensor’s internal update rate for this trial is unverified.

| CSV field | Interpretation |
|---|---|
| timestamp_utc | Estimated UTC anchored to the computer clock. USB latency limits absolute accuracy. |
| time_s | Elapsed seconds from the first recorded frame, calculated from the Teensy clock. |
| frame | Board sequence number. Gaps indicate missing rows. |
| thumb_N, index_N, middle_N | Three signed force measurements in newtons. |

The trial plotted below has 10,000 rows, frames 39,761 through 49,760 and no gaps. Each one-second interval contains 1,000 samples per finger. The first sample is at 0.000 s and the last at 9.999 s.

![Overlaid forces with the final second expanded](media/FingerForces-10s.png)

If the USB chooser is empty, check the data cable and close other serial applications. If the hand stays pale during a light press, try a lower color limit and check the signed force. If an unloaded finger has an offset, release the load and repeat zeroing.
