import hashlib, logging, math, os, re, shutil, subprocess, sys, time, traceback
import gradio as gr
import requests

REPO, CKPT, OUT = "/data/Wan2.2", "/data/Wan2.2-S2V-14B", "/data/outputs"
CKPT_ROOT, LOGS = "/data/checkpoints", "/data/logs"
PY = "/data/wan-venv/bin/python"
CLIP_SECONDS = 5.0  # 80 frames at 16 fps per clip
SIZES = ["832*480", "480*832", "1024*704", "704*1024", "1280*720"]
for d in (OUT, CKPT_ROOT, LOGS):
    os.makedirs(d, exist_ok=True)
logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
    handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(f"{LOGS}/ui.log")])
log = logging.getLogger("wan-ui")


def audio_seconds(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(r.stdout.strip())


def free_comfy_vram():
    try:
        requests.post("http://127.0.0.1:8188/free",
                      json={"unload_models": True, "free_memory": True}, timeout=5)
    except Exception:
        pass


def job_key(image, audio, prompt, size, seed, steps):
    h = hashlib.sha1()
    for p in (image, audio):
        with open(p, "rb") as f:
            h.update(hashlib.sha1(f.read()).digest())
    h.update(repr((prompt, size, int(seed), int(steps))).encode())
    return h.hexdigest()[:16]


def prune_checkpoints(current, keep=5, max_age_days=7):
    jobs = [d for d in os.scandir(CKPT_ROOT)
            if d.is_dir() and re.fullmatch(r"[0-9a-f]{16}", d.name) and d.name != current]
    jobs.sort(key=lambda d: d.stat().st_mtime, reverse=True)
    for i, d in enumerate(jobs):
        if i >= keep - 1 or time.time() - d.stat().st_mtime > max_age_days * 86400:
            log.info("pruning old checkpoint %s", d.name)
            shutil.rmtree(d.path, ignore_errors=True)


def list_outputs():
    files = sorted((f for f in os.listdir(OUT) if f.endswith(".mp4")), reverse=True)
    return files


def load_output(name):
    return os.path.join(OUT, name) if name else None


def refresh_outputs():
    return gr.update(choices=list_outputs())


def generate(image, audio, prompt, size, seed, steps, preview, preview_clips,
             progress=gr.Progress()):
    run_id = time.strftime("%Y%m%d-%H%M%S")
    try:
        return _generate(run_id, image, audio, prompt, size, seed, steps, preview,
                         preview_clips, progress)
    except gr.Error:
        raise
    except Exception as exc:
        log.error("run %s crashed:\n%s", run_id, traceback.format_exc())
        raise gr.Error(f"{type(exc).__name__}: {exc} (run {run_id}, see {LOGS}/ui.log)")


def _generate(run_id, image, audio, prompt, size, seed, steps, preview, preview_clips,
              progress):
    log.info("run %s start: image=%s audio=%s size=%s seed=%s steps=%s preview=%s clips=%s prompt=%r",
             run_id, image, audio, size, seed, steps, preview, preview_clips, prompt)
    if not image or not audio:
        raise gr.Error("Upload an image and an audio file first.")
    secs = audio_seconds(audio)
    total = max(1, math.ceil(secs / CLIP_SECONDS))
    limit = max(1, int(preview_clips or 1)) if preview else None
    clips = min(limit, total) if limit else total
    key = job_key(image, audio, prompt, size, seed, steps)
    ckpt_dir = os.path.join(CKPT_ROOT, key)
    prune_checkpoints(key)
    log.info("run %s audio %.1fs -> %d clip(s), job %s", run_id, secs, clips, key)
    out = os.path.join(OUT, f"s2v_{run_id}.mp4")
    cmd = [PY, "generate.py", "--task", "s2v-14B", "--size", size, "--ckpt_dir", CKPT,
           "--offload_model", "True", "--convert_model_dtype", "--image", image,
           "--audio", audio, "--prompt", prompt or "A person is speaking.",
           "--base_seed", str(int(seed)), "--sample_steps", str(int(steps)),
           "--save_file", out]
    if limit:
        cmd += ["--num_clip", str(limit)]
    log.info("run %s cmd: %s", run_id, " ".join(cmd))

    free_comfy_vram()
    progress(0, desc="Loading models")
    t0 = time.time()
    raw = open(f"{LOGS}/run-{run_id}.log", "wb")
    env = dict(os.environ, WAN_CKPT_DIR=ckpt_dir,
               PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True")
    proc = subprocess.Popen(cmd, cwd=REPO, env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT)
    clip, last_pct, tail, buf = 0, 0, [], b""
    while True:
        chunk = proc.stdout.read1(4096)
        if not chunk:
            break
        raw.write(chunk)
        raw.flush()
        buf += chunk
        parts = re.split(rb"[\r\n]", buf)
        buf = parts.pop()
        for line in parts:
            text = line.decode(errors="replace")
            m = re.search(r"WAN_CKPT resume (\d+)", text)
            if m:
                clip = int(m.group(1))
                log.info("run %s resumed from clip %d (checkpoint %s)", run_id, clip, key)
                progress(min(clip / clips, 0.99), desc=f"Resumed at clip {clip + 1} of {clips}")
                continue
            m = re.search(r"WAN_CKPT saved (\d+)", text)
            if m:
                log.info("run %s clip %s saved at %.0fs", run_id, m.group(1), time.time() - t0)
                continue
            m = re.search(r"(\d+)%\|", text)
            if m:
                pct = int(m.group(1))
                if pct < last_pct - 30:
                    clip += 1
                last_pct = pct
                frac = min((clip + pct / 100) / clips, 0.99)
                progress(frac, desc=f"Clip {min(clip + 1, clips)} of {clips}")
            elif text.strip():
                tail.append(text)
                tail = tail[-15:]
    code = proc.wait()
    raw.close()
    log.info("run %s generator exit=%s after %.0fs, output exists=%s",
             run_id, code, time.time() - t0, os.path.exists(out))
    if code != 0 or not os.path.exists(out):
        log.error("run %s failed, last lines:\n%s", run_id, "\n".join(tail))
        raise gr.Error(
            f"Generation failed (run {run_id}, log {LOGS}/run-{run_id}.log). "
            f"Finished clips are kept: submit the same inputs again to resume.\n"
            + "\n".join(tail))
    progress(1, desc="Done")
    return out


with gr.Blocks(title="Wan2.2 S2V") as demo:
    gr.Markdown("# Image + speech to video (Wan2.2 S2V 14B)\n"
                "Every finished 5-second clip is kept (the last 5 jobs, up to 7 days). If a run dies, submit the "
                "**same image, audio, prompt, size, seed and steps** again and it resumes.")
    with gr.Row():
        with gr.Column():
            image = gr.Image(type="filepath", label="Reference image")
            audio = gr.Audio(type="filepath", label="Speech / audio")
            prompt = gr.Textbox(label="Prompt (optional)", placeholder="A person is speaking.")
            size = gr.Dropdown(SIZES, value="832*480", label="Size (832*480 is the fastest)")
            seed = gr.Number(value=42, precision=0, label="Seed (keep it to resume a run)")
            steps = gr.Slider(4, 40, value=20, step=1, label="Sampling steps (40 = full quality, fewer = faster)")
            preview = gr.Checkbox(label="Preview: only generate the first clips", value=True)
            preview_clips = gr.Number(value=1, precision=0, minimum=1, label="Preview length in clips (1 clip = 5 seconds)")
            go = gr.Button("Generate", variant="primary")
        with gr.Column():
            video = gr.Video(label="Result")
            past = gr.Dropdown(list_outputs(), label="Previous results", interactive=True)
            refresh = gr.Button("Refresh list")
    go.click(generate, [image, audio, prompt, size, seed, steps, preview, preview_clips], video)
    past.change(load_output, past, video)
    refresh.click(refresh_outputs, None, past)

demo.queue(max_size=2, default_concurrency_limit=1)
demo.launch(server_name="0.0.0.0", server_port=7860, allowed_paths=[OUT])
