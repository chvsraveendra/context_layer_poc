#!/usr/bin/env node
// PreToolUse hook (Skill) — record each skill invoked in this session.
// Feeds databricks-skill-gate.mjs. Never blocks: on any error it exits 0.
import { readFileSync } from 'node:fs';

import { recordSkill } from './lib/skill-gate.mjs';

try {
  const input = JSON.parse(readFileSync(0, 'utf8'));
  const skill = input?.tool_input?.skill;
  if (typeof skill === 'string' && input.session_id) {
    recordSkill(input.session_id, skill);
  }
} catch {
  // Recording is best-effort; a failure here must not block skill loading.
}
process.exit(0);
