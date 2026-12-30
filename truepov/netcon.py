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
        if self.stop_flag:
            return False
        if self.is_connected():
            return True
        self._wake_event.set()
        self._connected_event.wait(timeout)
        return (not self.stop_flag) and self.is_connected()

    def _invalidate_socket(self, sock: socket.socket | None = None) -> None:
        to_close: socket.socket | None = None
        cleared = False
        with self._send_lock:
            target = self._sock if sock is None else sock
            if target is not None and self._sock is target:
                self._sock = None
                self._radar_hidden = False
                self._voice_modified = False
                self._connected_event.clear()
                cleared = True
            to_close = target
        if cleared:
            with self.sync_state.lock:
                if not self.is_connected():
                    self.sync_state.netcon_connected = False
        if to_close is not None:
            try:
                to_close.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            try:
                to_close.close()
            except OSError:
                pass

    def send_cmd(self, cmd: str) -> bool:
        cleaned = str(cmd or "").strip()
        if not cleaned:
            return False
        failed_sock: socket.socket | None = None
        with self._send_lock:
            sock = self._sock
            if sock:
                try:
                    sock.sendall((cleaned + "\n").encode("utf-8"))
                    return True
                except OSError:
                    failed_sock = sock
        if failed_sock is not None:
            self._invalidate_socket(failed_sock)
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
        failed_sock: socket.socket | None = None
        with self._send_lock:
            sock = self._sock
            if self._radar_hidden and sock:
                try:
                    sock.sendall(b"cl_drawhud_force_radar 0\n")
                    self._radar_hidden = False
                    return True
                except OSError:
                    failed_sock = sock
        if failed_sock is not None:
            self._invalidate_socket(failed_sock)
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
        failed_sock: socket.socket | None = None
        with self._send_lock:
            sock = self._sock
            if self._voice_modified and sock:
                try:
                    sock.sendall(b"tv_listen_voice_indices 0; tv_listen_voice_indices_h 0\n")
                    self._voice_modified = False
                    return True
                except OSError:
                    failed_sock = sock
        if failed_sock is not None:
            self._invalidate_socket(failed_sock)
        return False

    def stop_and_restore(self):
        self.stop_flag = True
        self._wake_event.set()
        restored_r = self.restore_radar()
        restored_v = self.restore_voice()
        if restored_r or restored_v:
            time.sleep(0.05)
        self._invalidate_socket()

    def run(self):
        while not self.stop_flag:
            self._wake_event.clear()
            sock = None
            try:
                sock = socket.create_connection((NETCON_HOST, NETCON_PORT), timeout=0.5)
                if self.stop_flag:
                    break
                sock.settimeout(0.5)
                with self._send_lock:
                    if self.stop_flag:
                        break
                    self._sock = sock
                    self._connected_event.set()
                    with self.sync_state.lock:
                        self.sync_state.netcon_connected = True
                        in_menu = self.sync_state.activity == "menu"

                if self.auto_cvars and not self.stop_flag:
                    with self._send_lock:
                        hide_r = self.auto_hide_radar
                    if hide_r and not in_menu:
                        init_cmd = "cl_drawhud_force_radar -1; cl_demo_predict 1; spec_show_xray 0; cl_spec_show_bindings 0"
                        if not self.stop_flag and self.send_cmd(init_cmd):
                            self.mark_radar_hidden()
                    elif not hide_r:
                        self.send_cmd("cl_drawhud_force_radar 0; cl_demo_predict 1; spec_show_xray 0; cl_spec_show_bindings 0")
                    else:
                        self.send_cmd("cl_demo_predict 1; spec_show_xray 0; cl_spec_show_bindings 0")

                while not self.stop_flag:
                    with self._send_lock:
                        if self._sock is not sock:
                            break
                    try:
                        chunk = sock.recv(4096)
                        if not chunk:
                            break
                    except socket.timeout:
                        continue
            except OSError:
                if not self.stop_flag:
                    self._wake_event.wait(1.5)
            finally:
                self._invalidate_socket(sock)
