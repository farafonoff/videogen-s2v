#!/bin/bash
set -x
# Swap: room for host-RAM spikes instead of a thrash-freeze.
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 32G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
echo 'vm.swappiness=10' > /etc/sysctl.d/99-swap.conf
sysctl -w vm.swappiness=10

# Stop the generator before the box starts thrashing.
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq earlyoom
echo 'EARLYOOM_ARGS="-m 4 -s 10 -r 60 --prefer generate\.py"' > /etc/default/earlyoom
systemctl enable --now earlyoom
systemctl restart earlyoom

# Journal that survives a freeze.
mkdir -p /var/log/journal /etc/systemd/journald.conf.d
printf '[Journal]\nStorage=persistent\nSyncIntervalSec=5s\n' > /etc/systemd/journald.conf.d/persist.conf
systemctl restart systemd-journald

# 10 s sampler, flushed every loop, so the last minutes before a hang are on disk.
cat > /usr/local/bin/sysmon.sh <<'E'
#!/bin/bash
while true; do
  {
    echo "== $(date -u +%T) load=$(cut -d' ' -f1-3 /proc/loadavg) $(free -m | awk '/Mem:/{printf "ram_used=%s avail=%s",$3,$7} /Swap:/{printf " swap_used=%s",$3}')"
    nvidia-smi --query-gpu=memory.used,utilization.gpu,temperature.gpu,power.draw --format=csv,noheader 2>&1
    ps -eo pid,rss,pcpu,comm --sort=-rss | sed -n 2,4p
  } >> /data/logs/sys.log
  sync
  if [ "$(stat -c %s /data/logs/sys.log)" -gt 50000000 ]; then
    mv /data/logs/sys.log /data/logs/sys.log.1
  fi
  sleep 10
done
E
chmod +x /usr/local/bin/sysmon.sh
cat > /etc/systemd/system/sysmon.service <<'E'
[Unit]
After=local-fs.target
RequiresMountsFor=/data
[Service]
ExecStart=/usr/local/bin/sysmon.sh
Restart=always
[Install]
WantedBy=multi-user.target
E
systemctl daemon-reload
systemctl enable --now sysmon
free -m | sed -n 2,3p
systemctl is-active earlyoom sysmon
