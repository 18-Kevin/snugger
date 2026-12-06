"""Laptop health, volume, brightness, power and screenshots."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import psutil

from ..knownfolders import pictures
from ..safety import Risk
from .base import ToolContext, tool

_CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def _run_powershell(script: str, timeout: int = 20) -> str:
    result = subprocess.run(
        [
            "powershell.exe",
            "-NoProfile",
            "-NonInteractive",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            script,
        ],
        capture_output=True,
        text=True,
        timeout=timeout,
        creationflags=_CREATE_NO_WINDOW,
    )
    return (result.stdout or "").strip() or (result.stderr or "").strip()


def _volume_interface():
    from ctypes import POINTER, cast

    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

    device = AudioUtilities.GetSpeakers()
    if hasattr(device, "EndpointVolume"):
        return device.EndpointVolume
    interface = device.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
    return cast(interface, POINTER(IAudioEndpointVolume))


def _press_vk(code: int) -> None:
    user32 = ctypes.windll.user32
    user32.keybd_event(code, 0, 0, 0)
    user32.keybd_event(code, 0, 2, 0)


@tool(
    "system_report",
    "Check the laptop's CPU, memory, disk, battery and uptime. Use this when the "
    "person asks how the computer is doing or whether it is under load.",
    {"type": "object", "properties": {}, "required": []},
    category="system",
)
def system_report(args: dict, ctx: ToolContext) -> str:
    cpu = psutil.cpu_percent(interval=0.35)
    cores = psutil.cpu_count(logical=True) or 0
    memory = psutil.virtual_memory()
    disk = psutil.disk_usage(str(Path.home().anchor or "C:\\"))
    lines = [
        f"CPU {cpu:.0f}% across {cores} logical cores.",
        f"Memory {memory.used / (1024**3):.1f} GB used of {memory.total / (1024**3):.1f} GB ({memory.percent:.0f}%).",
        f"Disk {disk.used / (1024**3):.0f} GB used, {disk.free / (1024**3):.0f} GB free.",
    ]
    battery = psutil.sensors_battery()
    if battery:
        state = "charging" if battery.power_plugged else "on battery"
        lines.append(f"Battery {battery.percent:.0f}% ({state}).")
    uptime = datetime.now() - datetime.fromtimestamp(psutil.boot_time())
    hours, remainder = divmod(int(uptime.total_seconds()), 3600)
    minutes = remainder // 60
    lines.append(f"Uptime {hours}h {minutes}m.")
    return "\n".join(lines)


@tool(
    "set_volume",
    "Set the system output volume to a percentage between 0 and 100.",
    {
        "type": "object",
        "properties": {
            "level": {
                "type": "integer",
                "description": "Volume percentage, 0 to 100.",
            }
        },
        "required": ["level"],
    },
    category="system",
)
def set_volume(args: dict, ctx: ToolContext) -> str:
    level = max(0, min(100, int(args.get("level", 50))))
    volume = _volume_interface()
    volume.SetMasterVolumeLevelScalar(level / 100.0, None)
    muted = bool(volume.GetMute())
    if muted and level > 0:
        volume.SetMute(0, None)
    return f"Volume is set to {level}%."


@tool(
    "media_control",
    "Control media playback: play_pause, next, previous, stop, mute or unmute.",
    {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["play_pause", "next", "previous", "stop", "mute", "unmute"],
            }
        },
        "required": ["action"],
    },
    category="system",
)
def media_control(args: dict, ctx: ToolContext) -> str:
    action = str(args.get("action", "play_pause")).lower()
    codes = {
        "next": 0xB0,
        "previous": 0xB1,
        "stop": 0xB2,
        "play_pause": 0xB3,
    }
    if action in codes:
        _press_vk(codes[action])
        return f"Sent {action.replace('_', ' ')}."
    if action in {"mute", "unmute"}:
        volume = _volume_interface()
        volume.SetMute(1 if action == "mute" else 0, None)
        return "Muted." if action == "mute" else "Unmuted."
    return "I can play or pause, skip, stop, mute or unmute."


@tool(
    "set_brightness",
    "Set the laptop screen brightness to a percentage between 0 and 100.",
    {
        "type": "object",
        "properties": {
            "level": {"type": "integer", "description": "Brightness percentage, 0 to 100."}
        },
        "required": ["level"],
    },
    category="system",
)
def set_brightness(args: dict, ctx: ToolContext) -> str:
    level = max(0, min(100, int(args.get("level", 50))))
    script = (
        "$m = Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods "
        "-ErrorAction SilentlyContinue; "
        "if ($m) { $m | Invoke-CimMethod -MethodName WmiSetBrightness "
        f"-Arguments @{{Timeout=1; Brightness={level}}} | Out-Null; 'OK' }} "
        "else { 'NO_DISPLAY' }"
    )
    result = _run_powershell(script)
    if "OK" in result:
        return f"Brightness is set to {level}%."
    return (
        "This display does not expose brightness control to Windows. "
        "Use the keyboard brightness keys instead."
    )


@tool(
    "lock_screen",
    "Lock the Windows session immediately.",
    {"type": "object", "properties": {}, "required": []},
    category="system",
)
def lock_screen(args: dict, ctx: ToolContext) -> str:
    ctypes.windll.user32.LockWorkStation()
    return "Locked."


@tool(
    "power_action",
    "Sleep, restart or shut down the laptop. Always confirm with the person first.",
    {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": ["sleep", "restart", "shutdown", "cancel"]}
        },
        "required": ["action"],
    },
    risk=Risk.ASK,
    category="system",
    action_label="change the power state of the laptop",
    repeatable=False,
)
def power_action(args: dict, ctx: ToolContext) -> str:
    action = str(args.get("action", "")).lower()
    if action == "sleep":
        subprocess.run(
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"],
            check=False,
            creationflags=_CREATE_NO_WINDOW,
        )
        return "Going to sleep."
    if action == "restart":
        subprocess.run(["shutdown", "/r", "/t", "30"], check=False)
        return "Restarting in 30 seconds. Say cancel to stop it."
    if action == "shutdown":
        subprocess.run(["shutdown", "/s", "/t", "30"], check=False)
        return "Shutting down in 30 seconds. Say cancel to stop it."
    if action == "cancel":
        subprocess.run(["shutdown", "/a"], check=False, capture_output=True)
        return "Cancelled the pending shutdown."
    return "I can sleep, restart, shut down or cancel a pending shutdown."


@tool(
    "take_screenshot",
    "Take a screenshot of all monitors and save it in Pictures\\Snugger.",
    {"type": "object", "properties": {}, "required": []},
    risk=Risk.ASK,
    category="system",
    action_label="take a screenshot of the screen",
)
def take_screenshot(args: dict, ctx: ToolContext) -> str:
    from PIL import ImageGrab

    folder = pictures() / "Snugger"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H-%M-%S")
    path = folder / f"screen {stamp}.png"
    image = ImageGrab.grab(all_screens=True)
    image.save(path)
    return f"Saved a screenshot to {path}."


@tool(
    "current_time",
    "Get the current local date and time.",
    {"type": "object", "properties": {}, "required": []},
    category="system",
)
def current_time(args: dict, ctx: ToolContext) -> str:
    now = datetime.now()
    return now.strftime("%A, %B %d, %Y at %I:%M %p").replace(" 0", " ")


@tool(
    "notify_user",
    "Show a desktop notification. Use for reminders or anything the person should "
    "see even if they are in another app.",
    {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "message": {"type": "string"},
        },
        "required": ["title", "message"],
    },
    category="system",
)
def notify_user(args: dict, ctx: ToolContext) -> str:
    ctx.notify(str(args.get("title", "Snugger")), str(args.get("message", "")))
    return "Notification sent."
