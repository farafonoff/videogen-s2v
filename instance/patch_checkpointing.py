p = "/data/Wan2.2/wan/speech2video.py"
s = open(p).read()
if "WAN_CKPT" in s:
    print("already patched"); raise SystemExit

helper = '''def _ckpt_save(obj, path):
    tmp = path + ".tmp"
    torch.save(obj, tmp)
    os.replace(tmp, path)


def load_safetensors(path):'''
assert s.count("def load_safetensors(path):") == 1
s = s.replace("def load_safetensors(path):", helper, 1)

resume = '''        out = []
        noise = latents = sample_scheduler = None
        start_r = 0
        ckpt_dir = os.environ.get("WAN_CKPT_DIR")
        if ckpt_dir:
            os.makedirs(ckpt_dir, exist_ok=True)
            states = sorted(f for f in os.listdir(ckpt_dir)
                            if f.startswith("state_") and f.endswith(".pt"))
            if states:
                st = torch.load(os.path.join(ckpt_dir, states[-1]),
                                map_location=self.device)
                start_r = st["r"] + 1
                motion_latents = st["motion_latents"]
                videos_last_frames = st["videos_last_frames"]
                out = [
                    torch.load(os.path.join(ckpt_dir, f"clip_{k:04d}.pt"),
                               map_location="cpu") for k in range(start_r)
                ]
                logging.info(f"WAN_CKPT resume {start_r}")
'''
assert s.count("        out = []\n") == 1
s = s.replace("        out = []\n", resume, 1)

assert s.count("            for r in range(num_repeat):") == 1
s = s.replace("            for r in range(num_repeat):", "            for r in range(start_r, num_repeat):", 1)

save = '''                out.append(image.cpu())
                if ckpt_dir:
                    _ckpt_save(image.cpu(), os.path.join(ckpt_dir, f"clip_{r:04d}.pt"))
                    _ckpt_save({
                        "r": r,
                        "motion_latents": motion_latents,
                        "videos_last_frames": videos_last_frames,
                    }, os.path.join(ckpt_dir, f"state_{r:04d}.pt"))
                    prev = os.path.join(ckpt_dir, f"state_{r - 1:04d}.pt")
                    if os.path.exists(prev):
                        os.remove(prev)
                    logging.info(f"WAN_CKPT saved {r + 1}")
'''
assert s.count("                out.append(image.cpu())\n") == 1
s = s.replace("                out.append(image.cpu())\n", save, 1)
open(p, "w").write(s)
print("patched")
