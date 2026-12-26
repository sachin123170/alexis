#!/usr/bin/env python3
"""ALEXIS - Termux voice assistant (hands-free, screen-off friendly).

Usage:
  alexis                 voice loop (default)
  alexis text            typed commands (testing)
  alexis run "<command>" one command
  alexis doctor          check what is installed
  alexis config ...      show/change settings
  alexis update          git pull latest code
"""

import re
import sys
import time

from alexis_core import brain, config, instagram, storage, termux

BANNER = "ALEXIS"

STOP_PHRASES = {
    "so jao", "so ja", "so jana", "so", "stop", "chup raho", "chup ho jao",
    "band karo", "sunna band karo", "sunna band", "rest karo", "sleep",
}


def process_due(say) -> None:
    """Fire reminders and scheduled Instagram posts that are due."""
    for item in storage.pop_due("reminders.json"):
        text = str(item.get("text", "Reminder"))
        termux.notify("ALEXIS Reminder", text)
        say(f"Yaad dila raha hoon: {text}")
    for job in storage.pop_due("ig_queue.json"):
        try:
            instagram.publish(job.get("url", ""), job.get("caption", ""), bool(job.get("reel")))
            msg = "Scheduled Instagram post ho gaya."
            termux.notify("ALEXIS", msg)
        except Exception as exc:  # noqa: BLE001
            msg = f"Scheduled Instagram post fail: {exc}"
            termux.notify("ALEXIS", msg)
        say(msg)


def _strip_wake(text: str) -> str:
    return brain.strip_wake(text)


def _has_wake(low: str, wake_words) -> bool:
    if any(w in low for w in wake_words):
        return True
    return any(v in low for v in brain.WAKE_VARIANTS)


def _similar(a: str, b: str) -> bool:
    """True if one text mostly repeats the other (used to ignore our own voice)."""
    a, b = brain.norm(a), brain.norm(b)
    if not a or not b:
        return False
    return a == b or a in b or b in a


def voice_loop() -> int:
    settings = storage.get_settings()
    lang = str(settings.get("lang", "hi-IN"))
    rate = str(settings.get("rate", "1.0"))
    mode = str(settings.get("mode", "wake"))
    do_speak = bool(settings.get("speak", True))
    wake_words = ("alexis", settings.get("wake_word", "alexis"))
    wake_words = tuple({w.lower() for w in wake_words if w})

    a = brain.Alexis()
    termux.wake_lock()
    last_reply = {"text": ""}

    def say(text: str) -> None:
        print(f"ALEXIS: {text}", flush=True)
        config.log(f"REPLY {text}")
        last_reply["text"] = text
        if do_speak:
            ok, serr = termux.speak(text, lang, rate)
            if not ok:
                print(f"[bol nahi paya: {serr}]", flush=True)
                config.log(f"SPEAK_ERR {serr}")

    if mode == "wake":
        say("ALEXIS so raha hai. Bulane ke liye Alexis bolo.")
    else:
        say("ALEXIS ready hai. Apna kaam bolo.")
    # wake mode: so kar shuru karo. Ek command ke baad wapas so jao.
    sleeping = mode == "wake"
    last_tick = 0.0
    last_err = ""
    last_empty = 0.0

    try:
        while True:
            now = time.time()
            if now - last_tick >= 1.0:
                last_tick = now
                process_due(say)

            heard, err = termux.listen()
            if err:
                if "install nahi hai" in err:
                    say("Termux API install nahi hai. Pehle pkg install termux-api karo aur Termux:API app install karo.")
                    return 2
                if err != last_err:
                    last_err = err
                    print(f"[mic error: {err}]", flush=True)
                    config.log(f"LISTEN_ERR {err}")
                time.sleep(0.5)
                continue
            last_err = ""
            if not heard:
                if not sleeping:
                    # "Alexis" suna tha par command nahi aaya: wapas so jao.
                    sleeping = True
                    print("[wapas so gaya]", flush=True)
                    config.log("SLEEP_EMPTY")
                now = time.time()
                if now - last_empty >= 15.0:
                    last_empty = now
                    print("[kuch sunai nahi diya]", flush=True)
                    config.log("HEARD_EMPTY")
                time.sleep(0.3)
                continue

            config.log(f"HEARD {heard}")
            print(f"YOU: {heard}", flush=True)
            low = brain.norm(heard)
            if not low:
                continue
            # Apni hi aawaz mic me aaye to ignore karo (loop se bachne ke liye).
            if last_reply["text"] and _similar(heard, last_reply["text"]):
                config.log("HEARD_SELF ignored")
                continue
            last_reply["text"] = ""

            if sleeping:
                if not _has_wake(low, wake_words):
                    continue
                sleeping = False
                heard = _strip_wake(heard)
                low = brain.norm(heard)
                if not low:
                    say("Haan, bolo.")
                    continue
            elif mode == "wake":
                # wake word ke baad wala hissa hi command hai.
                heard = _strip_wake(heard)
                low = brain.norm(heard)
                if not low:
                    say("Haan, bolo.")
                    continue

            if low in STOP_PHRASES:
                sleeping = True
                say("Theek hai, main so raha hoon. Jab zaroorat ho, Alexis bolo.")
                continue

            try:
                reply = a.handle(heard)
            except Exception as exc:  # noqa: BLE001
                config.log(f"ERROR {type(exc).__name__}: {exc}")
                print(f"[error: {exc}]", flush=True)
                reply = "Kuch gadbad ho gayi. Dobara bolo."
            if reply:
                say(reply)
            else:
                say("Haan, bolo.")
            if mode == "wake":
                # Kaam ho gaya. Ab khud so jao, agli baar "Alexis" par jagenge.
                sleeping = True
    except KeyboardInterrupt:
        print("\nALEXIS: Band kar raha hoon.", flush=True)
        return 0
    finally:
        termux.wake_unlock()


def text_mode() -> int:
    a = brain.Alexis()
    print("ALEXIS text mode. 'exit' se band karo.")
    while True:
        process_due(lambda t: print(f"ALEXIS: {t}"))
        try:
            line = input("You: ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if line.strip().lower() in ("exit", "quit", "band"):
            return 0
        reply = a.handle(line)
        if reply:
            print(f"ALEXIS: {reply}")


def run_once(command: str) -> int:
    a = brain.Alexis()
    reply = a.handle(command)
    print(reply or "")
    return 0


def test_cmd() -> int:
    """Speaker + mic self-test with clear output."""
    settings = storage.get_settings()
    lang = str(settings.get("lang", "hi-IN"))
    rate = str(settings.get("rate", "1.0"))
    print("1) Speaker test...")
    ok, err = termux.speak("ALEXIS speaker test. Sunai de raha hai?", lang, rate)
    print("   Speaker:", "OK" if ok else f"FAIL ({err})")
    print("2) Mic test: ab bolo...")
    heard, lerr = termux.listen(timeout=30)
    if lerr:
        print(f"   Mic: FAIL ({lerr})")
    elif not heard:
        print("   Mic: khali. Kuch sunai nahi diya.")
        print("   Check: Termux:API ko mic permission, internet, aur Google speech service on ho.")
    else:
        print(f"   Mic: OK, suna: {heard}")
    config.log(f"TEST speaker={ok} mic_err={lerr} heard={heard}")
    return 0 if ok and not lerr and heard else 1


def doctor() -> int:
    tools = [
        "termux-speech-to-text", "termux-tts-speak", "termux-location", "termux-sms-send",
        "termux-telephony-call", "termux-contact-list", "termux-battery-status", "termux-torch",
        "termux-volume", "termux-clipboard-set", "termux-clipboard-get", "termux-notification",
        "termux-vibrate", "termux-open", "termux-wake-lock", "am", "monkey", "git",
    ]
    print(f"Config folder: {config.home_dir()}")
    print("Termux tools:")
    for t in tools:
        print(f"  {'OK ' if termux.available(t) else 'NO '} {t}")
    ig_ok = bool(__import__("os").environ.get("IG_ACCESS_TOKEN") and __import__("os").environ.get("IG_USER_ID"))
    print(f"Instagram API: {'configured' if ig_ok else 'not configured (alexis.env)'}")
    s = storage.get_settings()
    print(f"Settings: mode={s['mode']} lang={s['lang']} rate={s['rate']} speak={s['speak']}")
    return 0


def config_cmd(args) -> int:
    s = storage.get_settings()
    if not args:
        for k in ("mode", "lang", "rate", "speak", "wake_word"):
            print(f"{k} = {s.get(k)}")
        print("Badalne ke liye: alexis config mode always")
        return 0
    if len(args) == 1:
        key = args[0]
        if key not in s:
            print(f"Unknown setting: {key}. Available: mode, lang, rate, speak, wake_word")
            return 1
        print(f"{key} = {s.get(key)}")
        return 0
    key, val = args[0], args[1]
    if key not in s:
        print(f"Unknown setting: {key}. Available: mode, lang, rate, speak, wake_word")
        return 1
    if key == "speak":
        val = val.lower() in ("1", "true", "yes", "on", "haan")
    elif key == "mode" and val not in ("wake", "always"):
        print("mode sirf 'wake' ya 'always' ho sakta hai.")
        return 1
    elif key == "rate":
        try:
            float(val)
        except ValueError:
            print("rate ek number hona chahiye, jaise 1.0")
            return 1
    s[key] = val
    storage.save("settings.json", s)
    print(f"{key} = {val} set ho gaya.")
    return 0


def update_cmd() -> int:
    import subprocess
    p = subprocess.run(["git", "-C", str(config.APP_DIR), "pull", "--ff-only"], capture_output=True, text=True)
    print((p.stdout or p.stderr or "").strip())
    # Purane settings me mode=always pada ho to naya default wake kar do.
    if p.returncode == 0:
        s = storage.get_settings()
        if s.get("mode") == "always":
            s["mode"] = "wake"
            storage.save("settings.json", s)
            print("mode = wake set ho gaya (bulane par hi chalega).")
    return p.returncode


USAGE = """ALEXIS - Termux voice assistant

  alexis                    voice loop (hands-free)
  alexis text               typed commands
  alexis run "<command>"    one command (test)
  alexis test               speaker + mic self-test
  alexis doctor             check installed tools
  alexis config [key] [val] settings dekho/badlo
  alexis update             GitHub se latest code lao
"""


def main(argv) -> int:
    config.load_env()
    if not argv:
        return voice_loop()
    cmd = argv[0].lower()
    if cmd in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if cmd == "text":
        return text_mode()
    if cmd == "run":
        if len(argv) < 2:
            print('Usage: alexis run "time batao"')
            return 1
        return run_once(" ".join(argv[1:]))
    if cmd == "test":
        return test_cmd()
    if cmd == "doctor":
        return doctor()
    if cmd == "config":
        return config_cmd(argv[1:])
    if cmd == "update":
        return update_cmd()
    print(USAGE)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
