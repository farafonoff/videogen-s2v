cd /data/Wan2.2
rm -rf /data/checkpoints/test /data/outputs/ckpt-test.mp4
export WAN_CKPT_DIR=/data/checkpoints/test
G="/data/wan-venv/bin/python generate.py --task s2v-14B --size 832*480 --ckpt_dir /data/Wan2.2-S2V-14B --offload_model True --convert_model_dtype --image examples/i2v_input.JPG --audio examples/talk.wav --prompt test --num_clip 3 --sample_steps 4 --base_seed 7 --save_file /data/outputs/ckpt-test.mp4"
sudo -u ubuntu -E bash -c "$G > /data/test-a.log 2>&1" &
for i in $(seq 1 120); do [ -f /data/checkpoints/test/state_0000.pt ] && break; sleep 5; done
sleep 3; pkill -f generate.py; sleep 5
echo "--- after kill:"; ls /data/checkpoints/test
sudo -u ubuntu -E bash -c "$G > /data/test-b.log 2>&1"; echo "resume exit=$?"
grep -a WAN_CKPT /data/test-a.log /data/test-b.log
ffprobe -v error -show_entries format=duration -of csv=p=0 /data/outputs/ckpt-test.mp4
ls /data/checkpoints/test
