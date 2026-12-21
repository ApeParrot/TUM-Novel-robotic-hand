"""Run with python3 test/test_stream.py. No board or ROS installation required."""
import binascii
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import force_serial as node


def packet(frame, us, values="1000,-2000,0"):
    body = ("FS1,%s,%s,%s" % (frame, us, values)).encode()
    return b"$%s*%04X\n" % (body, binascii.crc_hqx(body, 65535))


class TestStream(unittest.TestCase):
    def test_ros_fields(self):
        from types import SimpleNamespace
        def factory():
            return SimpleNamespace(header=SimpleNamespace())
        msg = node.message(factory, 123, "hand", (42, 456, 1.0, -2.0, 3.0))
        self.assertEqual((msg.header.stamp, msg.header.frame_id), (123, "hand"))
        self.assertEqual((msg.frame, msg.time_us), (42, 456))
        self.assertEqual((msg.thumb_n, msg.index_n, msg.middle_n), (1.0, -2.0, 3.0))

    def test_fragmentation(self):
        data = b"$FS1,42,1234567,1000,-2000,0*9477\n"
        for i in range(len(data)+1):
            decoder = node.Decoder()
            rows = list(decoder.feed(data[:i])) + list(decoder.feed(data[i:]))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][:2], (42, 1234567))
            self.assertAlmostEqual(rows[0][2], 264 / 4095)
            self.assertAlmostEqual(rows[0][3], -528 / 4095)
            self.assertEqual(rows[0][4], 0)

    def test_recovery(self):
        d = node.Decoder()
        p = packet(2, 2000)
        data = (packet(1, 1000) + p.replace(b"1000", b"1001") + p[1:] +
                packet(2, 2000, "0,0,8190001") + packet(2, 2000, "0,0") +
                packet(2**32, 2000) + packet(2, 2000)[:-1] + packet(3, 3000) +
                packet(3, 3000) + p + packet(4, 4000))
        self.assertEqual([x[0] for x in d.feed(data)], [1, 3, 4])
        self.assertEqual(d.missing, 1)
        self.assertEqual(d.invalid, 8)
        self.assertFalse(list(d.feed(b"?" * 10000)))
        self.assertLessEqual(len(d.buf), 64)
        self.assertEqual(next(d.feed(packet(5, 5000)))[0], 5)

    def test_legacy(self):
        line = b"1,1000,-100,0,5000\n"
        self.assertFalse(list(node.Decoder().feed(line)))
        self.assertEqual(len(list(node.Decoder(True).feed(b"ZEROED\r\n" + line))), 1)

    def test_rollover(self):
        d = node.Decoder()
        rows = list(d.feed(packet(0xffffffff, 2**32-500) + packet(0, 500)))
        self.assertEqual(len(rows), 2)
        self.assertEqual(d.missing, 0)

    @patch.object(node.serial, "Serial")
    def test_serial_loop(self, serial):
        dev = serial.return_value.__enter__.return_value
        data = b"".join(packet(i, 1000*i) for i in range(10000))
        chunks = iter(data[i:i+127] for i in range(0, len(data), 127))
        dev.in_waiting = 127
        dev.read.side_effect = lambda _: next(chunks)
        rows = []
        node.stream("fake", False, lambda: len(rows) < 10000, rows.append,
                    self.fail, lambda: None)
        dev.write.assert_called_once_with(b"R")
        self.assertEqual([x[0] for x in rows], list(range(10000)))
        self.assertEqual(rows[-1][1], 9999000)


if __name__ == "__main__":
    unittest.main()
