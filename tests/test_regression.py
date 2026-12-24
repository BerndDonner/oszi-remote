"""Offline regression tests using the original GW Instek GDS-1054B captures."""

from __future__ import annotations

import csv
import math
import statistics
import struct
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from unittest.mock import patch

import matplotlib

matplotlib.use("Agg")  # The suite must work without a display or an oscilloscope.

import matplotlib.pyplot as plt

from scope_noise_hist.cli import main
from scope_noise_hist.gds_reader import GDSMemoryReader, read_waveform_once
from scope_noise_hist.io import write_csv
from scope_noise_hist.stats import mean, stddev_sample
from scope_noise_hist.types import Waveform
from scope_noise_hist.viewer import Viewer

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "gds1000b"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class Capture:
    raw_name: str
    csv_name: str
    payload_offset: int
    sample_count: int = 1000

    @property
    def payload_end(self) -> int:
        return self.payload_offset + 2 * self.sample_count

    def raw_bytes(self) -> bytes:
        return (FIXTURE_DIR / self.raw_name).read_bytes()

    def expected_volts(self) -> list[float]:
        # Original CSV from Projekt_Normalverteilung: one voltage per row,
        # no header. Do not regenerate these reference values with our parser.
        with (FIXTURE_DIR / self.csv_name).open(newline="", encoding="utf-8") as f:
            return [float(row[0]) for row in csv.reader(f)]

    def expected_raw(self) -> tuple[int, ...]:
        # Fixed payload offsets from the original captures. struct supplies
        # an independent big-endian signed int16 interpretation of the bytes.
        payload = self.raw_bytes()[self.payload_offset : self.payload_end]
        return struct.unpack(f">{self.sample_count}h", payload)


CAPTURES = (
    Capture("instek_raw.txt", "instek.csv", payload_offset=511),
    Capture("instek_raw01.txt", "instek01.csv", payload_offset=539),
)


class ReplaySerial:
    """Replay capture bytes a few at a time instead of opening a real port."""

    def __init__(self, data: bytes, chunk_size: int = 17):
        self.remaining = bytearray(data)
        self.chunk_size = chunk_size
        self.commands: list[bytes] = []
        self.flush_count = 0
        self.closed = False

    @property
    def in_waiting(self) -> int:
        return min(len(self.remaining), self.chunk_size)

    def read(self, size: int) -> bytes:
        count = min(size, self.in_waiting)
        chunk = bytes(self.remaining[:count])
        del self.remaining[:count]
        return chunk

    def write(self, data: bytes) -> int:
        self.commands.append(data)
        return len(data)

    def flush(self) -> None:
        self.flush_count += 1

    def __enter__(self) -> ReplaySerial:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.closed = True


class WaveformRegressionTests(unittest.TestCase):
    def assert_volts_match(self, actual: list[float], capture: Capture) -> None:
        expected = capture.expected_volts()
        self.assertEqual(len(expected), capture.sample_count)
        self.assertEqual(len(actual), capture.sample_count)
        for index, (voltage, reference) in enumerate(
            zip(actual, expected, strict=True)
        ):
            self.assertTrue(
                math.isclose(voltage, reference, rel_tol=1e-12, abs_tol=1e-12),
                f"{capture.raw_name}, sample {index}: {voltage!r} V != {reference!r} V",
            )

    def assert_capture_matches(self, waveform: Waveform, capture: Capture) -> None:
        self.assertEqual(tuple(waveform.raw_int16), capture.expected_raw())
        self.assert_volts_match(waveform.volts, capture)

    def test_real_captures_match_legacy_csv(self) -> None:
        for capture in CAPTURES:
            with self.subTest(capture=capture.raw_name):
                data = capture.raw_bytes()
                self.assertEqual(data[capture.payload_end :], b"\n")
                waveform = GDSMemoryReader().feed(data)
                self.assertIsNotNone(waveform)
                self.assert_capture_matches(waveform, capture)

    def test_chunked_transfers_complete_at_last_payload_byte(self) -> None:
        for capture in CAPTURES:
            data = capture.raw_bytes()
            for size in (1, 2, 7, 31, 255, 1024):
                with self.subTest(capture=capture.raw_name, chunk_size=size):
                    reader = GDSMemoryReader()
                    for start in range(0, len(data), size):
                        stop = min(start + size, len(data))
                        result = reader.feed(data[start:stop])
                        if start < capture.payload_end <= stop:
                            # No extra newline/packet may be needed after the
                            # full IEEE 488.2 binary block has arrived.
                            self.assertIsNotNone(result)
                            self.assert_capture_matches(result, capture)
                        else:
                            self.assertIsNone(result)

    def test_truncated_payload_waits_for_missing_byte(self) -> None:
        for capture in CAPTURES:
            with self.subTest(capture=capture.raw_name):
                data = capture.raw_bytes()
                reader = GDSMemoryReader()
                self.assertIsNone(reader.feed(data[: capture.payload_end - 1]))
                self.assertIsNone(reader.feed(b""))
                # Deliver the final payload byte, deliberately without the LF.
                waveform = reader.feed(
                    data[capture.payload_end - 1 : capture.payload_end]
                )
                self.assertIsNotNone(waveform)
                self.assert_capture_matches(waveform, capture)
                self.assertIsNone(reader.feed(b"\n"))

    def test_buffered_second_frame_uses_its_own_vertical_scale(self) -> None:
        reader = GDSMemoryReader()
        first, second = CAPTURES
        result = reader.feed(first.raw_bytes() + second.raw_bytes())
        self.assertIsNotNone(result)
        self.assert_capture_matches(result, first)
        result = reader.feed(b"")
        self.assertIsNotNone(result)
        self.assert_capture_matches(result, second)
        self.assertIsNone(reader.feed(b""))

    def test_statistics_match_standard_library_reference(self) -> None:
        for capture in CAPTURES:
            with self.subTest(capture=capture.raw_name):
                waveform = GDSMemoryReader().feed(capture.raw_bytes())
                self.assertIsNotNone(waveform)
                reference = capture.expected_volts()
                self.assertAlmostEqual(
                    mean(waveform.volts), statistics.mean(reference), places=12
                )
                self.assertAlmostEqual(
                    stddev_sample(waveform.volts),
                    statistics.stdev(reference),
                    places=12,
                )

    def test_viewer_time_series_histogram_and_gaussian_fit(self) -> None:
        for capture in CAPTURES:
            with self.subTest(capture=capture.raw_name):
                waveform = GDSMemoryReader().feed(capture.raw_bytes())
                self.assertIsNotNone(waveform)
                reference = capture.expected_volts()
                viewer = Viewer(waveform.volts, bins=20)
                try:
                    self.assert_volts_match(
                        list(viewer.ax_time.lines[0].get_ydata()), capture
                    )
                    bars = viewer.ax_hist.patches
                    self.assertEqual(len(bars), 20)
                    self.assertEqual(
                        sum(bar.get_height() for bar in bars), capture.sample_count
                    )
                    gaussian = statistics.NormalDist(
                        mu=statistics.mean(reference), sigma=statistics.stdev(reference)
                    )
                    fit = viewer.ax_hist.lines[0]
                    self.assertEqual(len(fit.get_ydata()), 20)
                    for x, y, bar in zip(
                        fit.get_xdata(), fit.get_ydata(), bars, strict=True
                    ):
                        self.assertAlmostEqual(
                            x, bar.get_x() + bar.get_width() / 2, places=12
                        )
                        self.assertAlmostEqual(
                            y,
                            capture.sample_count * bar.get_width() * gaussian.pdf(x),
                            places=9,
                        )
                    viewer.set_view(Viewer.VIEW_TIME)
                    self.assertTrue(viewer.ax_time.get_visible())
                    self.assertFalse(viewer.ax_hist.get_visible())
                    viewer.set_view(Viewer.VIEW_HIST)
                    self.assertFalse(viewer.ax_time.get_visible())
                    self.assertTrue(viewer.ax_hist.get_visible())
                finally:
                    plt.close(viewer.fig)

    def test_timeout_without_complete_waveform(self) -> None:
        replay = ReplaySerial(b"")
        with (
            patch("scope_noise_hist.gds_reader.serial.Serial", return_value=replay),
            patch("scope_noise_hist.gds_reader.time.time", side_effect=[0.0, 1.0]),
        ):
            with self.assertRaises(TimeoutError):
                read_waveform_once("fixture-port", timeout_s=0.5)
        self.assertTrue(replay.closed)

    def test_cli_replays_real_serial_data_and_exports_csv_and_png(self) -> None:
        for capture in CAPTURES:
            with (
                self.subTest(capture=capture.raw_name),
                tempfile.TemporaryDirectory() as tmp,
            ):
                replay = ReplaySerial(capture.raw_bytes())
                directory = Path(tmp)
                csv_path = directory / "out" / "waveform.csv"
                png_path = directory / "out" / "waveform.png"
                try:
                    with (
                        patch(
                            "scope_noise_hist.gds_reader.serial.Serial",
                            return_value=replay,
                        ) as port,
                        patch(
                            "matplotlib.pyplot.show",
                            side_effect=AssertionError("Unexpected GUI"),
                        ),
                    ):
                        main(
                            [
                                "--port",
                                "fixture-port",
                                "--channel",
                                "2",
                                "--bins",
                                "20",
                                "--csv",
                                str(csv_path),
                                "--png",
                                str(png_path),
                                "--no-show",
                            ]
                        )
                    port.assert_called_once_with(
                        "fixture-port", baudrate=115200, timeout=0.1
                    )
                    self.assertEqual(
                        replay.commands, [b":HEADer ON\n", b":ACQ2:MEM?\n"]
                    )
                    self.assertEqual(replay.flush_count, 2)
                    self.assertTrue(replay.closed)

                    with csv_path.open(newline="", encoding="utf-8") as f:
                        rows = csv.DictReader(f)
                        self.assertEqual(
                            rows.fieldnames, ["index", "value", "raw_int16"]
                        )
                        output = list(rows)
                    self.assertEqual(
                        [int(row["index"]) for row in output],
                        list(range(capture.sample_count)),
                    )
                    self.assertEqual(
                        tuple(int(row["raw_int16"]) for row in output),
                        capture.expected_raw(),
                    )
                    self.assert_volts_match(
                        [float(row["value"]) for row in output], capture
                    )
                    png = png_path.read_bytes()
                    self.assertTrue(png.startswith(PNG_SIGNATURE))
                    self.assertGreater(len(png), len(PNG_SIGNATURE))

                    # Export must not overwrite previously acquired measurements.
                    original_csv = csv_path.read_bytes()
                    waveform = GDSMemoryReader().feed(capture.raw_bytes())
                    self.assertIsNotNone(waveform)
                    with self.assertRaises(FileExistsError):
                        write_csv(csv_path, waveform)
                    self.assertEqual(csv_path.read_bytes(), original_csv)
                finally:
                    plt.close("all")


if __name__ == "__main__":
    unittest.main()
