# 本轮结论汇总（只读统计，供自动化报告引用）
import json, os, collections

HERE = r"<SKILL_DIR>"
LOG = r"~/.workbuddy/ai-honest"
rows = [json.loads(l) for l in open(os.path.join(HERE, "evolution/collected_errors.jsonl"), encoding="utf-8")]
fail = [r for r in rows if r.get("counted")]
print(f"非零退出 {len(rows)} | 真失败 {len(fail)} | 会话 {len({r['session'] for r in fail})}")
c = collections.Counter(r["session"][:8] for r in fail)
print("会话分布:", dict(c.most_common()))

# 各会话是否读过 LESSONS.md / 调用过 preflight
files = [f for f in os.listdir(LOG) if f.startswith("exec-") and f.endswith(".jsonl")]
print(f"\n扫描会话文件 {len(files)} 个")
read_lessons, used_preflight = set(), set()
for f in files:
    sid = f[5:13]
    txt = open(os.path.join(LOG, f), encoding="utf-8", errors="replace").read()
    if "LESSONS.md" in txt:
        read_lessons.add(sid)
    if "preflight.py" in txt:
        used_preflight.add(sid)
print(f"读过 LESSONS.md 的会话: {len(read_lessons)} -> {sorted(read_lessons)}")
print(f"调用过 preflight.py 的会话: {len(used_preflight)} -> {sorted(used_preflight)}")

bad = [s for s in c if s not in read_lessons]
print(f"\n带错误但从未读 LESSONS 的会话: {len(bad)} 个, 覆盖 {sum(c[s] for s in bad)}/{len(fail)} 条 = {sum(c[s] for s in bad)/len(fail)*100:.1f}%")
print("  清单:", ", ".join(f"{s}({c[s]})" for s in bad))
# 近 3 小时内有活动的会话（按日志文件 mtime 现算）
# 原先是写死「相对上次 15:51 基线: 1cd4d4ed +2, 6d3edf45 +1」——基线一过期就成了假结论，
# 实际那两条属于更早一轮的增量。写死的时间点必然过期，故改为按文件时间现算。
import time
now = time.time()
recent = []
for f in files:
    p = os.path.join(LOG, f)
    age = now - os.path.getmtime(p)
    if age <= 3 * 3600:
        sid = f[5:13]
        recent.append((sid, int(age // 60), c.get(sid, 0)))
recent.sort(key=lambda x: x[1])
print("\n近 3 小时有活动的会话（会话, 距上次写入分钟, 其中真失败条数）:")
for sid, mins, n in recent:
    print(f"  {sid}  {mins} 分钟前  {n} 条")
if not recent:
    print("  无")

# 近 3 小时窗口内的真失败（按记录自带 ts 精确判定，不再靠日志 mtime 近似）
# 历史口径问题：collected_errors.jsonl 早前没有 ts 字段，各轮只能拿文件 mtime 当代理，
# 「本轮新增」实际是「近 N 小时有写入的会话」，会把上一轮的增量重复算进来。
# 注意措辞：这是**窗口内**条数，不是「本轮新增」——若上一轮在 3 小时内跑过，
# 这里的条目会包含上一轮的增量（曾据此误报过「+2、+1」）。判本轮新增要看窗口里
# 有没有 ts 晚于上一轮执行时间的记录，别直接拿这个数当 delta。
now_ms = now * 1000
recent_fail = [r for r in fail if isinstance(r.get("ts"), (int, float)) and now_ms - r["ts"] <= 3 * 3600 * 1000]
print(f"\n近 3 小时窗口内真失败（按 ts，非本轮新增）: {len(recent_fail)} 条")
for r in sorted(recent_fail, key=lambda x: x["ts"]):
    cmd = (r.get("command") or r.get("path") or "").replace("\n", " | ")
    print(f"  {r.get('ts_iso','?')}  {r['session'][:8]}  [{r.get('tool')}]  {cmd[:150]}")

