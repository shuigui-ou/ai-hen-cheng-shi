# 误报回归：这些是「正常写法」，护栏不应命中；命中即噪音，会让人不再信任护栏
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from preflight import check

CLEAN = [
    ('单目录列表', 'ls -la evolution'),
    ('带容错的多路径探测', 'ls -d /a /b /c 2>/dev/null || true'),
    ('普通 python 脚本', 'cd "C:/x" && python evolution/evolve_kb.py'),
    ('单行内联', 'python -c "print(1)"'),
    ('正常 URL', 'gh api https://github.com/foo/bar'),
    ('单文件 cat 已确认', 'test -f a.log && tail -3 a.log'),
    ('正常管道', 'grep -c "x" a.txt || true'),
    ('grep 接管道看结果', 'grep -n "x" a.py | head -5'),
    ('grep -q 显式判断', 'grep -q "x" a.py'),
    ('grep 带模式串转义', 'grep -n "\\.get(\'ts\'" a.py | head'),
    ('py_compile 预检', 'python -m py_compile a.py'),
    # printf 的安全写法：格式串纯 ASCII，中文只在参数位 —— 不该被 printf 护栏拦
    ('printf 中文放参数位', r"""printf '%s\n' "中文内容" >> a.md"""),
    # 重定向目标由 shell 自己打开，不是递给原生程序的路径 —— 不该被 POSIX 路径护栏拦
    ('安静模式跑脚本 >/dev/null', 'cd "C:/x" && "$PY" y.py >/dev/null 2>&1'),
    ('只有 2>&1 重定向', 'python y.py 2>&1 | tail -3'),
]

bad = 0
for name, cmd in CLEAN:
    hits = check(cmd)
    if hits:
        bad += 1
        print(f"❌ 误报 {name}: {[t for t, _ in hits]}")
        print(f"   命令: {cmd}")
    else:
        print(f"✅ 干净 {name}")
print("-" * 60)
print(f"误报 {bad}/{len(CLEAN)}")
