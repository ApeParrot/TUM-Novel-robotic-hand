# ForceScope setup

Download and extract the repository ZIP from **Code → Download ZIP**, or clone the repository. Open a terminal in the folder containing `ForceScope.html`. This guide covers both interfaces. Use only one serial application at a time.

## What you need

| Task | Dependencies |
|---|---|
| Replay a CSV or try the hand map | A modern browser and the local [ForceScope.html](ForceScope.html) file. The repository includes an explicitly labeled simulated trial. |
| Connect the browser to the board | Desktop Google Chrome or Microsoft Edge with Web Serial enabled, a USB data cable and the programmed Teensy. No Python, npm or server is needed when local Web Serial is available. |
| Upload firmware | [Arduino IDE 2.x](https://www.arduino.cc/en/software/) and the [PJRC Teensy boards package](https://www.pjrc.com/teensy/td_download.html). The package supplies Arduino.h and IntervalTimer.h. No additional Arduino libraries are required. |
| Use the desktop GUI | Python 3.9 or later and [requirements.txt](requirements.txt). PySide6 draws the window, pyqtgraph plots the traces, NumPy handles sample arrays and pyserial reads USB data. |
| Measure finger force | Teensy 4.0, buttonsens embd sensor assembly with three force outputs and a reference, six wires, common ground and USB data cable. |

## 1. Program the Teensy 4.0

Skip this section if the board already runs the included firmware. Uploading replaces the board's current sketch.

1. Install Arduino IDE 2.x. Open **File → Preferences** on Windows or Linux, or **Arduino IDE → Settings** on macOS.
2. Add the following entry to **Additional boards manager URLs**, keeping existing entries.

   ```text
   https://www.pjrc.com/teensy/package_teensy_index.json
   ```

3. Open **Boards Manager**, search for **Teensy**, and install the Teensy package by PJRC. This project was compiled with the 1.59.0 package.
4. Open [ReadFourChannels/ReadFourChannels.ino](ReadFourChannels/ReadFourChannels.ino). Keep the sketch inside the matching folder. Choose **Tools → Board → Teensy → Teensy 4.0** and **Tools → USB Type → Serial**.
5. Connect the board with a USB data cable. Close other serial tools. Choose the Teensy under **Tools → Port**. The assigned COM number depends on the computer. A board running Raw HID may initially appear only under Teensy Ports.
6. Click **Verify**, then **Upload**. If Teensy Loader asks, press the physical Program button briefly once. Wait for automatic reboot and USB enumeration. Avoid a long press.
7. With the sensor wired as described below, open Serial Monitor at 115200. After startup, expect three comma-separated numbers in thumb, index, middle order. Close Serial Monitor before opening a dashboard.

## 2. Wire and check the sensor

Unplug USB before wiring. See the [pin diagram](Teensy40-Wiring.pdf) and [PJRC board specifications](https://www.pjrc.com/store/teensy40.html).

| Sensor | Teensy | Purpose |
|---|---|---|
| 3.3–5V supply input | 3.3V | Power |
| GND | GND | Common ground |
| ANA4 | A0, pin 14 | Reference |
| ANA3 | A1, pin 15 | Middle finger |
| ANA2 | A2, pin 16 | Index finger |
| ANA1 | A3, pin 17 | Thumb |

All four inputs must stay between 0 V and 3.3 V. The Teensy inputs can be damaged by 5 V. Use the 3.3 V rail and keep the total external load within 250 mA. Leave VIN disconnected when powering this assembly via USB.

Reconnect USB with all three sensors unloaded for two seconds. Press one finger at a time and verify the channel names. After fitting the bands, release all load and select **Zero all fingers**. Keep the sensors unloaded until confirmation. This averages a second of samples on the board without a restart.

## 3. Browser frontend

Open the extracted **ForceScope.html** locally in desktop Chrome or Edge. GitHub's file viewer shows source code. Click **Connect Teensy** and approve the correct port in the browser chooser. The browser requires an explicit user gesture to open a new serial device. See [Web Serial](https://developer.chrome.com/docs/capabilities/serial).

If local file access is restricted, serve the repository on loopback with `python -m http.server 8000 --bind 127.0.0.1` and open [ForceScope on localhost](http://127.0.0.1:8000/ForceScope.html). Stop the server with Ctrl+C.

Choose **Start recording**, perform the trial, then choose **Stop recording**. Check the browser download or select **Save last CSV**. Data stays in memory until you stop, so leave the tab open and keep the computer awake. Disconnect before loading a saved CSV. For long trials, the desktop GUI streams directly to disk.

The three pads brighten with increasing positive force. The color limit affects only the display. The numerical values retain the sign. Use the time selector to zoom, drag the slider to inspect a sample, or click **Peak** to go to the largest positive force.

## 4. Desktop frontend

Use the virtual environment commands for your operating system. These commands run from the project root and do not require shell activation.

### Windows PowerShell

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe test_recording.py
.\.venv\Scripts\python.exe ForceScope.pyw
```

### macOS or Linux

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python test_recording.py
.venv/bin/python ForceScope.pyw
```

The test uses simulated frames and does not open a serial port. It checks 30,000 frames, force conversion, timer rollover and missing-frame detection. The desktop app was tested on Windows with Python 3.9, NumPy 2.0.2, PySide6 6.10.3, pyqtgraph 0.13.7 and pyserial 3.5. Other platforms have not been verified.

## 5. Troubleshooting

| Symptom | Check |
|---|---|
| Port busy | Disconnect the browser or close the desktop GUI and any Arduino serial monitors. |
| No board listed | Check the USB data cable, firmware USB Type and browser permissions. On Linux, follow PJRC's device permission instructions. |
| Several boards | In the desktop app set the FORCESCOPE_SERIAL environment variable before launch. In the browser choose the intended port. |
| Waiting for timed samples | Confirm the board runs this repository's current sketch. The GUI expects command F and five fields in each response. |
| Wrong sign or finger | Trace ANA4 to pin 14, confirm the three remaining assignments and zero with the sensors unloaded. |
| Missed frames | Keep the GUI active, check the USB cable and inspect the frame column. Neither interface fills gaps with invented samples. |

For timing checks, use the device-derived time_s column. A complete ten-second interval at 1 kHz contains 10,000 rows per finger from 0.000 to 9.999 seconds. The sensor itself may update more slowly.
