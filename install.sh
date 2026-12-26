#!/data/data/com.termux/files/usr/bin/bash
# ALEXIS installer for Termux. Run: bash install.sh
set -e

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
CFG_DIR="$HOME/.config/alexis"

echo "==> ALEXIS install: $APP_DIR"

if ! command -v pkg >/dev/null 2>&1; then
  echo "Ye script Termux ke andar chalani hai."
  exit 1
fi

echo "==> Packages install ho rahe hain (python, termux-api, git)"
pkg update -y >/dev/null 2>&1 || true
pkg install -y python termux-api git

echo "==> Permissions"
termux-wake-lock 2>/dev/null || true

echo "==> Config folder: $CFG_DIR"
mkdir -p "$CFG_DIR"
if [ ! -f "$CFG_DIR/alexis.env" ]; then
  cp "$APP_DIR/config.example.env" "$CFG_DIR/alexis.env"
  echo "    $CFG_DIR/alexis.env banaya (Instagram keys yahan dalo)"
fi

echo "==> 'alexis' command banaya"
cat > "$PREFIX/bin/alexis" <<EOF
#!/data/data/com.termux/files/usr/bin/bash
exec python3 "$APP_DIR/alexis.py" "\$@"
EOF
chmod +x "$PREFIX/bin/alexis"
chmod +x "$APP_DIR/alexis.py" "$APP_DIR/install.sh"

echo "==> Boot script (Termux:Boot app chahiye)"
mkdir -p "$HOME/.termux/boot"
sed "s|ALEXIS_APP_DIR|$APP_DIR|g" "$APP_DIR/boot/alexis-boot.sh.in" > "$HOME/.termux/boot/alexis-boot.sh"
chmod +x "$HOME/.termux/boot/alexis-boot.sh"

cat <<EOF

Install ho gaya.

Zaroori: F-Droid se ye apps install karo:
  - Termux:API   (mic, SMS, location, battery, torch, TTS ke liye)
  - Termux:Boot  (phone restart par ALEXIS khud chalu ho)

Chalane ke liye:
  alexis                # voice loop, hands-free
  alexis doctor         # check karo sab tools hain ya nahi

Pehli baar permissions maangi jayengi (mic, SMS, contacts, location) — Allow karo.
SMS ke liye: termux-sms-send permission aur default SMS app check karo.
Battery optimization me Termux ko 'Unrestricted' karo, warna screen off par mic band ho sakta hai.
ALEXIS ko background me chalane ke liye: Termux notification ko swipe mat karo,
Termux app ko recent apps se swipe karke band mat karo. Sirf Home dabao.

Instagram ke liye: $CFG_DIR/alexis.env me IG_ACCESS_TOKEN aur IG_USER_ID dalo.
EOF
