#!/usr/bin/env node
// PreToolUse hook (Bash) — block a Databricks command until its skills are loaded.
// Exit 2 blocks the tool call and returns the message to Claude. On an internal
// error it exits 0, so a hook fault cannot wedge every Bash call.
import { readFileSync } from 'node:fs';

import { loadedSkills, requiredSkills } from './lib/skill-gate.mjs';

try {
  const input = JSON.parse(readFileSync(0, 'utf8'));
  const command = input?.tool_input?.command ?? '';
  const required = requiredSkills(command);
  if (required.length > 0) {
    const loaded = loadedSkills(input.session_id);
    const missing = required.filter((skill) => !loaded.has(skill));
    if (missing.length > 0) {
      const names = missing.map((skill) => `databricks:${skill}`).join(', ');
      process.stderr.write(
        `Blocked: Databricks operation without its skills loaded. ` +
          `Load with the Skill tool first: ${names}. Then retry this command.\n`,
      );
      process.exit(2);
    }
  }
} catch {
  // Fail open on hook faults; see header.
}
process.exit(0);
