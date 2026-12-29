from __future__ import annotations

import socket
import threading
import time

from truepov.config import NETCON_HOST, NETCON_PORT
from truepov.models import SyncState


def sanitize_spec_name(name: str) -> str:
    cleaned = "".join(
        ch
        for ch in str(name or "")
        if ord(ch) >= 32 and ord(ch) != 127 and ch not in ('"', ";", "\\", "\u0085", "\u2028", "\u2029")
    )
    return cleaned.strip()


def build_spec_cmd_for(
    target_sid: str,
    target_name: str,
    observer_slots: dict[str, int],
    p_names: dict[str, str],
    attempt: int,
) -> str:
    cname = sanitize_spec_name(p_names.get(target_sid, "")) or sanitize_spec_name(target_name)
    slot = observer_slots.get(target_sid)
    strat = attempt % 3
    if strat == 0 or slot is None:
        if cname:
            return f'spec_player "{cname}"'
        if slot is not None:
            return f"spec_player {10 if slot == 0 else slot}"
        return ""
    if strat == 1:
        return f"spec_player {10 if slot == 0 else slot}"
    return f"spec_player {slot}"


def build_spec_commands(
    target_sid: str,
    target_name: str,
    observer_slots: dict[str, int],
    p_names: dict[str, str],
    attempt: int = 0,
    *,
    lock_accid: int | None = None,
    force_lock_zero: bool = False,
) -> list[str]:
    spec_cmd = build_spec_cmd_for(target_sid, target_name, observer_slots, p_names, attempt)
    cmds = ["spec_autodirector 0"]
    if lock_accid is not None:
        cmds.append(f"spec_lock_to_accountid {lock_accid}")
    elif force_lock_zero:
        cmds.append("spec_lock_to_accountid 0")
    if spec_cmd:
        cmds.append(spec_cmd)
    cmds.append("spec_mode 2")
    return cmds


class NetconWorker(threading.Thread):
    def __init__(self, sync_state: SyncState, auto_cvars: bool = True):
        super().__init__(daemon=True)
        self.sync_state = sync_state
        self.auto_cvars = auto_cvars
        self.stop_flag = False
        self._sock: socket.socket | None = None
        self._send_lock = threading.Lock()
        self._wake_event = threading.Event()
        self._connected_event = threading.Event()
        self._radar_hidden = False
        self.auto_hide_radar = True
        self._voice_modified = False

    def is_connected(self) -> bool:
        with self._send_lock:
            return self._sock is not None

    def ensure_connected(self, timeout: float = 0.8) -> bool:
        if self.is_connected():
            return True
        self._wake_event.set()
        self._connected_event.wait(timeout)
        return self.is_connected()

    def send_cmd(self, cmd: str) -> bool:
        cleaned = str(cmd or "").strip()
        if not cleaned:
            return False
        failed = False
        with self._send_lock:
            if self._sock:
                try:
                    self._sock.sendall((cleaned + "\n").encode("utf-8"))
                    return True
                except OSError:
                    self._sock = None
                    self._connected_event.clear()
                    failed = True
        if failed:
            with self.sync_state.lock:
                self.sync_state.netcon_connected = False
        return False

    def mark_radar_hidden(self):
        with self._send_lock:
            self._radar_hidden = True

    def set_auto_hide_radar(self, enabled: bool):
        with self._send_lock:
            self.auto_hide_radar = bool(enabled)

    def hide_radar(self) -> bool:
        sent = self.send_cmd("cl_drawhud_force_radar -1")
        if sent:
            self.mark_radar_hidden()
        return sent

    def sync_radar_cvar(self, hide: bool, in_menu: bool = False) -> bool:
        hide = bool(hide)
        self.set_auto_hide_radar(hide)
        if hide:
            return self.hide_radar() if not in_menu else False
        sent = self.send_cmd("cl_drawhud_force_radar 0")
        if sent:
            with self._send_lock:
                self._radar_hidden = False
        return sent

    def restore_radar(self) -> bool:
        with self._send_lock:
            if self._radar_hidden and self._sock:
                try:
                    self._sock.sendall(b"cl_drawhud_force_radar 0\n")
                    self._radar_hidden = False
                    return True
                except OSError:
                    pass
        return False

    def set_voice_indices(self, lo: int, hi: int) -> bool:
        lo_i = int(lo)
        hi_i = int(hi)
        sent = self.send_cmd(f"tv_listen_voice_indices {lo_i}; tv_listen_voice_indices_h {hi_i}")
        if sent:
            with self._send_lock:
                self._voice_modified = (lo_i != 0 or hi_i != 0)
        return sent

    def restore_voice(self) -> bool:
        with self._send_lock:
            if self._voice_modified and self._sock:
                try:
                    self._sock.sendall(b"tv_listen_voice_indices 0; tv_listen_voice_indices_h 0\n")
                    self._voice_modified = False
                    return True
                except OSError:
                    pass
        return False

    def stop_and_restore(self):
        restored_r = self.restore_radar()
        restored_v = self.restore_voice()
        self.stop_flag = True
        self._wake_event.set()
        if restored_r or restored_v:
            time.sleep(0.05)

    def run(self):
        while not self.stop_flag:
            self._wake_event.clear()
            sock = None
            try:
                sock = socket.create_connection((NETCON_HOST, NETCON_PORT), timeout=0.5)
                sock.settimeout(0.5)
                with self._send_lock:
                    self._sock = sock
                    self._connected_event.set()
                with self.sync_state.lock:
                    self.sync_state.netcon_connected = True

                if self.auto_cvars:
                    with self._send_lock:
                        hide_r = self.auto_hide_radar
                    radar_cvar = "cl_drawhud_force_radar -1" if hide_r else "cl_drawhud_force_radar 0"
                    if (
                        self.send_cmd(f"{radar_cvar}; cl_demo_predict 1; spec_show_xray 0; cl_spec_show_bindings 0")
                        and hide_r
                    ):
                        self.mark_radar_hidden()

                while not self.stop_flag:
                    try:
                        chunk = sock.recv(4096)
                        if not chunk:
                            break
                    except socket.timeout:
                        continue
            except OSError:
                self._wake_event.wait(1.5)
            finally:
                with self._send_lock:
                    if self._sock is sock:
                        self._sock = None
                        self._connected_event.clear()
                with self.sync_state.lock:
                    self.sync_state.netcon_connected = False
                if sock:
                    try:
                        sock.close()
                    except OSError:
                        pass
