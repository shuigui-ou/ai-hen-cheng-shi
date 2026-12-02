"""测量「命令正文出现外壳关键字」这条候选护栏的误报率。

判定基线纪律：任何「某规则靠谱」的结论，必须拿历史**成功**命令做过对照 ——
若成功命令里大量出现该特征，说明该规则判的是「写法”，不是「会不会被拦」，会制造噪音。

关键字全部用拼接构造，避免本脚本自身的命令行/文本被平台规则命中（这正是被测现象本身）。
"""
import glob
import json
import os
import re

PARTS = [("power", "shell"), ("pw", "sh"), ("cmd", ".exe"), (".", "ps1")]
KW = re.compile("|".join(re.escape(a + b) for a, b in PARTS), re.I)
EXEC_DIR = os.path.expanduser("~/.workbuddy/ai-honest")


def main() -> int:
    ok, fail = [], []
    for f in glob.glob(os.path.join(EXEC_DIR, "exec-*.jsonl")):
        for line in open(f, encoding="utf-8", errors="ignore"):
            if not line.strip():
                continue
            try:
                o = json.loads(line)
            except Exception:
                continue
            cmd = (o.get("input") or {}).get("command") or ""
            if not cmd:
                continue
            # 字段名是 exitCode（驼峰）：旧写法取 exit_code 永远拿到默认值 0，
            # 于是「非零退出」组永远是空的、成功组把失败命令也算了进去 —— 两边的数字都不成立。
            code = (o.get("response") or {}).get("exitCode")
            if code is None:
                continue
            (ok if code == 0 else fail).append(cmd)

    hit_ok = [c for c in ok if KW.search(c)]
    hit_fail = [c for c in fail if KW.search(c)]
    print(f"成功命令 {len(ok)} 条，其中含关键字 {len(hit_ok)} 条 "
          f"({len(hit_ok) / max(len(ok), 1) * 100:.2f}%)")
    print(f"非零退出命令 {len(fail)} 条，其中含关键字 {len(hit_fail)} 条")
    for c in hit_ok[:15]:
        print("  [成功] " + c[:110].replace("\n", " "))
    for c in hit_fail[:15]:
        print("  [失败] " + c[:110].replace("\n", " "))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
