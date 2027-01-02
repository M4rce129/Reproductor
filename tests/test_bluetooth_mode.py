import subprocess
import unittest
from unittest.mock import patch

from bluetooth_mode import BluetoothModeError, set_bluetooth_sink_mode


class SetBluetoothSinkModeTests(unittest.TestCase):
    @patch("bluetooth_mode.subprocess.run")
    def test_enables_adapter_pairing_and_discovery(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "", "")

        set_bluetooth_sink_mode(True)

        self.assertEqual(
            [entry.args[0] for entry in run.call_args_list],
            [
                ["bluetoothctl", "power", "on"],
                ["bluetoothctl", "pairable", "on"],
                ["bluetoothctl", "discoverable", "on", "0"],
            ],
        )
        self.assertTrue(all(entry.kwargs["timeout"] == 10 for entry in run.call_args_list))

    @patch("bluetooth_mode.subprocess.run")
    def test_disables_discovery_and_pairing_without_powering_off_adapter(self, run):
        run.return_value = subprocess.CompletedProcess([], 0, "", "")

        set_bluetooth_sink_mode(False)

        self.assertEqual(
            [entry.args[0] for entry in run.call_args_list],
            [
                ["bluetoothctl", "discoverable", "off"],
                ["bluetoothctl", "pairable", "off"],
            ],
        )

    @patch("bluetooth_mode.subprocess.run")
    def test_rolls_back_pairing_if_discovery_cannot_be_enabled(self, run):
        run.side_effect = [
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 1, "", "Failed to set discoverable on"),
            subprocess.CompletedProcess([], 0, "", ""),
            subprocess.CompletedProcess([], 0, "", ""),
        ]

        with self.assertRaisesRegex(BluetoothModeError, "Failed to set discoverable on"):
            set_bluetooth_sink_mode(True)

        self.assertEqual(
            [entry.args[0] for entry in run.call_args_list],
            [
                ["bluetoothctl", "power", "on"],
                ["bluetoothctl", "pairable", "on"],
                ["bluetoothctl", "discoverable", "on", "0"],
                ["bluetoothctl", "discoverable", "off"],
                ["bluetoothctl", "pairable", "off"],
            ],
        )

    @patch("bluetooth_mode.subprocess.run")
    def test_attempts_both_disable_commands_before_reporting_failure(self, run):
        run.side_effect = [
            subprocess.CompletedProcess([], 1, "", "Failed to set discoverable off"),
            subprocess.CompletedProcess([], 0, "", ""),
        ]

        with self.assertRaisesRegex(BluetoothModeError, "Failed to set discoverable off"):
            set_bluetooth_sink_mode(False)

        self.assertEqual(run.call_count, 2)

    @patch("bluetooth_mode.subprocess.run", side_effect=FileNotFoundError("bluetoothctl"))
    def test_reports_missing_bluetoothctl(self, run):
        with self.assertRaisesRegex(BluetoothModeError, "bluetoothctl"):
            set_bluetooth_sink_mode(True)


if __name__ == "__main__":
    unittest.main()
