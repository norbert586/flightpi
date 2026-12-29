#!/usr/bin/env bash
# Installs FlightPi, or repairs an install. Safe to run again.
#
#   curl -fsSL https://raw.githubusercontent.com/norbert586/flightpi/flightpi-v2/install.sh | sudo bash
set -euo pipefail
umask 022

REPO="${FLIGHTPI_REPO:-https://github.com/norbert586/flightpi}"
BRANCH="${1:-flightpi-v2}"
ROOT=/opt/flightpi
STATE=/var/lib/flightpi

say() { printf '\n== %s\n' "$*"; }
stop() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }
as_flightpi() { runuser -u flightpi -- "$@"; }
works() { (cd "$1" 2>/dev/null && as_flightpi env PYTHONDONTWRITEBYTECODE=1 python3 -m pibase --check >/dev/null 2>&1); }

main() {
  [ "$(id -u)" = 0 ] || stop "run this with sudo."
  systemctl is-active --quiet NetworkManager ||
    stop "this needs Raspberry Pi OS Bookworm or newer (NetworkManager isn't running)."

  say "Installing packages (a few minutes on a Pi Zero)"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq git python3-flask python3-waitress python3-pil python3-numpy python3-requests \
    python3-cairo python3-qrcode python3-spidev python3-gpiozero python3-lgpio fonts-b612 curl dnsmasq-base polkitd

  if command -v raspi-config >/dev/null; then
    say "Turning on the screen connection"
    raspi-config nonint do_spi 0
    [ -n "$(raspi-config nonint get_wifi_country || true)" ] || raspi-config nonint do_wifi_country US
  fi

  say "Setting up the flightpi user and folders"
  id flightpi >/dev/null 2>&1 ||
    useradd --system --home-dir "$STATE" --no-create-home --shell /usr/sbin/nologin flightpi
  for group in spi gpio video; do
    if getent group "$group" >/dev/null; then usermod -aG "$group" flightpi; fi
  done
  install -d -o flightpi -g flightpi "$ROOT" "$ROOT/releases"
  install -d -o flightpi -g flightpi -m 750 "$STATE"

  say "Downloading FlightPi ($BRANCH)"
  if [ -d "$ROOT/repo" ]; then
    as_flightpi git -C "$ROOT/repo" remote set-url origin "$REPO"
  else
    as_flightpi git init -q --bare "$ROOT/repo"
    as_flightpi git -C "$ROOT/repo" remote add origin "$REPO"
  fi
  as_flightpi git -C "$ROOT/repo" fetch -q --depth 1 origin "$BRANCH"
  commit="$(as_flightpi git -C "$ROOT/repo" rev-parse FETCH_HEAD)"
  release="$ROOT/releases/$commit"
  if ! works "$release"; then  # not here yet, or damaged
    rm -rf "$release.part"
    as_flightpi mkdir "$release.part"
    as_flightpi git -C "$ROOT/repo" archive "$commit" | as_flightpi tar -x -C "$release.part"
    works "$release.part" || stop "this version failed its own check. Nothing was changed."
    rm -rf "$release"
    as_flightpi mv "$release.part" "$release"
  fi

  bring_over_old_version

  say "Setting it to start by itself"
  printf 'FLIGHTPI_BRANCH=%s\n' "$BRANCH" >/etc/flightpi.env
  install -m 755 "$release/deploy/preflight.py" "$ROOT/preflight.py"
  install -m 644 "$release/deploy/flightpi.service" /etc/systemd/system/flightpi.service
  install -d /etc/polkit-1/rules.d /etc/NetworkManager/conf.d /etc/NetworkManager/dnsmasq-shared.d
  install -m 644 "$release/deploy/50-flightpi.rules" /etc/polkit-1/rules.d/50-flightpi.rules
  install -m 644 "$release/deploy/networkmanager.conf" /etc/NetworkManager/conf.d/flightpi.conf
  install -m 644 "$release/deploy/hotspot-dns.conf" /etc/NetworkManager/dnsmasq-shared.d/flightpi.conf
  nmcli general reload || true

  # The old version would fight over the screen, so it's turned off, not deleted.
  for old in flight-display flight-web; do
    if [ -e "/etc/systemd/system/$old.service" ]; then systemctl disable --now "$old" || true; fi
  done

  current="$(readlink -f "$ROOT/current" || true)"
  if [ -n "$current" ] && [ "$current" != "$release" ] && [ -d "$current" ]; then
    as_flightpi ln -sfn "$current" "$ROOT/previous"
  fi
  as_flightpi ln -sfn "$release" "$ROOT/current"
  as_flightpi rm -f "$STATE/update-pending.json"

  systemctl daemon-reload
  systemctl enable -q flightpi
  systemctl restart flightpi || true

  say "Checking that it's running"
  for _ in $(seq 30); do
    if systemctl is-active --quiet flightpi && curl -fsS -o /dev/null http://127.0.0.1/api/status; then
      address="$(hostname -I | awk '{print $1}')"
      say "Done. Open http://${address:-the address on the FlightPi screen} on your phone."
      if [ ! -e /dev/spidev0.0 ]; then echo "Restart the Pi once to turn the screen on: sudo reboot"; fi
      return
    fi
    if [ ! -e /dev/spidev0.0 ]; then
      say "Installed. Restart the Pi once to turn the screen on: sudo reboot"
      return
    fi
    sleep 2
  done
  journalctl -u flightpi -n 30 --no-pager
  stop "it installed but isn't staying up. The lines above say why."
}

# Copies your location and old flight log from the first FlightPi, if they're here.
bring_over_old_version() {
  local old lat lon
  for old in /home/*/flightpi /home/*/flight-display; do
    [ -e "$old/flight.py" ] || continue
    if [ ! -e "$STATE/settings.json" ]; then
      lat="$(sed -nE 's/^ME_LAT *= *(-?[0-9.]+).*/\1/p' "$old/flight.py" | head -1)"
      lon="$(sed -nE 's/^ME_LON *= *(-?[0-9.]+).*/\1/p' "$old/flight.py" | head -1)"
      if [ -n "$lat" ] && [ -n "$lon" ]; then
        printf '{"lat": %s, "lon": %s}\n' "$lat" "$lon" >"$STATE/settings.json"
        chown flightpi:flightpi "$STATE/settings.json"
        echo "Kept your location from the old version."
      fi
    fi
    if [ -e "$old/flight_log.db" ] && [ ! -e "$STATE/old-flight-log.db" ]; then
      install -o flightpi -g flightpi -m 640 "$old/flight_log.db" "$STATE/old-flight-log.db"
      echo "Saved a copy of your old flight log."
    fi
  done
}

main
