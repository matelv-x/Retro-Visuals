"""Use the SG1 simulated hardware for Silence without changing saved settings."""

import os
from pathlib import Path
import subprocess
import tempfile
from urllib.parse import urlsplit


OUTPUT_SETTINGS = frozenset((
    "audio_enable", "chevron_motors_enable", "stepper_motor_enable", "dhd_enable",
))


def mode_file(base_path):
    return Path(base_path) / "config" / ".retro-silence"


def configure(app):
    app.retro_silence_active = mode_file(app.base_path).is_file()
    if not app.retro_silence_active:
        return None
    from electronics_none import ElectronicsNone

    os.environ["ALSA_CONFIG_PATH"] = str(Path(app.base_path) / "config/retro-silence-alsa.conf")
    original_get = app.cfg.get

    def effective_setting(key):
        return False if key in OUTPUT_SETTINGS else original_get(key)

    app.cfg.get = effective_setting
    app.log.log("Retro Silence: simulated hardware, speaker and physical DHD disabled")
    return ElectronicsNone()


def status(gate):
    active = gate.app.retro_silence_active
    requested = mode_file(gate.base_path).is_file()
    return {"success": True, "active": active, "requested": requested}


def is_legacy_toggle(data):
    fields = OUTPUT_SETTINGS - {"dhd_enable"}
    if data.keys() != fields:
        return False
    audio = data["audio_enable"]
    return type(audio) is bool and all(value is audio for value in data.values())


def update_request(handler, body):
    headers = handler.headers
    content_type = headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    origin = headers.get("Origin")
    fetch_site = headers.get("Sec-Fetch-Site")
    rejected = {"success": False, "message": "Use a same-origin JSON request."}
    if content_type != "application/json" or fetch_site not in (None, "same-origin"):
        return rejected

    if origin is not None:
        host = headers.get("Host", "")
        try:
            source = urlsplit(origin)
            backend = urlsplit("//" + host)
        except ValueError:
            return rejected

        # Apache replaces the backend Host and appends the public Host last.
        # Only use that value when the request came over the loopback proxy.
        if (handler.client_address[0] in ("127.0.0.1", "::1")
                and backend.hostname in ("localhost", "127.0.0.1", "::1")):
            forwarded = headers.get_all("X-Forwarded-Host", [])
            if forwarded:
                host = forwarded[-1].rsplit(",", 1)[-1].strip()

        if (source.scheme not in ("http", "https") or not source.netloc
                or source.netloc.lower() != host.lower()):
            return rejected
    return update(handler.stargate, body)


def update(gate, body):
    enabled = body.get("enabled") if isinstance(body, dict) else None
    if type(enabled) is not bool:
        return {"success": False, "message": "Expected a boolean enabled value."}
    if not gate.app.is_daemon:
        return {"success": False, "message": "Silence requires the Stargate service."}
    alarm = getattr(gate, "alarm_clock", None)
    if (gate.wormhole_active or gate.address_buffer_outgoing or gate.address_buffer_incoming
            or getattr(gate, "centre_button_outgoing", False)
            or getattr(gate, "centre_button_incoming", False)
            or getattr(gate, "lamp_mode", False)
            or getattr(gate, "spoken_call", None)
            or (alarm and alarm.is_active())):
        return {"success": False, "message": "Wait until the gate and its outputs are idle."}

    path = mode_file(gate.base_path)
    old = path.is_file()
    try:
        if enabled and not gate.app.retro_silence_active:
            gate.chevrons.all_off(False)
            gate.dialer.hardware.clear_lights()
            gate.wh_manager.animation_manager.clear_wormhole()
            gate.ring.release()
        set_requested(path, enabled)
        if gate.app.retro_silence_active != enabled:
            subprocess.run(
                ["systemd-run", "--quiet", "--on-active=2s", "--",
                 "/usr/bin/systemctl", "restart", "stargate.service"],
                capture_output=True, check=True, timeout=5,
            )
    except Exception as exc:
        set_requested(path, old)
        gate.log.log(f"Retro Silence transition failed: {exc}")
        return {"success": False, "message": "Could not prepare or restart the gate."}

    return status(gate)


def set_requested(path, enabled):
    if enabled and not path.is_file():
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name,
                                         delete=False) as marker:
            temporary = Path(marker.name)
        try:
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
    elif not enabled:
        path.unlink(missing_ok=True)
