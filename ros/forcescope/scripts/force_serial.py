#!/usr/bin/env python3
"""ForceScope USB serial node for ROS Noetic and Humble."""
import binascii
import os
import re
import time

import serial

SCALE = 264.0 / 4095000
MASK = 0xffffffff
FIELDS = re.compile(rb"(\d{1,10}),(\d{1,10}),(-?\d{1,7}),(-?\d{1,7}),(-?\d{1,7})")


class Decoder:
    def __init__(self, legacy=False):
        self.legacy = legacy
        self.buf = b""
        self.last = None
        self.invalid = self.missing = 0

    def parse(self, line):
        if not self.legacy:
            # A new marker supersedes a truncated or unterminated frame.
            start = line.rfind(b"$")
            if start < 0:
                return
            if start:
                self.invalid += 1
            body, _, check = line[start+1:].partition(b"*")
            if not body.startswith(b"FS1,") or check != b"%04X" % binascii.crc_hqx(body, 0xffff):
                return
            line = body[4:]
        fields = FIELDS.fullmatch(line)
        if not fields:
            return
        frame, us, *counts = map(int, fields.groups())
        if frame > MASK or us > MASK or any(abs(c) > 8190000 for c in counts):
            return
        if self.last is not None:
            gap = (frame - self.last[0]) & MASK
            dt = (us - self.last[1]) & MASK
            if not 0 < gap < 0x80000000 or not 0 < dt < 0x80000000:
                return
            self.missing += gap - 1
        self.last = frame, us
        return frame, us, *(c * SCALE for c in counts)

    def feed(self, chunk):
        lines = (self.buf + chunk).split(b"\n")
        self.buf = lines.pop()
        if len(self.buf) > 64:
            # Never treat the numeric suffix of a long legacy line as valid.
            self.buf = b"!" + self.buf[-63:]
        for line in lines:
            if line == (b"ZEROED\r" if self.legacy else b"$FS1,ZEROED*6B72"):
                continue
            sample = self.parse(line)
            if sample is None:
                self.invalid += 1
            else:
                yield sample


def stream(port, legacy, running, publish, warn, spin):
    mode = b"F" if legacy else b"R"
    if legacy:
        warn("Legacy F mode has no header or checksum")
    while running():
        decoder = Decoder(legacy)
        try:
            with serial.Serial(port, 115200, timeout=0.05, write_timeout=0.5,
                               exclusive=True) as dev:
                dev.reset_input_buffer()
                dev.write(mode)
                last = report = time.monotonic()
                previous = (0, 0)
                while running():
                    data = dev.read(min(4096, dev.in_waiting or 1))
                    for sample in decoder.feed(data):
                        publish(sample)
                        last = time.monotonic()
                    now = time.monotonic()
                    if now - report >= 1:
                        stats = decoder.invalid, decoder.missing
                        if stats != previous:
                            warn("Session totals: %d rejected, %d missing frames" % stats)
                            previous = stats
                        report = now
                    if now - last > 3:
                        warn("No valid %s frames on %s. Check firmware and legacy setting."
                             % (mode.decode(), port))
                        break
                    spin()
        except (OSError, serial.SerialException) as exc:
            warn("Serial error on %s: %s" % (port, exc))
        if running():
            time.sleep(1)


def message(message_type, stamp, frame_id, sample):
    msg = message_type()
    msg.header.stamp = stamp
    msg.header.frame_id = frame_id
    msg.frame, msg.time_us, msg.thumb_n, msg.index_n, msg.middle_n = sample
    return msg


def noetic():
    import rospy
    from forcescope.msg import FingerForces
    rospy.init_node("force_serial")
    pub = rospy.Publisher("finger_forces", FingerForces, queue_size=100, tcp_nodelay=True)
    frame_id = rospy.get_param("~frame_id", "hand")
    stream(rospy.get_param("~port", "/dev/ttyACM0"), rospy.get_param("~legacy", False),
           lambda: not rospy.is_shutdown(),
           lambda s: pub.publish(message(FingerForces, rospy.Time.now(), frame_id, s)),
           rospy.logwarn, lambda: None)


def humble():
    import rclpy
    from forcescope.msg import FingerForces
    from rclpy.executors import ExternalShutdownException
    rclpy.init()
    node = rclpy.create_node("force_serial")
    try:
        port = node.declare_parameter("port", "/dev/ttyACM0").value
        legacy = node.declare_parameter("legacy", False).value
        frame_id = node.declare_parameter("frame_id", "hand").value
        pub = node.create_publisher(FingerForces, "finger_forces", 100)
        clock = node.get_clock()

        def publish(sample):
            pub.publish(message(FingerForces, clock.now().to_msg(), frame_id, sample))

        stream(port, legacy, rclpy.ok, publish, node.get_logger().warning,
               lambda: rclpy.spin_once(node, timeout_sec=0.0))
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    {"1": noetic, "2": humble}[os.environ["ROS_VERSION"]]()
