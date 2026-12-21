import csv
import binascii
import os
os.environ.pop("FORCESCOPE_LEGACY", None)
import runpy
import tempfile
from pathlib import Path
from datetime import datetime

Reader = runpy.run_path(str(Path(__file__).with_name("ForceScope.pyw")))["Reader"]


class Stream:
    in_waiting = 0
    def __init__(self, reader):
        self.reader = reader
        self.n = 0

    def reset_input_buffer(self):
        pass

    def write(self, data):
        assert data == b"R"

    def read(self, size):
        block = []
        for i in range(self.n, self.n + 10):
            seq = (4294967000 + i) % 2**32
            us = (4294960000 + 1000*i) % 2**32
            body = f"FS1,{seq},{us},100000,-200000,0"
            if i == 30:
                block.append("$FS1,30,30000,1,2,3*0000\n")
            block.append(f"${body}*{binascii.crc_hqx(body.encode(),65535):04X}\n")
        self.n += 10
        if self.n == 30000:
            self.reader.stop.set()
        return "".join(block).encode()


if __name__ == "__main__":
    reader = Reader()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "trial.csv"
        reader.recorder.start(path)
        reader.receive(Stream(reader))
        reader.recorder.finish()
        with path.open(newline="") as file:
            rows = list(csv.DictReader(file))
        assert reader.invalid == 1
        assert len(rows) == 30000 and reader.recorder.lost == 0
        assert rows[-1]["time_s"] == "29.999000"
        stamps = [datetime.fromisoformat(r["timestamp_utc"][:-1]) for r in rows]
        assert all((b-a).total_seconds() == 0.001 for a,b in zip(stamps, stamps[1:]))
        for name, value in zip(("thumb_N","index_N","middle_N"), (100,-200,0)):
            assert abs(float(rows[-1][name]) - value*264/4095) < 1e-6
        reader.recorder.start(Path(directory)/"gap.csv")
        reader.recorder.append([(0,1,1,2,3),(2000,3,1,2,3)])
        reader.recorder.finish()
        assert reader.recorder.lost == 1
        print("Passed 30,000 frames, clock and frame rollover, UTC spacing, force units and gap detection.")
