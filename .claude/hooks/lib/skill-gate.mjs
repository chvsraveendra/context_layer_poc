// Shared by skill-gate-record.mjs (PreToolUse: Skill) and databricks-skill-gate.mjs
// (PreToolUse: Bash). Records which skills a session has invoked, and decides which
// Databricks skills a Bash command needs first.
import { appendFileSync, mkdirSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const MARKER_DIR = join(tmpdir(), 'claude-skill-gate');

// Skill names arrive as "databricks:databricks-core" or "databricks-core".
export function normalizeSkill(name) {
  return String(name).split(':').pop().trim();
}

function markerPath(sessionId) {
  return join(MARKER_DIR, `${String(sessionId).replace(/[^\w-]/g, '_')}.txt`);
}

export function recordSkill(sessionId, skill) {
  mkdirSync(MARKER_DIR, { recursive: true });
  appendFileSync(markerPath(sessionId), `${normalizeSkill(skill)}\n`, 'utf8');
}

export function loadedSkills(sessionId) {
  try {
    return new Set(readFileSync(markerPath(sessionId), 'utf8').split('\n').filter(Boolean));
  } catch {
    return new Set();
  }
}

// True when the command invokes the Databricks CLI or imports the Databricks SDK.
// `git ...` is skipped so commit messages that mention Databricks are not blocked.
export function isDatabricksCommand(command) {
  if (/^\s*git\s/.test(command)) return false;
  return /(^|[\s;&|(`'"])databricks(\s|$)/.test(command) || /\b(from|import)\s+databricks\b/.test(command);
}

// Keyword -> product skill. A Databricks command that matches a keyword must load that
// skill first. Keywords are matched against the whole command string.
const PRODUCT_SKILLS = [
  [/tag-policies|\bdomains?\b|\bgrants?\b|\bcatalogs?\b|\bschemas?\b|\btables?\b|unity/, 'databricks-unity-catalog'],
  [/\bbundles?\b|\bdabs?\b|databricks\.yml/, 'databricks-dabs'],
  [/\bjobs?\b|\bruns?\b/, 'databricks-jobs'],
  [/\bpipelines?\b/, 'databricks-pipelines'],
  [/serving-endpoints|model-serving/, 'databricks-model-serving'],
  [/\bapps?\b/, 'databricks-apps'],
  [/\bwarehouses?\b|statement-execution|\bdbsql\b/, 'databricks-dbsql'],
  [/\bclusters?\b|command-execution/, 'databricks-execution-compute'],
  [/\bgenie\b/, 'databricks-genie-agents'],
  [/vector-search/, 'databricks-vector-search'],
  [/lakebase|\bpostgres\b/, 'databricks-lakebase'],
  [/from databricks|import databricks/, 'databricks-python-sdk'],
];

// Skills a Databricks command needs before it may run.
export function requiredSkills(command) {
  if (!isDatabricksCommand(command)) return [];
  const needed = ['databricks-core'];
  for (const [pattern, skill] of PRODUCT_SKILLS) {
    if (pattern.test(command) && !needed.includes(skill)) needed.push(skill);
  }
  return needed;
}
