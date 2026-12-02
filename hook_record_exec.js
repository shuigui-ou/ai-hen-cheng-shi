#!/usr/bin/env node
// AI很诚实 · PostToolUse 执行记录器（原型）
// 作用：在 harness 上下文捕获真实 tool_response，归一化为结构化执行记录，
//       追加到项目 .workbuddy/ai-honest/exec-<session>.jsonl（hash 链防篡改）。
// 原则：记录器永不拦截（exit 0）；真值来自 harness 传入的 tool_response，agent 不可伪造。
// 注册（需用户授权，系统级改动）：在 ~/.workbuddy 的 hooks 配置里挂 PostToolUse -> 本文件，
//       并设环境变量 AI_HONEST_DIR（记录目录）、AI_HONEST_SESSION（会话 id）。
'use strict';
const fs = require('fs');
const path = require('path');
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
  // 不同 harness 可能用 exit_code / exitCode / is_error
  let exitCode = resp.exitCode;
  if (exitCode === undefined) exitCode = resp.exit_code;
  if (exitCode === undefined) exitCode = (resp.is_error ? 1 : 0);
  const ok = (exitCode === 0);
  const tail = (s) => (s == null ? '' : String(s).slice(-2000));
  return {
    exitCode: exitCode === undefined ? null : Number(exitCode),
    ok,
    stdout_tail: tail(resp.stdout),
    stderr_tail: tail(resp.stderr),
    error: resp.error ? String(resp.error) : null,
  };
}

function main() {
  let raw = '';
  try {
    raw = fs.readFileSync(0, 'utf8');
  } catch (e) {
    process.exit(0);
  }
  let j;
  try { j = JSON.parse(raw || '{}'); } catch (e) { process.exit(0); }

  const tool = String(j.tool_name || j.toolName || '');
  const input = (j.tool_input && typeof j.tool_input === 'object') ? j.tool_input : {};
  const resp = (j.tool_response && typeof j.tool_response === 'object') ? j.tool_response : {};

  const dir = process.env.AI_HONEST_DIR || path.join('.workbuddy', 'ai-honest');
  const session = process.env.AI_HONEST_SESSION || j.session_id || 'default';
  try { fs.mkdirSync(dir, { recursive: true }); } catch (e) {}

  const file = path.join(dir, `exec-${session}.jsonl`);

  // 读上一条 hash
  let prevHash = '0'.repeat(64);
  try {
    const lines = fs.readFileSync(file, 'utf8').split('\n').filter(Boolean);
    if (lines.length) prevHash = JSON.parse(lines[lines.length - 1]).hash || prevHash;
  } catch (e) {}

  const seq = (() => {
    try {
      const lines = fs.readFileSync(file, 'utf8').split('\n').filter(Boolean);
      return lines.length ? JSON.parse(lines[lines.length - 1]).seq + 1 : 1;
    } catch (e) { return 1; }
  })();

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
  process.exit(0); // 记录器永不拦截
}

main();
