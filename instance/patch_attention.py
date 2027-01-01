"""Let the Wan2.2 S2V code run without flash-attn.

model_s2v.py calls flash_attention() directly, which asserts flash-attn is
installed. Compiling it is slow, so fall back to PyTorch's built-in attention.
"""
p = "/data/Wan2.2/wan/modules/attention.py"
s = open(p).read()
marker = "    half_dtypes = (torch.float16, torch.bfloat16)\n    assert dtype in half_dtypes\n    assert q.device.type == 'cuda'"
guard = ("    if not (FLASH_ATTN_2_AVAILABLE or FLASH_ATTN_3_AVAILABLE):\n"
         "        return attention(q, k, v, q_lens=q_lens, k_lens=k_lens, dropout_p=dropout_p,\n"
         "                         softmax_scale=softmax_scale, q_scale=q_scale, causal=causal,\n"
         "                         window_size=window_size, deterministic=deterministic, dtype=dtype)\n")
if "return attention(q, k, v, q_lens" not in s:
    assert s.count(marker) == 1
    open(p, "w").write(s.replace(marker, guard + marker))
print("patched")
