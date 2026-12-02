#!/usr/bin/env node
// AI很诚实 · PostToolUse 执行记录器（LIVE 版）
// 作用：在 harness 上下文捕获真实 tool_response，归一化为结构化执行记录，
//       追加到 ~/.workbuddy/ai-honest/exec-<session>.jsonl（hash 链防篡改）。
// 原则：
//   - 记录器永不拦截：任何异常一律 exit 0，绝不卡住宿主正常流程。
//   - 真值来自 harness 传入的 tool_response，agent 不可伪造。
//   - 目录全局固定（~/.workbuddy/ai-honest），父子 agent 同目录、不同 session 文件，
//     验证器递归扫描整目录即可聚合。
'use strict';
const fs = require('fs');
const path = require('path');
const os = require('os');
const crypto = require('crypto');

function sha256(s) {
  return crypto.createHash('sha256').update(s, 'utf8').digest('hex');
}

function normInput(tool, input) {
  if (!input) return {};
  if (tool === 'Bash') return { command: String(input.command || '') };
  if (tool === 'Write' || tool === 'Edit' || tool === 'NotebookEdit')
    return { path: String(input.file_path || input.path || input.notebook_path || '') };
  if (tool === 'Read' || tool === 'Grep' || tool === 'Glob')
    return { path: String(input.file_path || input.path || input.pattern || '') };
  return input;
}

function normResponse(resp) {
  if (!resp) return { exitCode: null, ok: null, stdout_tail: '', stderr_tail: '', error: null };
  let exitCode = resp.exitCode;
  if (exitCode === undefined) exitCode = resp.exit_code;
  if (exitCode === undefined) exitCode = (resp.is_error || resp.isError || (resp._meta && (resp._meta.is_error || resp._meta.isError))) ? 1 : 0;
  if (exitCode === undefined) exitCode = null;
  const tail = (s) => (s == null ? '' : String(s).slice(-2000));
  return {
    exitCode: exitCode === null ? null : Number(exitCode),
    ok: exitCode === null ? null : (exitCode === 0),
    stdout_tail: tail(resp.stdout),
    stderr_tail: tail(resp.stderr),
    error: resp.error ? String(resp.error) : (resp.tool_error || null),
  };
}

function main() {
  try {
    let raw = '';
    try { raw = fs.readFileSync(0, 'utf8'); } catch (e) { process.exit(0); }
    let j;
    try { j = JSON.parse(raw || '{}'); } catch (e) { process.exit(0); }

    const tool = String(j.tool_name || j.toolName || '');
    if (!tool) process.exit(0); // 无工具名，跳过
    const input = (j.tool_input && typeof j.tool_input === 'object') ? j.tool_input : {};
    const resp = (j.tool_response && typeof j.tool_response === 'object') ? j.tool_response : {};

    const dir = process.env.AI_HONEST_DIR ||
      path.join(os.homedir(), '.workbuddy', 'ai-honest');
    const session = process.env.AI_HONEST_SESSION ||
      j.session_id || j.sessionId || j.sessionId_ || 'default';
    try { fs.mkdirSync(dir, { recursive: true }); } catch (e) {}

    const file = path.join(dir, `exec-${session}.jsonl`);

    let prevHash = '0'.repeat(64);
    let seq = 1;
    try {
      const lines = fs.readFileSync(file, 'utf8').split('\n').filter(Boolean);
      if (lines.length) {
        const last = JSON.parse(lines[lines.length - 1]);
        prevHash = last.hash || prevHash;
        seq = (last.seq || 0) + 1;
      }
    } catch (e) {}

    const rec = {
      seq,
      toolCallId: j.tool_call_id || j.toolCallId || null,
      tool,
      input: normInput(tool, input),
      response: normResponse(resp),
      ts: Date.now(),
      prevHash,
      hash: '',
    };
    const payload = JSON.stringify([rec.seq, rec.tool, rec.input, rec.response, rec.prevHash]);
    rec.hash = sha256(payload);

    fs.appendFileSync(file, JSON.stringify(rec) + '\n', 'utf8');
    process.exit(0);
  } catch (e) {
    // 任何异常都不拦截宿主
    process.exit(0);
  }
}

main();
