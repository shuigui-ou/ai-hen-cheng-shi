# 验证 preflight --path 对历史真失败的判别力（只读，不写任何其他项目）
import json, subprocess, os, sys

PY = r"~/.workbuddy/binaries/python/versions/3.13.12/python3"
PF = r"<SKILL_DIR>/evolution/preflight.py"
HERE = r"<SKILL_DIR>"

rows = [json.loads(l) for l in open(os.path.join(HERE, "evolution/collected_errors.jsonl"), encoding="utf-8")]
reads = [r for r in rows if r.get("tool") == "Read" and r.get("path") and r.get("counted")]
print(f"历史真失败中的 Read 记录: {len(reads)} 条")
miss = 0
for r in reads:
    p = r["path"]
    out = subprocess.run([PY, PF, "--path", p], capture_output=True, text=True, encoding="utf-8", errors="replace")
    line = (out.stdout or "").strip().splitlines()
    tag = line[0] if line else "(空)"
    hit = tag.startswith("❌") or tag.startswith("⚠️")
    miss += 0 if hit else 1
    print(f"  [{'拦截' if hit else '漏过'}] {p[:95]} -> {tag[:60]}")

# 正例对照：本文件必然存在，应判 OK
out = subprocess.run([PY, PF, "--path", os.path.abspath(__file__), HERE], capture_output=True, text=True, encoding="utf-8", errors="replace")
print("\n正例/反例对照（文件应 OK、目录应 IS_DIR）:")
print(out.stdout.strip())
print(f"\nRead 类历史失败被 --path 提前拦截: {len(reads)-miss}/{len(reads)}")
