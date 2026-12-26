"""Thin wrappers around Termux:API commands.

Every function fails soft: if the command is missing or Android says no,
we return an error message instead of crashing.
"""

import json
import re
import shutil
import subprocess


def available(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def _run(args, timeout=30):
    if not available(args[0]):
        if args[0].startswith("termux-"):
            return 127, "", f"{args[0]} install nahi hai (pkg install termux-api + Termux:API app)"
        return 127, "", f"{args[0]} command nahi mila"
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"{args[0]} timeout ho gaya"
    except Exception as exc:  # noqa: BLE001
        return 1, "", str(exc)


# ---------- voice ----------

def speak(text: str, lang: str = "hi-IN", rate: str = "1.0"):
    clean = re.sub(r"[*`#_~]", "", text or "")
    clean = " ".join(clean.split())
    if not clean:
        return True, ""
    code, _, err = _run(["termux-tts-speak", "-l", lang, "-r", str(rate), clean], timeout=180)
    if code == 0:
        return True, ""
    # Agar selected language ka voice nahi hai, phone ki default language try karo.
    code2, _, err2 = _run(["termux-tts-speak", "-r", str(rate), clean], timeout=180)
    if code2 == 0:
        return True, ""
    return False, err2 or err


def _pick_heard(out: str) -> str:
    """Speech output has many lines: partial guesses, then final guesses.

    The longest line is usually the complete sentence. Also accepts JSON.
    """
    lines = [ln.strip() for ln in (out or "").splitlines() if ln.strip()]
    if not lines:
        return ""
    joined = "\n".join(lines)
    if joined.startswith("{"):
        try:
            d = json.loads(joined)
        except ValueError:
            d = None
        if isinstance(d, dict):
            for key in ("result", "text", "values"):
                val = d.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
                if isinstance(val, list) and val:
                    return str(val[0]).strip()
            return ""
    return max(lines, key=lambda s: (len(s.split()), len(s)))


def listen(timeout: int = 60):
    """One utterance -> (text, error). Empty text means nothing was recognized."""
    code, out, err = _run(["termux-speech-to-text", "-p"], timeout=timeout)
    if code != 0 and "illegal option" in (err or "").lower():
        code, out, err = _run(["termux-speech-to-text"], timeout=timeout)
    if code != 0:
        return None, err or "sun nahi paya"
    return _pick_heard(out), None


# ---------- phone tools ----------

def battery():
    code, out, err = _run(["termux-battery-status"], timeout=15)
    if code != 0:
        return None, err
    try:
        d = json.loads(out)
    except ValueError:
        return None, "battery jawab galat aaya"
    return d, None


def location():
    code, out, err = _run(["termux-location", "-p", "network"], timeout=40)
    if code != 0:
        return None, err
    try:
        return json.loads(out), None
    except ValueError:
        return None, "location jawab galat aaya"


def sms_send(number: str, text: str):
    code, _, err = _run(["termux-sms-send", "-n", number, text], timeout=30)
    return code == 0, err


def call(number: str):
    code, _, err = _run(["termux-telephony-call", number], timeout=30)
    return code == 0, err


def contacts():
    code, out, err = _run(["termux-contact-list"], timeout=20)
    if code != 0:
        return None, err
    try:
        data = json.loads(out)
        return data if isinstance(data, list) else [], None
    except ValueError:
        return None, "contacts jawab galat aaya"


def torch(state: str):
    code, _, err = _run(["termux-torch", state], timeout=10)
    return code == 0, err


def volume(stream: str = "music", level=None):
    if level is None:
        code, out, err = _run(["termux-volume"], timeout=10)
        if code != 0:
            return None, err
        try:
            return json.loads(out), None
        except ValueError:
            return None, "volume list nahi mila"
    code, _, err = _run(["termux-volume", stream, str(int(level))], timeout=10)
    return code == 0, err


def clipboard_set(text: str):
    code, _, err = _run(["termux-clipboard-set", text], timeout=10)
    return code == 0, err


def clipboard_get():
    code, out, err = _run(["termux-clipboard-get"], timeout=10)
    return (out, None) if code == 0 else (None, err)


def notify(title: str, content: str):
    code, _, err = _run(["termux-notification", "-t", title, "-c", content], timeout=10)
    return code == 0, err


def vibrate(ms: int = 400):
    code, _, err = _run(["termux-vibrate", "-d", str(int(ms))], timeout=10)
    return code == 0, err


def open_url(url: str):
    code, _, err = _run(["termux-open", url], timeout=20)
    return code == 0, err


def launch_app(package: str):
    """Start an app. Try 'am start' with the launcher activity, then monkey."""
    activity = ""
    if available("cmd"):
        code, out, _ = _run(["cmd", "package", "resolve-activity", "--brief", package], timeout=15)
        if code == 0 and out:
            lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
            if lines and "/" in lines[-1]:
                activity = lines[-1]
    if activity and available("am"):
        code, out, err = _run(["am", "start", "-n", activity], timeout=20)
        if code == 0 and "Error" not in out and "Exception" not in out:
            return True, ""
    if available("monkey"):
        code, out, err = _run(
            ["monkey", "-p", package, "-c", "android.intent.category.LAUNCHER", "1"], timeout=20
        )
        if code == 0 and "No activities found" not in (out + err):
            return True, ""
    return False, f"{package} nahi khula"


def wake_lock():
    code, _, err = _run(["termux-wake-lock"], timeout=10)
    return code == 0, err


def wake_unlock():
    code, _, err = _run(["termux-wake-unlock"], timeout=10)
    return code == 0, err
