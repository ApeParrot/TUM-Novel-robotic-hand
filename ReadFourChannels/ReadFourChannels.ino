/*
  Teensy 4.0 | buttonsens embd | Thumb, index, middle
  ANA4 (reference) -> A0 (14), ANA3 (middle) -> A1 (15),
  ANA2 (index) -> A2 (16), ANA1 (thumb) -> A3 (17).
  Connect GND to GND. All four signals must stay within 0 to 3.3 V.
  Supply the sensor from 3.3V only if +3V3 is its power input and
  all external 3.3 V loads together draw at most 250 mA.

  Tools > Board > Teensy 4.0, USB Type > Serial.
  At 1000 Hz, USB sends three signed forces (N) in thumb, index, middle order.
  Leave all fingers unloaded for two seconds after power-up or reset.
  Legacy clients send 'F' for frame number, time in us and three zeroed
  readings in thousandths of an ADC count. 'T' uses whole counts.
  'N' restores newtons. Manufacturer scale: 0.1 N per 1.25 mV.
  'R' selects the framed ROS stream (F units, CRC-16/CCITT-FALSE).
  Five-sample moving median. Send 'Z' unloaded for a fresh one-second tare.
*/
#include <Arduino.h>
#include <IntervalTimer.h>

constexpr uint32_t periodUs = 1000;  // One complete scan per millisecond
constexpr float newtonsPerCount = (3300.0f / 4095.0f) * (0.1f / 1.25f);
constexpr uint32_t queueSize = 1024;
static_assert((queueSize & (queueSize - 1)) == 0, "Use a power of two");
struct Sample {
  uint32_t number, timeUs;
  int32_t thumb, indexFinger, middle;  // thousandths of a count
  uint32_t generation;
};

struct Median5 {
  int16_t history[5] = {};
  unsigned pos = 0;
  bool primed = false;
  int16_t push(int16_t input) {
    if (!primed) {
      for (auto &v : history) v = input;
      primed = true;
    }
    history[pos] = input;
    pos = (pos + 1) % 5;
    int16_t sorted[5];
    for (int i = 0; i < 5; ++i) {
      int j = i;
      while (j > 0 && sorted[j-1] > history[i]) {
        sorted[j] = sorted[j-1];
        --j;
      }
      sorted[j] = history[i];
    }
    return sorted[2];
  }
};
Median5 thumbFilter, indexFilter, middleFilter;
IntervalTimer samplingTimer;
volatile Sample samples[queueSize];
volatile uint32_t head = 0, tail = 0;
uint32_t nextNumber = 0;
char mode = 'N';
constexpr uint32_t settleFrames = 400;
constexpr int32_t zeroFrames = 1000;
uint32_t startupFrames = 0;
int32_t thumbZero = 0, indexZero = 0, middleZero = 0;
volatile bool requestZero = false;
uint32_t generation = 0, sentGeneration = 0;
int remaining = 0;
int32_t sumThumb = 0, sumIndex = 0, sumMiddle = 0;

void acquire() {
  const uint32_t timestamp = micros();
  const int ref = analogRead(A0);         // pin 14, ANA4
  const int middleIn = analogRead(A1);    // pin 15, ANA3
  const int indexIn = analogRead(A2);     // pin 16, ANA2
  const int thumbIn = analogRead(A3);     // pin 17, ANA1
  const int16_t thumb = thumbFilter.push(thumbIn - ref);
  const int16_t indexFinger = indexFilter.push(indexIn - ref);
  const int16_t middle = middleFilter.push(middleIn - ref);
  // Keep the 1000-sample sums to preserve fractional-count offsets.
  // Automatic startup calibration does not depend on USB.
  if (startupFrames < settleFrames + zeroFrames) {
    if (startupFrames >= settleFrames) {
      thumbZero += thumb;
      indexZero += indexFinger;
      middleZero += middle;
    }
    ++startupFrames;
    return;
  }
  // Keep streaming with the previous offsets until all new offsets are ready.
  if (requestZero) {
    requestZero = false;
    if (!remaining) {
      remaining = zeroFrames + 4;  // Flush pre-click values from the median.
      sumThumb = sumIndex = sumMiddle = 0;
    }
  }
  if (remaining > 0) {
    if (remaining <= zeroFrames) {
      sumThumb += thumb;
      sumIndex += indexFinger;
      sumMiddle += middle;
    }
    if (--remaining == 0) {
      thumbZero = sumThumb;
      indexZero = sumIndex;
      middleZero = sumMiddle;
      ++generation;
    }
  }
  const uint32_t id = nextNumber++;
  const uint32_t slot = head;
  const uint32_t next = (slot + 1) & (queueSize - 1);
  if (next == tail) return;  // A sequence gap makes an overrun visible.
  samples[slot].number = id;
  samples[slot].timeUs = timestamp;
  samples[slot].generation = generation;
  samples[slot].thumb = thumb * zeroFrames - thumbZero;
  samples[slot].indexFinger = indexFinger * zeroFrames - indexZero;
  samples[slot].middle = middle * zeroFrames - middleZero;
  head = next;
}

void setup() {
  Serial.begin(115200);  // Native USB Serial
  analogReadResolution(12);
  analogReadAveraging(8);
  analogRead(A0);  // Finish ADC calibration before starting the timer.
  samplingTimer.priority(96);
  if (!samplingTimer.begin(acquire, periodUs)) {
    while (true) {
      if (Serial) Serial.println("Sampling timer unavailable");
      delay(1000);
    }
  }
}

void writeRosFrame(const Sample &s) {
  char line[64];
  int n = snprintf(line, sizeof(line), "$FS1,%lu,%lu,%ld,%ld,%ld",
                   (unsigned long)s.number, (unsigned long)s.timeUs,
                   (long)s.thumb, (long)s.indexFinger, (long)s.middle);
  if (n < 0 || n > int(sizeof(line)) - 7) return;
  uint16_t crc = 0xFFFF;
  for (int i = 1; i < n; ++i) {  // FS1 through the last digit, excluding '$'
    crc ^= uint16_t(line[i]) << 8;
    for (int bit = 0; bit < 8; ++bit)
      crc = (crc << 1) ^ ((crc & 0x8000) ? 0x1021 : 0);
  }
  snprintf(line + n, sizeof(line) - n, "*%04X\n", unsigned(crc));
  Serial.write((const uint8_t *)line, n + 6);
}

void loop() {
  // USB writes happen only here. Acquisition continues during USB stalls.
  if (!Serial) {
    tail = head;
    mode = 'N';
    return;
  }
  while (Serial.available()) {
    const int command = Serial.read();
    if (command == 'Z') requestZero = true;
    if (command == 'T' || command == 'F' || command == 'N' || command == 'R') mode = command;
  }
  if (tail == head || Serial.availableForWrite() < 64) return;
  // The ISR cannot reuse this slot until tail is advanced.
  const uint32_t slot = tail;
  const Sample s = {samples[slot].number, samples[slot].timeUs,
                    samples[slot].thumb, samples[slot].indexFinger, samples[slot].middle,
                    samples[slot].generation};
  tail = (slot + 1) & (queueSize - 1);
  if (sentGeneration != s.generation) {
    if (mode == 'F') Serial.println("ZEROED");
    if (mode == 'R') Serial.print("$FS1,ZEROED*6B72\n");
    sentGeneration = s.generation;
  }
  if (mode == 'R') {
    writeRosFrame(s);
  } else if (mode == 'F' || mode == 'T') {
    const int unit = mode == 'F' ? 1 : zeroFrames;
    Serial.printf("%lu,%lu,%d,%d,%d\n", (unsigned long)s.number,
                  (unsigned long)s.timeUs, int(s.thumb / unit),
                  int(s.indexFinger / unit), int(s.middle / unit));
  } else {
    Serial.print(s.thumb * newtonsPerCount / zeroFrames, 4);
    Serial.print(',');
    Serial.print(s.indexFinger * newtonsPerCount / zeroFrames, 4);
    Serial.print(',');
    Serial.println(s.middle * newtonsPerCount / zeroFrames, 4);
  }
}
