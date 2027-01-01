# Wan2.2 speech-to-video on a single AWS GPU

A throwaway setup for making long speech-to-video clips (reference image + audio
in, talking video out) with **Wan2.2-S2V-14B** on one `g6e` instance (NVIDIA L40S,
48 GB). It has a small web page with an image upload, an audio upload, a progress
bar and checkpointing, plus ComfyUI on the same machine.

Everything is reached over **Tailscale**. The security group has no inbound rules.

## Layout

| Path | What it is |
|---|---|
| `aws/stack.yml` | CloudFormation: VPC, one public subnet, no-inbound security group, a 300 GB encrypted gp3 volume for models |
| `aws/userdata.sh` | First-boot script for the cheap setup instance: Tailscale, mounts the volume, installs ComfyUI, downloads the Wan2.2 S2V files for ComfyUI |
| `aws/launch.sh` | Launches the setup instance and attaches the volume (fill in the variables) |
| `aws/switch-type.sh` | Changes the instance type in place (stop, modify, start, retries on no capacity) |
| `instance/setup-wan.sh` | Installs the official Wan2.2 repo, its Python environment, the full S2V weights and the `wan-ui` service |
| `instance/patch_attention.py` | Lets the S2V code run without flash-attn |
| `instance/patch_checkpointing.py` | Saves and resumes each finished 5-second clip |
| `instance/harden.sh` | 32 GB swap, `earlyoom`, a persistent journal and a 10 s RAM/GPU sampler |
| `instance/ckpt-test.sh` | Kill-and-resume test for the checkpoint patch |
| `app/app.py` | The Gradio page that drives `generate.py` |

## Flow

1. Deploy `aws/stack.yml`. It creates the network and the model volume in **one AZ**.
   Pick an AZ that offers the GPU type, for example with
   `aws ec2 describe-instance-type-offerings --location-type availability-zone --filters Name=instance-type,Values=g6e.2xlarge`.
   Also check your "Running On-Demand G and VT instances" vCPU quota.
2. Run `aws/launch.sh`. It starts a `t3a.large` from a Deep Learning Base GPU AMI
   (Ubuntu 22.04) and attaches the volume. The boot script prints a Tailscale login
   URL to the EC2 console log. Open it to add the machine to your tailnet:
   `aws ec2 get-console-output --instance-id <id> --latest --output text | grep login.tailscale.com`
3. Download and install on the cheap instance: copy `instance/*` and `app/app.py` to `/data`, then run
   `sudo bash /data/setup-wan.sh` and `sudo bash /data/harden.sh`.
4. Switch to the GPU: `aws/switch-type.sh <instance-id> g6e.4xlarge`.
   Use a size with plenty of RAM (see below).
5. Open `http://<tailnet-name>:7860` for the page and `:8188` for ComfyUI.
6. Stop the instance when you are done. Volumes cost about $32/month.

To tear everything down, terminate the instance and delete the stack.

## The web page

- Upload an image and audio, set size, seed and sampling steps, and press Generate.
- **Preview** generates only the first N clips (1 clip is 5 seconds).
- Without preview the video is as long as the audio.
- Every finished clip is saved to `/data/checkpoints/<job>`. The job is a hash of the
  image, audio, prompt, size, seed and steps. If a run dies, submit the same inputs
  and it resumes. Clips are kept for the last 5 jobs, up to 7 days, so a preview and a
  longer run on the same inputs share their clips.
- Logs: `/data/logs/ui.log` (page) and `/data/logs/run-<time>.log` (raw generator output).

## Things that went wrong, and what fixed them

- **IAM role creation was denied** by an account permissions boundary. Reaching the
  instance with Tailscale SSH avoids needing a role or an open port.
- **`g6e` capacity:** starting a stopped instance can fail with
  `InsufficientInstanceCapacity`. Retrying worked.
- **Gradio refused to show the result** because the output folder was not an allowed
  path: `launch(allowed_paths=[...])`.
- **Browser tab open across a deploy** sends the old number of inputs and fails with
  "didn't receive enough input values". Hard-reload the page.
- **FlashAttention:** `model_s2v.py` calls `flash_attention()` directly, so without
  the package it asserts. `patch_attention.py` falls back to PyTorch attention.
  Missing packages `einops` and `peft` must be installed too.
- **CUDA out of memory at sampling step 0** (832x480, 44 GB card): 3.7 GB was reserved
  but unusable because of fragmentation. Setting
  `PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True` fixed it.
- **The whole machine froze** (SSM, Tailscale and SSH all dead, EC2 status checks still
  green) at the end of sampling, twice. Cause: with `--offload_model True` the code moves
  the 33 GB model from GPU to host RAM at every clip boundary. On a 64 GB machine that
  pushed RAM to 61 of 63 GB, and with no swap the system thrashed. The fix is layered:
  swap, `earlyoom`, and a machine with 128 GB of RAM (`g6e.4xlarge`).
- **Speed:** about 22-27 s per sampling step on the L40S without flash-attn, so about
  10 minutes per 5-second clip at 20 steps and 832x480. A 1.5-minute video is about
  3 hours.

## Rough costs (us-east-2, on demand)

| Instance | $/hour |
|---|---|
| `t3a.large` (setup) | about 0.075 |
| `g6e.2xlarge` (8 vCPU, 64 GB RAM) | about 2.2 |
| `g6e.4xlarge` (16 vCPU, 128 GB RAM) | about 3.0 |

Spot prices for `g6e.xlarge` ranged from about 0.7 to 1.8 per hour depending on region,
but spot cannot be resized in place, so this setup uses on-demand.

## Use responsibly

Only use images and audio you have the rights to. Do not make realistic videos of real
people saying things they did not say, and label synthetic media clearly.
