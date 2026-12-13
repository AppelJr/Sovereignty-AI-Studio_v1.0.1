# Meta Fortress v5 — preserved implementation draft

**Status: UNVERIFIED HISTORICAL DRAFT — not an executable production service.**

The following content was previously stored under a `.sh` path but is Markdown containing shell examples. The rollback text was edited during remediation, but this file was never a runnable shell script. It is preserved verbatim as retrieved from the remediation branch for audit; it must not be executed.

Do not infer that Keycloak authorization, TLS service behavior, firewall policy, or rollback has been validated by this artifact.

---

METALLAMA: FORTRESS V5 — AUTO-ROTATING TLS, ALERT LOGS, AND SMART FIREWALL
==========================================================================

This release adds:
	1.	Automatic self-signed TLS certificate rotation through systemd timer or cron.
	2.	Detailed Keycloak validation and handshake failure logs for auditing.
	3.	Smart firewall to temporarily block offending IPs (excluding admin IPs) and auto-release after a cooldown.

---

INSTALLER: meta-fortress.sh
---------------------------

#!/bin/bash
# meta-fortress.sh — Auto-rotating TLS + alert logs + smart firewall

LOGDIR=~/meta-logs
LOGFILE=$LOGDIR/meta-ops.log
ALERT_LOG=$LOGDIR/meta-alerts.log
WATCHER_PID_FILE=~/meta-watcher.pid
CERTDIR=~/meta-certs
HOSTS=/etc/hosts
SCRIPT_PATH=$(realpath $0)
CHECKSUM_FILE=~/meta-fortress.sha256
KEYCLOAK_VALIDATOR_URL="https://keycloak.local/validate"  # adjust for your Keycloak
ADMIN_IP=$(curl -s ifconfig.me)  # Do not block yourself
BLACKHOLES=(
  Graph.facebook.com
  fbsbx.com
  api.instagram.com
  edge-mqtt.facebook.com
  static.xx.fbcdn.net
  llama.meta.ai
  threads.net
  occluder.facebook.com
  staticnn.instagram.com
  edge-chat.instagram.com
)
COMMON_PORTS=(80 443 5000 3000 8000 8080 8443)
EMAIL_ALERT="you@example.com"
FIREWALL_ALERT=true
BLOCK_DURATION=300  # seconds

mkdir -p $LOGDIR $CERTDIR

function rotate_logs {
    find $LOGDIR -type f -name '*.log*' -mtime +7 -exec gzip {} \;
}

function generate_cert {
    local cert_date=$(date +%Y%m%d%H%M%S)
    local key_file="$CERTDIR/server-$cert_date.key"
    local cert_file="$CERTDIR/server-$cert_date.crt"

    openssl req -x509 -nodes -newkey rsa:2048 \
        -keyout "$key_file" \
        -out "$cert_file" \
        -days 30 -subj "/CN=localhost" 2>>$LOGFILE

    echo "$key_file $cert_file"
}

function notify_alert {
    local msg="$1"
    echo "$(date) ALERT: $msg" | tee -a $LOGFILE >> $ALERT_LOG
    echo "$msg" | mail -s "[META-FORTRESS ALERT]" $EMAIL_ALERT
    if command -v notify-send; then
        notify-send "Meta Fortress" "$msg"
    elif command -v osascript; then
        osascript -e "display notification \"$msg\" with title \"Meta Fortress\""
    fi
}

function block_ip_temporarily {
    local ip="$1"
    [ "$ip" = "$ADMIN_IP" ] && return  # never block admin
    if [ "$FIREWALL_ALERT" = true ] && command -v ufw; then
        sudo ufw deny from $ip to any port 9898 comment 'Meta Fortress Temp Block'
        notify_alert "Blocked $ip for $BLOCK_DURATION seconds due to unauthorized activity"
        (sleep $BLOCK_DURATION; sudo ufw delete deny from $ip to any port 9898) &
    fi
}

function start_fortress {
    rotate_logs
    echo "[START] TLS-enabled Meta Fortress on 9898" | tee -a $LOGFILE

    # Generate initial cert
    read key_file cert_file <<< $(generate_cert)

    # TLS server with Keycloak validation and handshake logging
    cat > ~/meta-real-tls.js <<EOF
const https = require('https');
const fs = require('fs');
const { exec } = require('child_process');

function log(msg) {
  const line = `[META-TLS] ${new Date().toISOString()} ${msg}`;
  console.log(line);
}

const options = {
  key: fs.readFileSync('$key_file'),
  cert: fs.readFileSync('$cert_file')
};

https.createServer(options, (req, res) => {
  const clientIP = req.socket.remoteAddress.replace('::ffff:', '');
  log(`Handshake from ${clientIP}`);

  exec("curl -sk $KEYCLOAK_VALIDATOR_URL", (err, stdout, stderr) => {
    if (err || stderr) {
      log(`Keycloak Entry Failed: ${stderr || err}`);
    } else {
      log(`Keycloak Entry: ${stdout.trim()}`);
    }
  });

  res.writeHead(200, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify({ ok: true, timestamp: Date.now(), ip: clientIP }));

  exec("curl -sk $KEYCLOAK_VALIDATOR_URL", (err, stdout, stderr) => {
    if (err || stderr) {
      log(`Keycloak Exit Failed: ${stderr || err}`);
    } else {
      log(`Keycloak Exit: ${stdout.trim()}`);
    }
  });

}).listen(9898, () => log('Live on 9898 with TLS'));
EOF

    node ~/meta-real-tls.js >> $LOGFILE 2>&1 &
    MOCK_PID=$!
    echo "[INFO] Real TLS server started with PID $MOCK_PID" | tee -a $LOGFILE

    # Sinkhole Meta domains
    for target in "${BLACKHOLES[@]}"; do
        echo "127.0.0.1 $target" | sudo tee -a $HOSTS | tee -a $LOGFILE
    done

    start_watcher
    setup_cert_rotation
}

function start_watcher {
    echo "[WATCHER] Monitoring ports..." | tee -a $LOGFILE
    (
        while true; do
            for port in "${COMMON_PORTS[@]}"; do
                if lsof -i :"$port" -P -n; then
                    offender=$(lsof -i :$port -P -n | awk 'NR>1{print $9}' | cut -d ':' -f1 | head -1)
                    notify_alert "Port $port active by $offender!"
                    block_ip_temporarily "$offender"
                fi
            done
            sleep 5
        done
    ) &
    echo $! > $WATCHER_PID_FILE
}

function setup_cert_rotation {
    # Systemd timer sample (user-level)
    local timer_file=~/.config/systemd/user/meta-cert-rotate.timer
    local service_file=~/.config/systemd/user/meta-cert-rotate.service

    mkdir -p ~/.config/systemd/user

    cat > $service_file <<EOF
[Unit]
Description=Meta Fortress Certificate Rotation

[Service]
Type=oneshot
ExecStart=$SCRIPT_PATH start
EOF

    cat > $timer_file <<EOF
[Unit]
Description=Rotate Meta Fortress Certificates Daily

[Timer]
OnCalendar=daily
Persistent=true

[Install]
WantedBy=timers.target
EOF

    systemctl --user daemon-reload
    systemctl --user enable --now meta-cert-rotate.timer
    echo "[SYSTEMD] Auto TLS certificate rotation enabled" | tee -a $LOGFILE
}

function verify_fortress {
    echo "[VERIFY] TLS 9898 stats:" | tee -a $LOGFILE
    lsof -i :9898 | tee -a $LOGFILE
    for port in "${COMMON_PORTS[@]}"; do
        lsof -i :$port || echo "Port $port silent" | tee -a $LOGFILE
    done
}

function rollback_fortress {
    local rollback_stamp quarantine_dir status pid_list pid watcher_pid
    status=0
    rollback_stamp=$(date -u +%Y%m%dT%H%M%SZ)
    quarantine_dir="${HOME}/.cave/void/recovery/meta-fortress-${rollback_stamp}"

    if ! mkdir -p "$quarantine_dir"; then
        echo "[ROLLBACK][FAIL] Cannot create evidence-preserving recovery directory: $quarantine_dir" | tee -a "$LOGFILE"
        return 1
    fi
    echo "[ROLLBACK] Recovery directory: $quarantine_dir" | tee -a "$LOGFILE"

    if pid_list=$(lsof -t -i :9898); then
        if [ -n "$pid_list" ]; then
            while IFS= read -r pid; do
                [ -n "$pid" ] || continue
                if kill "$pid"; then
                    echo "[ROLLBACK][PASS] Stop signal sent to listener PID $pid" | tee -a "$LOGFILE"
                else
                    echo "[ROLLBACK][FAIL] Could not stop listener PID $pid; evidence retained" | tee -a "$LOGFILE"
                    status=1
                fi
            done <<< "$pid_list"
        else
            echo "[ROLLBACK][INFO] No listener reported on port 9898" | tee -a "$LOGFILE"
        fi
    else
        echo "[ROLLBACK][FAIL] Listener inspection failed; stderr was retained" | tee -a "$LOGFILE"
        status=1
    fi

    if [ -f "$WATCHER_PID_FILE" ]; then
        if IFS= read -r watcher_pid < "$WATCHER_PID_FILE"; then
            if [ -n "$watcher_pid" ] && kill "$watcher_pid"; then
                echo "[ROLLBACK][PASS] Stop signal sent to watcher PID $watcher_pid" | tee -a "$LOGFILE"
            else
                echo "[ROLLBACK][FAIL] Watcher stop failed; PID file retained at $WATCHER_PID_FILE" | tee -a "$LOGFILE"
                status=1
            fi
        else
            echo "[ROLLBACK][FAIL] Could not read watcher PID file: $WATCHER_PID_FILE" | tee -a "$LOGFILE"
            status=1
        fi
    else
        echo "[ROLLBACK][INFO] Watcher PID file not present: $WATCHER_PID_FILE" | tee -a "$LOGFILE"
    fi

    if [ -f "${HOSTS}.bak" ]; then
        if sudo cp -p "$HOSTS" "$quarantine_dir/hosts.before-rollback" && sudo cp -p "${HOSTS}.bak" "$HOSTS"; then
            echo "[ROLLBACK][PASS] Hosts file restored; original and backup retained" | tee -a "$LOGFILE"
        else
            echo "[ROLLBACK][FAIL] Hosts restoration failed; inspect $HOSTS and ${HOSTS}.bak" | tee -a "$LOGFILE"
            status=1
        fi
    else
        echo "[ROLLBACK][INFO] No hosts backup found at ${HOSTS}.bak; no hosts change attempted" | tee -a "$LOGFILE"
    fi

    if [ -d "$CERTDIR" ]; then
        if mv -- "$CERTDIR" "$quarantine_dir/certs"; then
            echo "[ROLLBACK][PASS] Certificates preserved at $quarantine_dir/certs" | tee -a "$LOGFILE"
        else
            echo "[ROLLBACK][FAIL] Certificate preservation failed; source retained at $CERTDIR" | tee -a "$LOGFILE"
            status=1
        fi
    else
        echo "[ROLLBACK][INFO] Certificate directory not present: $CERTDIR" | tee -a "$LOGFILE"
    fi

    if [ -d "${HOME}/.cave/void/meta" ]; then
        if mv -- "${HOME}/.cave/void/meta" "$quarantine_dir/meta"; then
            echo "[ROLLBACK][PASS] Meta evidence preserved at $quarantine_dir/meta" | tee -a "$LOGFILE"
        else
            echo "[ROLLBACK][FAIL] Meta evidence preservation failed; source retained" | tee -a "$LOGFILE"
            status=1
        fi
    else
        echo "[ROLLBACK][INFO] Meta directory not present; no evidence moved" | tee -a "$LOGFILE"
    fi

    if [ "$status" -eq 0 ]; then
        echo "[ROLLBACK][PASS] Rollback actions completed; logs, PID file, and backup retained" | tee -a "$LOGFILE"
    else
        echo "[ROLLBACK][FAIL_RECOVERABLE] One or more rollback actions need attention; inspect $LOGFILE and $quarantine_dir" | tee -a "$LOGFILE"
    fi
    return "$status"
}

case "$1" in
    start) start_fortress ;;
    verify) verify_fortress ;;
    rollback) rollback_fortress ;;
    *) echo "Usage: $0 {start|verify|rollback}" ;;
esac

---

KEY POINTS
	⁃	Auto TLS rotation daily with systemd timer.
	⁃	Separate alert log for Keycloak failures and handshake issues.
	⁃	Smart firewall blocks offenders for 5 minutes, never your admin IP.
	⁃	Log rotation keeps historical logs compressed.
	⁃	Keycloak entry/exit validation for each connection.

Fortress live. Meta blind. TLS 9898, self-rotating, self-defending.
