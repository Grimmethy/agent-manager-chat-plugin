// Hand-back controls in ChatPane (static/chat.js). Source-text checks, as there is no DOM in node:
// the markup, the click branch, the failure path and the chat-switch reset are all read from the browser file.
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

const chatJs = readFileSync(fileURLToPath(new URL('../static/chat.js', import.meta.url)), 'utf8');
const region = (start, end) => {
  const a = chatJs.indexOf(start);
  const b = chatJs.indexOf(end, a + start.length);
  assert.ok(a >= 0 && b > a, `region ${start} .. ${end} not found`);
  return chatJs.slice(a, b);
};
const handbackMethods = region('  // Hand-back: validate, then POST', '  setSession(session) {');

test('chat.js imports the hand-back helpers from ./handback.js', () => {
  assert.match(chatJs, /import \{ validateReason, buildHandback, summarizeHandbacks, HANDBACK_NOT_SAVED_MS \} from "\.\/handback\.js";/);
});

test('build() puts a .handback block with the reason input, the button, the status, count and list inside .chat-body', () => {
  const body = region('<div class="chat-body">', '`;\n    const q = ');
  assert.match(body, /<div class="handback">/);
  assert.match(body, /<input class="handback-reason"/);
  assert.match(body, /<button type="button" class="secondary" data-action="handback">/);
  assert.match(body, /<div class="handback-status" role="status"><\/div>/);
  assert.match(body, /<div class="handback-count"><\/div>/);
  assert.match(body, /<ul class="handback-reasons"><\/ul>/);
});

test('the click branch calls submitHandback for data-action="handback" and keeps the other branches', () => {
  assert.match(chatJs, /e\.target\.closest\('\[data-action="handback"\]'\)/);
  assert.match(chatJs, /this\.submitHandback\(\); return;/);
  assert.match(chatJs, /const swapEl = e\.target\.closest/);
});

test('submitHandback POSTs buildHandback output as JSON to the route and renders the response with textContent', () => {
  assert.match(handbackMethods, /validateReason\(text\)/);
  assert.match(handbackMethods, /buildHandback\(text, new Date\(\)\)/);
  assert.match(handbackMethods, /fetch\(`api\/chat\/\$\{encodeURIComponent\(id\)\}\/handback`/);
  assert.match(handbackMethods, /body: JSON\.stringify\(record\)/);
  assert.match(handbackMethods, /this\.renderHandbacks\(body\.handbacks\)/);
  assert.match(handbackMethods, /summarizeHandbacks\(records \|\| \[\]\)/);
  assert.match(handbackMethods, /textContent = r;/);
  assert.doesNotMatch(handbackMethods, /innerHTML/);
});

test('failure path shows "Not saved", keeps the input text and uses one setTimeout with HANDBACK_NOT_SAVED_MS', () => {
  assert.match(handbackMethods, /showHandbackNotSaved\(\) \{\n    this\.setHandbackStatus\('Not saved'\);/);
  assert.match(handbackMethods, /this\.handbackTimer = setTimeout\(\(\) => this\.setHandbackStatus\(''\), HANDBACK_NOT_SAVED_MS\);/);
  assert.equal((handbackMethods.match(/setTimeout\(/g) || []).length, 1);
  assert.doesNotMatch(handbackMethods, /setInterval/);
  // the catch path does not clear the input
  const catchPart = handbackMethods.slice(handbackMethods.indexOf('} catch (e) {'));
  assert.doesNotMatch(catchPart, /handbackInput\.value = ''/);
});

test('setSession on a different chat clears the hand-back status and re-renders from session.handbacks', () => {
  const sw = region('if (prevId !== this.sessionId) {', 'this.questions = [];');
  assert.match(sw, /clearTimeout\(this\.handbackTimer\);/);
  assert.match(sw, /this\.setHandbackStatus\(''\);/);
  assert.match(sw, /this\.renderHandbacks\(session \? session\.handbacks : \[\]\);/);
});

test('both hand-back guards drop a stale reply with id !== this.sessionId (success and failure paths)', () => {
  assert.equal((handbackMethods.match(/if \(id !== this\.sessionId\) return;/g) || []).length, 2);
});

test('renderHandbacks pluralises with the exact check s.count === 1', () => {
  assert.match(handbackMethods, /s\.count === 1 \? '' : 's'/);
});

test('the root click handback check uses e.target.closest && with the handback selector', () => {
  assert.match(chatJs, /const handbackBtn = e\.target\.closest && e\.target\.closest\('\[data-action="handback"\]'\);/);
});
