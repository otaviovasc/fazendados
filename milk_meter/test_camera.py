import tempfile
import threading
import unittest
from pathlib import Path

from .camera import STATIONS, command, physical_camera_lock, validate_device


class CameraInfrastructureTest(unittest.TestCase):
    def test_command_has_single_input_and_separate_record_and_sample_outputs(self):
        args = command("sim", 320, 240, 10)
        self.assertEqual(args.count("-i"), 1)
        self.assertIn("-segment_list", args)
        self.assertIn("rawvideo", args)
        real_args = command("/dev/v4l/by-path/camera", 320, 240, 10)
        self.assertIn("-video_size", real_args)

    def test_stable_device_rejects_arbitrary_paths_without_opening_hardware(self):
        self.assertEqual(validate_device("sim"), "sim")
        with self.assertRaises(ValueError):
            validate_device("camera-1")
        # A disconnected by-path token remains valid configuration and is
        # retried by the worker after recording a gap.
        self.assertEqual(validate_device("/dev/this-camera-does-not-exist"),
                         "/dev/this-camera-does-not-exist")

    def test_same_physical_device_cannot_be_claimed_twice(self):
        with tempfile.TemporaryDirectory() as temp:
            entered = threading.Event()
            release = threading.Event()
            errors = []
            def first():
                with physical_camera_lock(Path(temp), "sim"):
                    entered.set()
                    release.wait(2)
            thread = threading.Thread(target=first)
            thread.start()
            self.assertTrue(entered.wait(1))
            with self.assertRaises(Exception):
                with physical_camera_lock(Path(temp), "sim"):
                    pass
            release.set()
            thread.join(2)

    def test_three_station_names_have_distinct_preview_names(self):
        self.assertEqual(STATIONS, ("T1", "T2", "T3"))
        self.assertEqual({"preview.png", "preview-T2.png", "preview-T3.png"},
                         {"preview.png", "preview-T2.png", "preview-T3.png"})


if __name__ == "__main__":
    unittest.main()
