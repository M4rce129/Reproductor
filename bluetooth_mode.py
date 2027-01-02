"""Controla el modo receptor Bluetooth mediante BlueZ."""

import subprocess


class BluetoothModeError(RuntimeError):
    """Error al cambiar el estado Bluetooth del adaptador."""


def _run_bluetoothctl(*arguments: str) -> None:
    command = ["bluetoothctl", *arguments]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise BluetoothModeError(
            f"No se pudo ejecutar «{' '.join(command)}»: {error}"
        ) from error

    output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    failed = result.returncode != 0 or any(
        marker in output.lower()
        for marker in ("failed", "no default controller", "not available")
    )
    if failed:
        detail = output or f"bluetoothctl terminó con código {result.returncode}"
        raise BluetoothModeError(f"Falló «{' '.join(command)}»: {detail}")


def set_bluetooth_sink_mode(activate: bool) -> None:
    """Habilita o deshabilita que otros dispositivos encuentren y emparejen el PC."""
    if activate:
        completed: list[tuple[str, ...]] = []
        commands = (
            ("power", "on"),
            ("pairable", "on"),
            ("discoverable", "on", "0"),
        )
        try:
            for command in commands:
                _run_bluetoothctl(*command)
                completed.append(command)
        except BluetoothModeError as error:
            if any(command[0] in {"pairable", "discoverable"} for command in completed):
                rollback_errors = []
                for command in (("discoverable", "off"), ("pairable", "off")):
                    try:
                        _run_bluetoothctl(*command)
                    except BluetoothModeError as rollback_error:
                        rollback_errors.append(str(rollback_error))
                if rollback_errors:
                    raise BluetoothModeError(
                        f"{error}. También falló la limpieza: {'; '.join(rollback_errors)}"
                    ) from error
            raise
        return

    errors = []
    for command in (("discoverable", "off"), ("pairable", "off")):
        try:
            _run_bluetoothctl(*command)
        except BluetoothModeError as error:
            errors.append(str(error))
    if errors:
        raise BluetoothModeError("; ".join(errors))
