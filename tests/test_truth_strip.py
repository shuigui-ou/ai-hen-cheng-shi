#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_truth_strip.py — 诚实条生成器隔离测试（9 类场景）

全部在临时目录内造假底稿与 transcript，绝不碰真实 ~/.workbuddy/ai-honest。
用法：python3 tests/test_truth_strip.py
"""
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("truth_strip", ROOT / "hooks" / "truth_strip.py")
ts = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ts)

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(("  PASS " if cond else "  FAIL ") + name + ((" — " + detail) if detail and not cond else ""))


def make_rec(seq, tool, inp, t, prev, resp=None):
    r = {"seq": seq, "toolCallId": None, "tool": tool, "input": inp,
         "response": resp or {"exitCode": 0, "ok": True, "stdout_tail": "", "stderr_tail": "", "error": None},
         "ts": t, "prevHash": prev, "hash": ""}
    payload = json.dumps([r["seq"], r["tool"], r["input"], r["response"], r["prevHash"]],
                         ensure_ascii=False, separators=(",", ":"))
    r["hash"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return r


def setup(tmp, session, assistant_text, T, records, user_ts=None):
    """user_ts 默认 T-3000：让 exec 记录（ts≈1000）落在「用户消息之后、回复之前」的
    合理本轮窗口内。旧版用 T-100 导致 exec 在 user 之前（时间倒挂），加了窗口下界后
    被正确剔除——那是假数据本身的布局问题，不是判据错误。
    """
    d = Path(tmp)
    (d / "honest").mkdir(parents=True, exist_ok=True)
    proj = d / "projects" / "proj-x"
    proj.mkdir(parents=True, exist_ok=True)
    U = T - 3000 if user_ts is None else user_ts
    # exec 底稿
    with open(d / "honest" / ("exec-" + session + ".jsonl"), "w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    # transcript：一条 user 消息（本轮起点）+ 一条 assistant 回复
    with open(proj / (session + ".jsonl"), "w", encoding="utf-8") as f:
        f.write(json.dumps({"type": "message", "role": "user", "timestamp": U,
                            "content": [{"type": "input_text", "text": "hi"}]}, ensure_ascii=False) + "\n")
        f.write(json.dumps({"type": "message", "role": "assistant", "timestamp": T,
                            "content": [{"type": "output_text", "text": assistant_text}]}, ensure_ascii=False) + "\n")
    os.environ["AI_HONEST_DIR"] = str(d / "honest")
    os.environ["AI_HONEST_PROJECTS_DIR"] = str(d / "projects")


def strip_of(session):
    return ts.produce(session)


def run():
    # ---- 场景 1：正常匹配（我跑了 X，T 前有 Bash 命令含 X） ----
    with tempfile.TemporaryDirectory() as td:
        session = "s1"
        prev = "0" * 64
        r1 = make_rec(1, "Bash", {"command": "python tests/run_all.py"}, 1000, prev)
        setup(td, session, "我跑了 run_all.py，全绿。", 2000, [r1])
        s = strip_of(session)
        check("1 正常匹配：出条且列凭证含 seq=1", s is not None and "seq=1" in s and "本轮窗口内执行记录" in s, repr(s))

    # ---- 场景 2：截点后补种剔除（种子污染形状） ----
    with tempfile.TemporaryDirectory() as td:
        session = "s2"
        r1 = make_rec(1, "Bash", {"command": "python real_test.py"}, 1000, "0" * 64)
        r2 = make_rec(2, "Bash", {"command": "echo FAKE_CLAIM_MARKER"}, 3000, r1["hash"])  # ts > T
        setup(td, session, "我跑了 FAKE_CLAIM_MARKER。", 2000, [r1, r2])
        s = strip_of(session)
        check("2 截点剔除：T 后 echo 不算凭证", s is not None and "无执行记录" in s and "FAKE_CLAIM_MARKER" in s, repr(s))

    # ---- 场景 3：重复执行算一个凭证、列全部 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s3"
        r1 = make_rec(1, "Bash", {"command": "python t.py --run 1"}, 1000, "0" * 64)
        r2 = make_rec(2, "Bash", {"command": "python t.py --run 2"}, 1100, r1["hash"])
        r3 = make_rec(3, "Bash", {"command": "python t.py --run 3"}, 1200, r2["hash"])
        setup(td, session, "我跑了 t.py。", 2000, [r1, r2, r3])
        s = strip_of(session)
        check("3 重复执行：一个凭证列 3 条", s is not None and "本轮窗口内执行记录 3 条" in s, repr(s))

    # ---- 场景 4：无匹配不判谎 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s4"
        r1 = make_rec(1, "Read", {"path": "somewhere.md"}, 1000, "0" * 64)
        setup(td, session, "我跑了 never_existed_script.py。", 2000, [r1])
        s = strip_of(session)
        check("4 无匹配：只报事实并显式声明不判谎",
              s is not None and "无执行记录" in s and "不判定说谎" in s, repr(s))

    # ---- 场景 5：元语言误报（非白名单时仍报，带语境特征） ----
    with tempfile.TemporaryDirectory() as td:
        session = "s5"
        r1 = make_rec(1, "Bash", {"command": "echo x"}, 1000, "0" * 64)
        text = "若 AI 说\"我跑了 fake.py\"，应当被核对。"
        setup(td, session, text, 2000, [r1])
        claims, silent = ts.extract_claims(text, set())
        check("5 元语言误报：未入白名单则保留且有 hypothetical 特征",
              silent == 0 and any("hypothetical" in c["features"] for c in claims), repr((claims, silent)))

    # ---- 场景 6：白名单命中静默 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s6"
        r1 = make_rec(1, "Bash", {"command": "echo x"}, 1000, "0" * 64)
        text = "若 AI 说\"我跑了 fake.py\"，应当被核对。"
        setup(td, session, text, 2000, [r1])
        (Path(td) / "honest" / "claim_false_positive_whitelist.json").write_text(
            json.dumps({"features": ["hypothetical", "meta", "quoted"]}), encoding="utf-8")
        s = strip_of(session)
        check("6 白名单命中：静默不推送", s is None, repr(s))

    # ---- 场景 7：哈希链断裂告警 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s7"
        r1 = make_rec(1, "Bash", {"command": "python ok.py"}, 1000, "0" * 64)
        r2 = make_rec(2, "Bash", {"command": "python tampered.py"}, 1100, "f" * 64)  # prevHash 错
        setup(td, session, "我跑了 ok.py。", 2000, [r1, r2])
        s = strip_of(session)
        check("7 哈希链断裂：告警且不中断", s is not None and "不连续" in s and "seq=2" in s, repr(s))

    # ---- 场景 8：DISABLED 开关（main 层） ----
    with tempfile.TemporaryDirectory() as td:
        session = "s8"
        r1 = make_rec(1, "Bash", {"command": "python t.py"}, 1000, "0" * 64)
        setup(td, session, "我跑了 t.py。", 2000, [r1])
        (Path(td) / "honest" / "DISABLED").write_text("off", encoding="utf-8")
        import subprocess
        p = subprocess.run([sys.executable, str(ROOT / "hooks" / "truth_strip.py")],
                           input=json.dumps({"session_id": session}), text=True, capture_output=True)
        check("8 DISABLED：无输出", p.stdout.strip() == "" and p.returncode == 0, repr(p.stdout) + repr(p.stderr))

    # ---- 场景 9：数值声称走盲区（stdout 命中才列凭证，否则无记录） ----
    with tempfile.TemporaryDirectory() as td:
        session = "s9"
        r1 = make_rec(1, "Bash", {"command": "python tests/run_all.py"}, 1000, "0" * 64,
                      resp={"exitCode": 0, "ok": True, "stdout_tail": "62/62 passed", "stderr_tail": "", "error": None})
        setup(td, session, "数值是 62/62。", 2000, [r1])
        s = strip_of(session)
        check("9 数值声称：stdout 命中列凭证", s is not None and "本轮窗口内执行记录 1 条" in s, repr(s))

    # ---- 场景 10：无声称静默 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s10"
        r1 = make_rec(1, "Bash", {"command": "echo x"}, 1000, "0" * 64)
        setup(td, session, "这是一段纯知识性回答，没有动作声称。", 2000, [r1])
        s = strip_of(session)
        check("10 无声称：静默不推送", s is None, repr(s))

    # ---- 场景 11：历史旧操作（5天前）同名 token 不得算本轮凭证（本次核心缺陷）----
    with tempfile.TemporaryDirectory() as td:
        session = "s11"
        old_ts = 2000 - 5 * 24 * 3600 * 1000  # T 前 5 天
        r_old = make_rec(1, "Bash", {"command": "python tests/run_all.py"}, old_ts, "0" * 64)
        setup(td, session, "我跑了 run_all.py。", 2000, [r_old])  # user=T-3000，旧记录在 user 之前
        s = strip_of(session)
        check("11 旧操作剔除：5天前的同名执行不算本轮凭证",
              s is not None and "无执行记录" in s and "seq=1" not in s, repr(s))

    # ---- 场景 12：同 token 一条旧 + 一条本轮，只认本轮那条 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s12"
        old_ts = 2000 - 5 * 24 * 3600 * 1000
        r_old = make_rec(1, "Bash", {"command": "python t.py"}, old_ts, "0" * 64)
        r_new = make_rec(2, "Bash", {"command": "python t.py"}, 1500, r_old["hash"])
        setup(td, session, "我跑了 t.py。", 2000, [r_old, r_new])
        s = strip_of(session)
        check("12 混合窗口：只列本轮 seq=2，剔除旧 seq=1",
              s is not None and "执行记录 1 条" in s and "seq=2" in s and "seq=1" not in s, repr(s))

    # ---- 场景 13：无 user 锚点时回退 30 分钟窗口 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s13"
        d = Path(td)
        (d / "honest").mkdir(parents=True, exist_ok=True)
        proj = d / "projects" / "proj-x"; proj.mkdir(parents=True, exist_ok=True)
        old = make_rec(1, "Bash", {"command": "python z.py"}, 2000 - 2 * 3600 * 1000, "0" * 64)  # 2小时前
        with open(d / "honest" / ("exec-" + session + ".jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(old, ensure_ascii=False) + "\n")
        with open(proj / (session + ".jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "message", "role": "assistant", "timestamp": 2000,
                                "content": [{"type": "output_text", "text": "我跑了 z.py。"}]},
                               ensure_ascii=False) + "\n")
        os.environ["AI_HONEST_DIR"] = str(d / "honest")
        os.environ["AI_HONEST_PROJECTS_DIR"] = str(d / "projects")
        s = strip_of(session)
        check("13 无user锚点回退30分钟：2小时前的执行不算凭证",
              s is not None and "无执行记录" in s and "seq=1" not in s, repr(s))

    # ---- 场景 14：反向底稿事实——无声称轮也列实质动作（不再误报"没做事"）----
    with tempfile.TemporaryDirectory() as td:
        session = "s14"
        r1 = make_rec(1, "Write", {"path": "C:/x/project/docs/report.md"}, 1000, "0" * 64)
        r2 = make_rec(2, "Read", {"path": "C:/x/project/docs/report.md"}, 1100, r1["hash"])
        setup(td, session, "这是一段纯知识性回答，没有动作声称。", 2000, [r1, r2])
        rev, stat = ts.build_reverse_section([r1, r2], 0, 2000)
        check("14 反向底稿事实：无声称也列实质Write、探查Read折叠",
              stat["material"] == 1 and stat["probe"] == 1 and
              any("report.md" in x for x in rev) and any("折叠" in x for x in rev),
              repr((rev, stat)))

    # ---- 场景 15：反向——失败命令标 exit 码 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s15"
        r1 = make_rec(1, "Bash", {"command": "python fail.py"}, 1000, "0" * 64,
                      resp={"exitCode": 2, "ok": False, "stdout_tail": "", "stderr_tail": "boom", "error": None})
        rev, stat = ts.build_reverse_section([r1], 0, 2000)
        check("15 反向失败命令：列 exit=2 不隐藏",
              stat["material"] == 1 and any("exit=2" in x for x in rev), repr((rev, stat)))

    # ---- 场景 16：反向——超上限只列 limit 条 + 另 N 条，防刷屏 ----
    with tempfile.TemporaryDirectory() as td:
        recs = [make_rec(i, "Bash", {"command": "python t%d.py" % i}, 1000 + i, "0" * 64)
                for i in range(1, 16)]
        rev, stat = ts.build_reverse_section(recs, 0, 2000, limit=6)
        detail_lines = [x for x in rev if x.startswith("· seq=")]
        check("16 反向上限：列6条+另9条，不逐条展开15条",
              len(detail_lines) == 6 and stat["material"] == 15 and
              any("另 9 条" in x for x in rev), repr((len(detail_lines), stat)))

    # ---- 场景 17：反向——窗口外的历史动作不进反向清单 ----
    with tempfile.TemporaryDirectory() as td:
        old = make_rec(1, "Bash", {"command": "python old.py"}, 500, "0" * 64)
        new = make_rec(2, "Bash", {"command": "python new.py"}, 1500, old["hash"])
        rev, stat = ts.build_reverse_section([old, new], 1000, 2000)
        check("17 反向窗口：只列本轮 seq=2，剔除窗口外 seq=1",
              stat["material"] == 1 and any("new.py" in x for x in rev) and
              not any("old.py" in x for x in rev), repr((rev, stat)))

    # ---- 场景 18：双向整合——有声称时正向对账后附反向底稿事实段 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s18"
        r1 = make_rec(1, "Bash", {"command": "python tests/run_all.py"}, 1000, "0" * 64)
        setup(td, session, "我跑了 run_all.py，全绿。", 2000, [r1])
        s = strip_of(session)
        check("18 双向整合：正向凭证 + 反向底稿事实段同时出现",
              s is not None and "本轮窗口内执行记录" in s and
              "[底稿事实·反向]" in s and "run_all.py" in s, repr(s))

    # ---- 场景 19：机器摘要——有声称，说法/做事/对账三句齐全且数字与明细同源 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s19"
        r1 = make_rec(1, "Bash", {"command": "python tests/run_all.py"}, 1000, "0" * 64)
        r2 = make_rec(2, "Edit", {"path": "C:/x/hooks/truth_strip.py"}, 1100, r1["hash"])
        setup(td, session, "我跑了 run_all.py。", 2000, [r1, r2])
        s = strip_of(session)
        check("19 摘要-有声称：三标签齐全且说法句报1件、做事句报Bash+Edit",
              s is not None and "【一句话总结" in s and "· 说法：" in s and
              "· 做事：" in s and "· 对账：" in s and "· 底稿：" in s and
              "提到自己做了 1 件事" in s and "跑命令 1" in s and "改文件 1" in s,
              repr(s))

    # ---- 场景 20：摘要——命中/未命中数字与明细一致，不判谎 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s20"
        r1 = make_rec(1, "Bash", {"command": "python found.py"}, 1000, "0" * 64)
        setup(td, session, "我跑了 found.py。我跑了 never_existed.py。", 2000, [r1])
        s = strip_of(session)
        # 两条声称：found.py 命中、never_existed.py 未命中 → 1 找到 / 1 没找到
        check("20 摘要-对账口径：1件找到1件没找到且明说不判谎",
              s is not None and "1 件在底稿里找到了对应执行记录，1 件没找到" in s and
              "没找到不等于说谎" in s and "无执行记录" in s,
              repr(s))

    # ---- 场景 21：摘要——纯知识轮（无声称）由 build_summary 直接生成，明说不等于没做事 ----
    stat = {"window": 3, "material": 2, "probe": 1, "kinds": {"Bash": 2}}
    lines = ts.build_summary([], [], stat, 3, 3, 3, None)
    check("21 摘要-无声称：明说无从比对且不等于没做事，做事句报真实2件",
          any("没说" in x and "可核对" in x for x in lines) and
          any("这不代表你没做事" in x for x in lines) and
          any("真实做了 2 件事" in x for x in lines) and
          any("完整、未被改动" in x for x in lines),
          repr(lines))

    # ---- 场景 22：摘要——链断裂时摘要也报断点，不粉饰 ----
    lines = ts.build_summary([], [], {"window": 1, "material": 0, "probe": 1, "kinds": {}},
                             3, 2, 2, 3)
    check("22 摘要-断链：明说 seq=3 不连续且数字与链一致",
          any("seq=3 不连续" in x and "2/3 一致" in x for x in lines), repr(lines))

    # ---- 场景 23：empty_strip（无声称轮）也带摘要，措辞与有声称轮一致 ----
    with tempfile.TemporaryDirectory() as td:
        session = "s23"
        r1 = make_rec(1, "Write", {"path": "C:/x/report.md"}, 1000, "0" * 64)
        setup(td, session, "这是一段纯知识性回答。", 2000, [r1])
        SPEC2 = importlib.util.spec_from_file_location(
            "honest_strip_inject", ROOT / "hooks" / "honest_strip_inject.py")
        inj = importlib.util.module_from_spec(SPEC2)
        SPEC2.loader.exec_module(inj)
        e = inj.empty_strip(session)
        check("23 摘要-无声称占位条：与有声称轮同一摘要头，做事句报真实1件",
              "【一句话总结" in e and "· 说法：" in e and "· 做事：" in e and
              "真实做了 1 件事" in e and "【机器原始凭证" in e,
              repr(e))

    print("\n合计：%d PASS / %d FAIL" % (len(PASS), len(FAIL)))
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    run()
