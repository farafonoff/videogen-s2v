#!/bin/bash
exec > >(tee -a /var/log/videogen-setup.log) 2>&1
set -x
# 1. Tailscale first: the auth URL goes to the EC2 console log so no inbound port or key is needed.
curl -fsSL https://tailscale.com/install.sh | sh
(tailscale up --ssh --hostname=videogen 2>&1 | tee -a /dev/console /var/log/tsup.log) &

# 2. Model volume: wait for the attach, format only if blank.
for i in $(seq 1 120); do
  DEV=$(lsblk -dpno NAME,SIZE | awk '$2=="300G"{print $1}' | head -1); [ -n "$DEV" ] && break; sleep 5
done
blkid "$DEV" || mkfs.ext4 -L videogen "$DEV"
mkdir -p /data && mount "$DEV" /data
echo "LABEL=videogen /data ext4 defaults,nofail 0 2" >> /etc/fstab
chown ubuntu:ubuntu /data

# 3. ComfyUI + torch in a venv on the volume (survives the switch to the GPU instance).
sudo -u ubuntu bash -ex <<'INNER'
cd /data
[ -d ComfyUI ] || git clone https://github.com/comfyanonymous/ComfyUI.git
[ -d venv ] || python3 -m venv venv
. venv/bin/activate
pip install -q --upgrade pip
pip install -q torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu128
pip install -q -r ComfyUI/requirements.txt
M=/data/ComfyUI/models
mkdir -p $M/diffusion_models $M/text_encoders $M/vae $M/audio_encoders
B=https://huggingface.co/Comfy-Org/Wan_2.2_ComfyUI_Repackaged/resolve/main/split_files
get() { curl -fL -C - --retry 5 -o "$M/$1/$2" "$B/$1/$2"; }
get diffusion_models wan2.2_s2v_14B_fp8_scaled.safetensors
get text_encoders umt5_xxl_fp8_e4m3fn_scaled.safetensors
get vae wan_2.1_vae.safetensors
get audio_encoders wav2vec2_large_english_fp16.safetensors
INNER

# 4. ComfyUI service: GPU if a driver answers, CPU otherwise. Reachable only over the tailnet (no inbound SG rule).
cat > /usr/local/bin/start-comfy.sh <<'S'
#!/bin/bash
cd /data/ComfyUI
nvidia-smi >/dev/null 2>&1 && F="" || F="--cpu"
exec /data/venv/bin/python main.py --listen 0.0.0.0 --port 8188 $F
S
chmod +x /usr/local/bin/start-comfy.sh
cat > /etc/systemd/system/comfyui.service <<'S'
[Unit]
After=network-online.target local-fs.target
RequiresMountsFor=/data
[Service]
User=ubuntu
ExecStart=/usr/local/bin/start-comfy.sh
Restart=on-failure
[Install]
WantedBy=multi-user.target
S
systemctl daemon-reload && systemctl enable --now comfyui
echo "VIDEOGEN SETUP DONE" | tee /dev/console
