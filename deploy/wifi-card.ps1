# Puts a WiFi network and a login key onto the Pi's memory card, for when the Pi
# doesn't know the WiFi you're on. Run it on Windows with the card in the PC.
#
# The Pi does the work the next time it starts, then removes everything this left on the card.
param([string]$Card, [string]$Wifi, [string]$User = 'airpi', [string]$HostName = 'airpi.local')

& {
    $ErrorActionPreference = 'Stop'
    $utf8 = New-Object Text.UTF8Encoding $false

    # 1. The card
    if (-not $Card) {
        $found = @(Get-PSDrive -PSProvider FileSystem | ForEach-Object { $_.Root } |
            Where-Object { (Test-Path "${_}cmdline.txt" -ErrorAction SilentlyContinue) -and (Test-Path "${_}config.txt" -ErrorAction SilentlyContinue) })
        if ($found.Count -eq 0) { Write-Host "`nStopped: I can't see the Pi's card. Push it in again, wait 10 seconds, and rerun this." -ForegroundColor Yellow; return }
        if ($found.Count -gt 1) { Write-Host "`nStopped: I see more than one Pi card ($($found -join ', ')). Leave only one in." -ForegroundColor Yellow; return }
        $Card = $found[0]
    }
    Write-Host "Found the Pi's card at $Card"

    # 2. The WiFi, using the password this PC already saved
    if (-not $Wifi) { $Wifi = (Read-Host "Type the WiFi name the Pi should join").Trim() }
    if (-not $Wifi) { Write-Host "`nStopped: no WiFi name." -ForegroundColor Yellow; return }
    $saved = @(netsh wlan show profile "name=$Wifi" key=clear)
    $name = $saved | Select-String 'SSID name\s+:\s+"(.+)"' | Select-Object -First 1
    $key = $saved | Select-String 'Key Content\s+:\s(.+)$' | Select-Object -First 1
    if ($name) { $Wifi = $name.Matches[0].Groups[1].Value }
    if ($key) { $pass = $key.Matches[0].Groups[1].Value; Write-Host "Using the password this PC has saved for '$Wifi'" }
    else { $pass = Read-Host "This PC has no saved password for '$Wifi'. Type it" }
    if ($pass.Length -lt 8 -or $pass.Length -gt 63) { Write-Host "`nStopped: a WiFi password has 8 to 63 characters." -ForegroundColor Yellow; return }

    # 3. A login key just for the Pi. An existing one is reused, never replaced.
    $ssh = Join-Path $HOME '.ssh'
    $keyFile = Join-Path $ssh 'flightpi'
    New-Item -ItemType Directory -Force $ssh | Out-Null
    if (-not (Test-Path $keyFile)) {
        Start-Process ssh-keygen -ArgumentList "-q -t ed25519 -N `"`" -C flightpi -f `"$keyFile`"" -NoNewWindow -Wait
    }
    if (-not (Test-Path "$keyFile.pub")) { Write-Host "`nStopped: couldn't make a login key. Nothing on the card was changed." -ForegroundColor Yellow; return }
    $public = [IO.File]::ReadAllText("$keyFile.pub").Trim()

    $config = Join-Path $ssh 'config'
    $before = if (Test-Path $config) { [IO.File]::ReadAllText($config) } else { '' }
    if ($before -notmatch '(?m)^\s*Host\s+flightpi\s*$') {
        $gap = if ($before) { "`n`n" } else { '' }
        [IO.File]::AppendAllText($config, "${gap}Host flightpi`n    HostName $HostName`n    User $User`n    IdentityFile ~/.ssh/flightpi`n    IdentitiesOnly yes`n", $utf8)
    }

    # 4. What the Pi runs once. The first thing it does is put its normal startup back.
    $escape = { param($text) $text.Replace('\', '\\') -replace '^ ', '\s' }
    $job = @'
#!/bin/bash
main() {
  here="$(dirname "$0")"
  exec >"$here/flightpi-setup.log" 2>&1
  sed -i 's| systemd\.run=.*$||' "$here/cmdline.txt" && echo "startup: back to normal"

  umask 077
  net=/etc/NetworkManager/system-connections/flightpi-wifi.nmconnection
  cat >"$net" <<'END_OF_WIFI'
[connection]
id=@WIFI@
uuid=@UUID@
type=wifi
autoconnect-priority=10

[wifi]
mode=infrastructure
ssid=@WIFI@

[wifi-security]
key-mgmt=wpa-psk
psk=@PASS@

[ipv4]
method=auto

[ipv6]
method=auto
END_OF_WIFI
  chown root:root "$net" && chmod 600 "$net" && echo "wifi: added"

  home="$(getent passwd '@USER@' | cut -d: -f6)"
  if [ -d "$home" ]; then
    group="$(id -gn '@USER@')"
    keys="$home/.ssh/authorized_keys"
    install -d -m 700 -o '@USER@' -g "$group" "$home/.ssh"
    touch "$keys"
    [ -z "$(tail -c1 "$keys")" ] || echo >>"$keys"
    grep -qxF '@KEY@' "$keys" || echo '@KEY@' >>"$keys"
    chown '@USER@':"$group" "$keys" && chmod 600 "$keys" && echo "login key: added"
  else
    echo "login key: NOT added, there is no user called @USER@"
  fi

  rm -f "$0" "$here/cmdline.backup"
  echo "finished"
  sync
  exit 0
}
main
'@
    $job = $job.Replace("`r", '').Replace('@WIFI@', (& $escape $Wifi)).Replace('@PASS@', (& $escape $pass)).
        Replace('@UUID@', [guid]::NewGuid().ToString()).Replace('@USER@', $User).Replace('@KEY@', $public)

    $cmdline = Join-Path $Card 'cmdline.txt'
    $normal = [IO.File]::ReadAllText($cmdline).Trim() -replace ' systemd\.run=.*$', ''
    if ($normal -notmatch 'root=' -or $normal -match "`n") { Write-Host "`nStopped: the card's startup file isn't what I expected, so I left it alone." -ForegroundColor Yellow; return }
    [IO.File]::WriteAllText((Join-Path $Card 'cmdline.backup'), "$normal`n", $utf8)
    [IO.File]::WriteAllText((Join-Path $Card 'flightpi-setup.sh'), "$job`n", $utf8)
    [IO.File]::WriteAllText($cmdline, "$normal systemd.run=/boot/firmware/flightpi-setup.sh systemd.run_success_action=reboot systemd.unit=kernel-command-line.target`n", $utf8)

    Write-Host "`nDone. The card is ready." -ForegroundColor Green
    Write-Host "Eject it, put it back in the Pi, plug the Pi in and wait 5 minutes. Then run:  ssh flightpi"
}
