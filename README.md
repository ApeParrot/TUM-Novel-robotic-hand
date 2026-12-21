# TUM-Novel-robotic-hand

ForceScope acquires thumb, index and middle finger forces from a Teensy 4.0, plots them in newtons and records timestamped CSV files at 1,000 frames per second.

**[Launch ForceScope](https://apeparrot.github.io/TUM-Novel-robotic-hand/)** · [Video guide](https://apeparrot.github.io/TUM-Novel-robotic-hand/Guide.html) · [Setup, protocol and ROS](https://apeparrot.github.io/TUM-Novel-robotic-hand/Setup.html)

Try the simulated grip immediately, or open a CSV in your browser. For live readings, use desktop Chrome or Edge and select **Connect Teensy**. Sensor readings and CSV files stay on your computer.

## Illustrated guide and videos

[Read the field guide](Guide.md) for sensor placement, wiring, zeroing and recording. [Watch the demonstrations](https://apeparrot.github.io/TUM-Novel-robotic-hand/Guide.html) with clickable timestamps.

| [Wearing the sensors](media/worn.mp4) | [Bench test](media/bench.mp4) | [Live browser demo](media/browser.mp4) |
| --- | --- | --- |
| [![Sensor placement](media/worn.jpg)](media/worn.mp4) | [![Testing the three pads](media/bench.jpg)](media/bench.mp4) | [![Live fingertip forces](media/browser.jpg)](media/browser.mp4) |

## Serial protocol and ROS

Both dashboards and the ROS node request **FS1** with CRC-16. Upload the new sketch once to enable it. For older boards, select **Legacy firmware** in the browser or start the desktop app with the environment variable FORCESCOPE_LEGACY=1.

[Protocol and test vector](SETUP.md#6-serial-protocol) · [ROS 1 Noetic and ROS 2 Humble](SETUP.md#7-ros-1-noetic-and-ros-2-humble) · [Node source](ros/forcescope/scripts/force_serial.py)

## Setup

**[Installation and troubleshooting guide](SETUP.md)** covers Arduino IDE board installation, USB programming, wiring, browser permissions, Python dependencies and tests.

For a quick preview, open the [HTML dashboard](https://apeparrot.github.io/TUM-Novel-robotic-hand/ForceScope.html) in desktop Chrome or Edge. It includes a simulated grip and needs no Python installation. Choose **Connect Teensy** for live acquisition or **Open CSV** for replay. Click **Stop recording** to download a browser recording. The instructions below cover the desktop app.

1. Follow the [wiring diagram](Teensy40-Wiring.pdf). The reference ANA4 is on A0 (14), middle ANA3 on A1 (15), index ANA2 on A2 (16) and thumb ANA1 on A3 (17). Use 3.3 V and a common ground. Keep each analog input between 0 and 3.3 V.
2. Upload [ReadFourChannels.ino](ReadFourChannels/ReadFourChannels.ino) with Teensy 4.0 and USB Serial selected in Arduino IDE. Keep the sensors unloaded for two seconds at startup.
3. Use Python 3.9 or later. Run `python -m pip install -r requirements.txt` and then `python ForceScope.pyw`. Windows users can also run **Open ForceScope.cmd**. Close other serial monitors before connecting.
4. The app looks for a single Teensy USB Serial device. If several boards are connected, set the FORCESCOPE_SERIAL environment variable to the desired USB serial number before launch.

## Record a desktop trial

1. Unload the sensors. If needed, click **Zero all fingers** and wait for confirmation.
2. Click **Start recording** and choose a new CSV filename. Recording begins after you select the file. The status shows elapsed time, rows saved and missed frames.
3. Click **Stop recording** to finish. Freezing the plot does not pause recording. Zeroing is disabled during recording to keep the baseline consistent. Closing the app or losing the connection ends the recording. The app flushes the file about once per second.

| Column | Meaning |
|---|---|
| timestamp_utc | Estimated ISO 8601 UTC from the computer clock at the first received batch, advanced by device time. USB latency limits absolute accuracy. |
| time_s | Elapsed seconds from the first recorded frame, based on the Teensy microsecond clock with rollover handling. |
| frame | Board sequence number. Gaps indicate missing frames. |
| thumb_N, index_N, middle_N | Signed filtered forces in newtons, one value per finger per frame. |

Use **Save window as CSV** for a snapshot of the displayed interval only. It reports elapsed time and frame numbers without UTC. CSV recordings are ignored by Git.

## Signal processing

The board samples the four channels sequentially every millisecond, with eight ADC conversions averaged per reading. Each finger uses its own five-sample moving median after reference subtraction. The filter advances by one sample each millisecond and delays a sustained step by about 2 ms. The nominal conversion is 80 N/V using a 3.3 V ADC scale. The sensor's internal update rate may be lower than the Teensy sampling rate.

Startup zeroing averages 1,000 filtered samples per finger after 400 ms of settling. A manual zero replaces those offsets while acquisition continues. Reopening the GUI preserves the board offsets. A reboot measures new offsets.

USB defaults to three force columns. Command R requests checksummed FS1 frames. Legacy command F requests frame number, microsecond timestamp and three signed differences in thousandths of an ADC count. Z starts a new zero measurement. N returns to force output.

Run `python test_recording.py` for a hardware-independent recording test.
