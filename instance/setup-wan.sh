#!/bin/bash
# Run as root on the instance after copying instance/*.py and app/app.py to /data.
set -ex
apt-get update -qq && apt-get install -y -qq ffmpeg git
sudo -u ubuntu bash -ex <<'INNER'
cd /data
[ -d Wan2.2 ] || git clone https://github.com/Wan-Video/Wan2.2.git
[ -d wan-venv ] || python3 -m venv wan-venv
. wan-venv/bin/activate
pip install -q -U pip
pip install -q torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128
grep -v flash_attn Wan2.2/requirements.txt > /tmp/req.txt
pip install -q -r /tmp/req.txt gradio requests hf_transfer huggingface_hub librosa soundfile decord einops peft
HF_HUB_ENABLE_HF_TRANSFER=1 python -c "from huggingface_hub import snapshot_download as s; s('Wan-AI/Wan2.2-S2V-14B', local_dir='/data/Wan2.2-S2V-14B')"
INNER
# Patches live next to this script (copy the instance/ folder to /data first).
python3 /data/patch_attention.py
python3 /data/patch_checkpointing.py
cat > /etc/systemd/system/wan-ui.service <<'S'
[Unit]
After=network-online.target local-fs.target
RequiresMountsFor=/data
[Service]
User=ubuntu
WorkingDirectory=/data/Wan2.2
ExecStart=/data/wan-venv/bin/python /data/app.py
Restart=on-failure
[Install]
WantedBy=multi-user.target
S
systemctl daemon-reload && systemctl enable --now wan-ui
echo WAN SETUP DONE
