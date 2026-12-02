# 一次性自测：把历史真失败的命令写法喂给 preflight.check()，验证前置命中
# 只读，不执行任何被测命令；跑完可删。
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from preflight import check

CASES = [
    ("Read 前置缺失", 'cat /tmp/rc_labcycle.txt'),
    ("ls 多路径探测", 'ls AGENTS.md CLAUDE.md 2>&1'),
    ("heredoc 造文件", "cat > out.md <<'EOF'\nhello\nEOF"),
    ("内联跨行 python", 'python -c "\nimport os\nprint(1)\n"'),
    ("多行 shell 循环", 'for f in a b; do\n  echo $f\ndone'),
    ("grep -c 假失败", 'grep -c "FAIL" build.log'),
    ("grep -n 裸过滤", 'cd evolution && grep -n "ts" evolve_kb.py evolve_lessons.py'),
    ("tail 缺日志", 'tail -n 6 /tmp/sop_targeted.log'),
    ("exit127 工具缺失", 'file icon.png'),
    ("路径混用", 'cd "/c/Users/x/WorkBuddy\\AI很诚实" && pwd'),
    ("网络共享盘", r'ls "//10.12.4.253/lab_Cycle"'),
    ("printf 中文格式串", r"printf '\n- 中文内容\n' >> memory.md"),
    # 对照组：本应干净的写法
    ("[对照] 正常命令", 'cd "<SKILL_DIR>" && ls -la evolution'),
]

print(f"{'用例':<18} {'命中':<6} 命中护栏")
print("-" * 78)
hit = 0
for name, cmd in CASES:
    hits = check(cmd)  # list[(title, action)]
    got = len(hits) > 0
    label = " | ".join(t for t, _ in hits) if hits else "(无)"
    if got:
        hit += 1
    print(f"{name:<18} {'YES' if got else 'no':<6} {label[:52]}")
print("-" * 78)
print(f"命中 {hit}/{len(CASES)}")
