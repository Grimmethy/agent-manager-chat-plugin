// Standalone chat.js for this repo's own chat.html, served through the host dashboard's
// generic proxy (see chat.html's own comment on why every URL here is relative, never
// absolute). Ported from agent-manager's static/js/core-ui.js chat*-prefixed functions --
// see git history there for the pre-extraction version.
//
// Deliberately independent of the host's shared grillRenderTranscript()/.grill-* CSS
// (Discuss/Grill Me panels) -- see this repo's chat.html header comment and
// /home/wok/.claude/plans/immutable-noodling-axolotl.md's "Shared frontend rendering"
// section. chatSetCollapsed()/#chat-toggle-tab are also NOT ported: this page fills its
// whole iframe document now, so show/hide is the HOST's job (toggling the iframe's own
// container), not something this page controls from inside.
//
// Simplification vs. the in-tree version: the "long words 10% brighter" prose styling
// (core-ui.js's escapeHtmlBright/markLongWords) is not ported -- purely cosmetic, and
// porting it would mean duplicating a whole marker-based escaping scheme for one visual
// flourish. Plain escapeHtml() here.
//
// Assistant markdown rendering (2026-09-22, Grimmethy: "check github for something that
// handles this issue well" re: unreadable/unformatted assistant responses): via vendored
// static/vendor/smd.js (thetarnav/streaming-markdown, MIT -- see that file's own header
// and static/vendor/README.md for why this one). Only assistant text is rendered as
// markdown; user messages stay plain-escaped text -- a user's own typed message isn't
// markdown they're asking to be formatted, and rendering it would just be a bigger HTML
// surface for no benefit.
import * as smd from "./vendor/smd.js";
import { fullTitle, orderSessions, nextSelectionAfterClose, formatRow,
  formatTerminalRow, orderTerminalSessions, applyTerminalEvent, hostsOf, filterByHost, skippedLabel, filterRows, filterChats, emptyLabel, jumpTarget, formatArchivedRow, archiveBlock, archiveOutcome, restoreOutcome, archivedHeading } from "./sessions-view.js";
// HUB0008 10/11: the model-swap UI's WHAT-to-show logic lives in swap-view.js
// (piece 9) -- this file only does the DOM + fetches, mirroring the sessions-view
// split. providerLabel drives the header label, swapOptions builds the Swap menu,
// swapBody builds each POST body, offerText renders the failed-turn one-click offer.
import { providerLabel, swapOptions, offerText, swapBody } from "./swap-view.js";
// The tools an assistant turn ran (stored by tool_log.py), shown as a collapsed list under its reply.
import { renderToolsHtml } from "./tools-view.js";
// The Edits mark and toggle in the pane's header band: what to show and say lives in edits-view.js, this file does the DOM and the fetches.
import { editsFromResponse, editsBand, editsPatchBody, editsToggleOutcome } from "./edits-view.js";
import { roundsBand, roundsRefusal, wakeBand, wakeOutcome } from "./wake-view.js";
// The profession selector in the pane's header band: what to show and say lives in profession-view.js, this file does the DOM and the fetches.
import { professionsFromResponse, professionBand, professionOutcome, roleDutyText } from "./profession-view.js";
// Stop and End for the running turn (header band and mini tile): the state and wording live in stop-view.js.
import { runStore } from "./stop-view.js";
// Caps how often the switcher hits the network (2026-11-02 request storm); see refresh-gate.js.
import { createRefreshGate } from "./refresh-gate.js";
// Proposed write commands (Confirm / Deny) and the results of the ones that ran (command_runs.py stores them on the assistant entry).
import { renderCommandsHtml } from "./commands-view.js";
// Piece 2/10: the pure "needs you" attention logic (which rows newly became waiting,
// how many are waiting) lives in attention-view.js (piece 1). This file only calls it
// and applies the result to the DOM; keep the decision logic there.
import { attentionStep, shouldChime } from "./attention-view.js";
// The pane's profession border, header band state word and state effects (chat looks FF-3): pane-state.js decides, chat-effects.js applies.
import { paneState, needKey, connectedFromStatus, statusFromError } from "./pane-state.js";
import { applyEffects, readReducedMotion, watchReducedMotion } from "./chat-effects.js";
// Questions this chat sent up the chain: what to say about each, and the stream that says when an answer arrived.
import { questionRows, answerRow, replyRole, answerWords, createQuestionWatcher, heldRowWords, refusalWords } from "./question-view.js";
import { ManagerLink } from "./manager-link.js";
// The idle bound on the reply stream: a silent connection is aborted so the send cannot hang forever.
import { createIdleGuard, STREAM_STALL_MESSAGE } from "./stream-idle.js";
import { typedText } from "./typed-text.js";
// Review history panel for the Reviewer chat (FF-3): search, scrollable list, Link Validator card.
import { ReviewHistoryPanel } from "./review-history.js";
// The handler block above the transcript; open/closed state is kept per session id.
import { drawHandlerBlock, noteHandlerToggle, resolveHandlerPage } from "./handler-page.js";
// Hand-back: the pane's one-line reason box and its saved count and reasons. Validation, the record shape and the summary live in handback.js.
import { validateReason, buildHandback, summarizeHandbacks, HANDBACK_NOT_SAVED_MS } from "./handback.js";
const handlerOpenBySession = new Map();

const questionWatcher = createQuestionWatcher(() => (typeof EventSource === 'undefined' ? null : new EventSource('api/chat/question-events')));

// The panes that follow the two events a single pane cannot see: the browser going offline or online and the reduced-motion setting
// changing. One set of listeners for the page; a pane that was on the page and is gone is dropped on the next event.
const framedPanes = new Set();
function eachFramedPane(fn) {
  for (const pane of framedPanes) {
    if (pane.root.isConnected) { pane.wasOnPage = true; fn(pane); } else if (pane.wasOnPage) framedPanes.delete(pane);
  }
}
if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('offline', () => eachFramedPane((pane) => pane.noteConnection(0)));
  window.addEventListener('online', () => eachFramedPane((pane) => { if (!pane.isSending) pane.load(); }));
  watchReducedMotion(window, () => eachFramedPane((pane) => pane.renderFrame()));
}

// HUB0010 3/10: the optional chime when another chat needs you. The decision (is any newly waiting key off screen, is the setting on) is
// attention-view.js shouldChime; this file only stores the setting, finds what is on screen and plays one short beep. Every storage access is
// guarded: the page works with storage blocked, the setting then just does not persist.
const CHIME_KEY = 'chat-chime';
const LAYOUT_KEY = 'chat-workspace-layout'; // multi-chat.js's saved layout

function readChimeSetting() {
  try { return window.localStorage.getItem(CHIME_KEY) === '1'; } catch (e) { return false; }
}

function writeChimeSetting(on) {
  try { window.localStorage.setItem(CHIME_KEY, on ? '1' : '0'); } catch (e) { /* storage unavailable: the choice lasts until reload */ }
}

let toastHideTimer = null;

// Rows for the questions this chat's Developer holds (toAnswer): each row shows the sender, text and age, a text field, the answer and pass-up buttons, and the Open link last. sessionId is the chat's session id.
function toAnswerRowsHtml(toAnswer, now, sessionId, held) {
  const { drafts = {}, busy = new Set(), refusal = {} } = held || {};
  const items = Array.isArray(toAnswer) ? toAnswer : [];
  const sid = escapeHtml(sessionId == null ? '' : String(sessionId));
  return items.filter((it) => it && typeof it === 'object').map((it) => {
    const w = heldRowWords(it, now);
    const rawQid = typeof it.questionId === 'string' ? it.questionId : (typeof it.id === 'string' ? it.id : '');
    const qid = escapeHtml(rawQid);
    const draft = typeof drafts[rawQid] === 'string' ? drafts[rawQid] : '';
    const refused = typeof refusal[rawQid] === 'string' ? refusal[rawQid] : '';
    const answerOff = busy.has(rawQid) || !draft.trim();
    return `<div class="chat-question-row chat-held-row" data-question-id="${qid}" data-session-id="${sid}"><strong>${escapeHtml(w.sender)}</strong>`
      + `<div>${escapeHtml(w.text)}</div>${w.age ? `<div class="chat-question-detail">${escapeHtml(w.age)}</div>` : ''}`
      + `<input type="text" class="chat-held-field" placeholder="${escapeHtml(w.placeholder)}" value="${escapeHtml(draft)}">`
      + `<button type="button" class="secondary chat-held-answer"${answerOff ? ' disabled' : ''}>${escapeHtml(w.answer)}</button>`
      + `<button type="button" class="secondary chat-held-pass-up"${busy.has(rawQid) ? ' disabled' : ''}>${escapeHtml(w.passUp)}</button>`
      + (refused ? `<div class="chat-question-detail chat-held-refusal">${escapeHtml(refused)}</div>` : '')
      + `<a class="chat-held-open" href="/api/questions/page" target="_top">${escapeHtml(w.open)}</a></div>`;
  });
}

function escapeHtml(s) {
  return String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}

async function fetchJson(url, { timeoutMs = 8000 } = {}) {
  const controller = new AbortController();
  const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
  let r;
  try {
    r = await fetch(url, { signal: controller.signal });
  } catch (e) {
    if (e.name === 'AbortError') throw new Error(url + ' -> timed out after ' + (timeoutMs / 1000) + 's');
    throw e;
  } finally {
    clearTimeout(timeoutId);
  }
  if (!r.ok) throw new Error(url + ' -> ' + r.status);
  return r.json();
}

function showToast(message, kind = 'error') {
  let el = document.getElementById('toast');
  if (!el) {
    el = document.createElement('div');
    el.id = 'toast';
    document.body.appendChild(el);
  }
  el.textContent = message;
  el.className = kind === 'error' ? 'toast-error' : 'toast-info';
  void el.offsetWidth; // force reflow so the fade-in replays on a reused node
  el.classList.add('show');
  clearTimeout(toastHideTimer);
  toastHideTimer = setTimeout(() => { el.classList.remove('show'); }, 3000);
}

// Renders one segment of assistant text as markdown into an HTML string, via a fresh
// smd Parser each call. Re-parsing the whole segment from scratch on every
// chatRender() (rather than keeping one Parser alive across streamed chunks, which is
// smd's more typical usage) matches how this file already rebuilds the ENTIRE
// transcript's innerHTML on every render -- see chatRender()'s own
// `transcriptEl.innerHTML = ...` -- so a persistent per-message Parser tied to DOM
// nodes that get thrown away each render would just be dead weight. Message-length
// text re-parses fast enough that this isn't a real cost.
function renderMarkdown(text) {
  const container = document.createElement('div');
  const parser = smd.parser(smd.default_renderer(container));
  smd.parser_write(parser, String(text));
  smd.parser_end(parser);
  return container.innerHTML;
}

// Pure: reduce an ISO timestamp to HH:MM:SS ('' when unusable).
function chatStampText(ts) {
  if (!ts) return '';
  const m = String(ts).match(/T(\d{2}):(\d{2}):(\d{2})/);
  return m ? `${m[1]}:${m[2]}:${m[3]}` : String(ts).slice(11, 19);
}

// Pure: split a transcript entry's text on blank lines and pair each segment with the
// time that paragraph arrived (t.paragraph_times[i]). t.timestamp is used only when
// paragraph_times is missing entirely.
function chatSegmentsWithStamps(t) {
  if (!t || typeof t.text !== 'string') return [];
  const hasTimes = Array.isArray(t.paragraph_times);
  return t.text.split(/\n{2,}/).map((text, i) => ({
    text,
    stamp: chatStampText(hasTimes ? t.paragraph_times[i] : t.timestamp),
  }));
}

// Own transcript renderer, deliberately NOT the host's shared grillRenderTranscript()
// (an iframe can't call a function in a different document anyway) -- see this file's
// own header comment.
function newClientId() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) return crypto.randomUUID();
  return 'c' + Date.now().toString(36) + Math.random().toString(36).slice(2, 10);
}

// Rows kept while a reply runs (waiting, sending, failed, cancelled): text and the reason, wrapped to the phone width.
function waitingRowsHtml(rows) {
  const labels = {
    waiting: 'waiting: will be sent when this reply ends',
    sending: 'sending now',
    failed: 'not sent: ',
    cancelled: 'cancelled by Stop',
  };
  return (rows || []).map((r) => {
    let label = labels[r.state] || '';
    if (r.state === 'failed') label += r.error || 'unknown error';
    return `<div class="chat-msg-user chat-msg-waiting" style="overflow-wrap:anywhere;max-width:100%"><div class="chat-msg-role">You</div><div class="chat-msg-text">${escapeHtml(r.text || '')}</div><div class="chat-msg-state">${escapeHtml(label)}</div></div>`;
  }).join('');
}

function chatRenderTranscript(transcript, session) {
  const assistantLabel = session && session.provider === 'claude' ? 'Claude' : 'Local';
  const rows = transcript.map((t, idx) => {
    // 2026-10-25 (walkthrough): system rows are the "Project changed to: … (chosen)"
    // notes the project selector appends to the transcript.
    const roleLabel = t.role === 'assistant' ? replyRole(t, assistantLabel) : (t.role === 'system' ? 'System' : 'You');
    const cls = (t.role === 'assistant' ? 'chat-msg-assistant' : (t.role === 'system' ? 'chat-msg-system' : 'chat-msg-user')) + (t.error ? ' chat-msg-error' : '');
    const isAssistant = t.role === 'assistant' && !t.error; // error notices stay literal text, not markdown (underscores in env var names get eaten)
    let body;
    if (t.timestamp || Array.isArray(t.paragraph_times)) {
      // A <div> wrapper per segment, not <p> -- rendered markdown can itself start
      // with a block element (<pre>, <ul>, a heading, ...), and a block element
      // inside a <p> gets silently split by the HTML parser, breaking the timestamp
      // span's placement.
      body = chatSegmentsWithStamps(t).map(({ text: seg, stamp }) =>
        `<div class="chat-msg-seg">${stamp ? `<span class="chat-seg-ts">${escapeHtml(stamp)}</span>` : ''}${isAssistant ? renderMarkdown(seg) : escapeHtml(seg)}</div>`
      ).join('');
    } else {
      body = isAssistant ? renderMarkdown(t.text) : escapeHtml(t.text);
    }
    const cards = (t.templates || []).map((tp, ti) => {
      const done = tp.status === 'saved';
      const note = tp.message ? `<div class="tpl-note tpl-${escapeHtml(tp.status)}">${escapeHtml(tp.message)}</div>` : '';
      return `<div class="tpl-card" data-entry="${idx}" data-tpl="${ti}">
        <div class="tpl-head">Template proposal &middot; ${escapeHtml(tp.kind)}</div>
        <input class="tpl-key" value="${escapeHtml(tp.key)}" ${done ? 'disabled' : ''}>
        <textarea class="tpl-text" rows="6" ${done ? 'disabled' : ''}>${escapeHtml(tp.text)}</textarea>
        <button type="button" class="tpl-save" ${done ? 'disabled' : ''}>${done ? 'Saved' : 'Save template'}</button>${note}</div>`;
    }).join('');
    const answer = answerRow(t);
    if (answer) {
      return `<div class="chat-msg-answer"><div class="chat-msg-role">${escapeHtml(answer.label)}</div>`
        + `<div class="chat-answer-question">You asked: ${escapeHtml(answer.question)}</div><div class="chat-msg-text">${escapeHtml(answer.text)}</div></div>`;
    }
    return `<div class="${cls}"><div class="chat-msg-role">${escapeHtml(roleLabel)}</div><div class="chat-msg-text">${body}</div>${renderToolsHtml(t.tools)}${renderCommandsHtml(t)}${cards}</div>`;
  }).join('');
  return `<div class="field-label">Conversation</div><div class="chat-transcript">${rows}${waitingRowsHtml(session && session.waitingMessages)}</div>`;
}


function providerButtonLabel(provider) {
  return provider === 'claude' ? 'Claude' : 'Local';
}

// Menu / offer-button text for one swap option. swap-view.js's swapOptions entries
// carry a `label`; the failed-turn offer options the route builds (HUB0008 8/11,
// routes/chat.py) only carry {provider, account?}, so fall back to the account's
// label, or 'Local model' -- the exact label swap-view.js uses for its own local entry.
function swapOptionLabel(option) {
  const o = option || {};
  if (o.label) return o.label;
  if (o.provider === 'local') return 'Local model';
  return o.account || 'Claude';
}

// One chat: owns its session, its DOM (built inside `root`), its isSending guard and its
// provider toggle. Every DOM lookup and event listener is scoped to `root` (class
// selectors, no document-wide ids), so several panes can coexist on one page later.
// `onSessionChange(session)` fires whenever the pane's session is replaced or updated, so
// the page can keep the session switcher in step.
class ChatPane {
  constructor(root, { onSessionChange, onRunChange, onEnd, initialSessionId = null } = {}) {
    this.root = root;
    this.onSessionChange = onSessionChange || (() => {});
    this.onRunChange = onRunChange || (() => {});
    this.onEnd = onEnd || null;
    this.rowBusy = false; // the chat list says a turn runs for this chat (setRowBusy)
    this.runKey = '';
    this.session = null;
    // The selected chat id, kept as page state (not a cookie). Survives a failed fetch so
    // a refresh still knows which chat is "current".
    this.sessionId = null;
    this.providerChoice = 'local';
    // Guards BOTH ways a message can be submitted (Send-button click and Enter in the
    // input) against firing a second concurrent turn while one is still streaming. The
    // button's own `disabled` state used to be the only guard, but the Enter-key handler
    // never checked it -- so pressing Enter while a reply was still in flight fired a
    // second POST /api/chat/<id>/message for the same session, racing the first one on
    // the backend's session file (no locking there: two `stream_message()` calls each
    // hold their own in-memory snapshot of the whole transcript and rewrite the whole
    // file on every chunk, so whichever finishes last silently clobbers the other's
    // entries). Root-caused live 2026-09-25 from a session where a slow reply got
    // reprompted mid-stream and its real answer ended up buried under the next turn's.
    this.isSending = false;
    this.initialSessionId = initialSessionId; // build() is its own method: it does not see the constructor's arguments
    this.build();
    this.managerLink = new ManagerLink(this.root.querySelector('.chat-manager-link-slot'));
    // Review history panel (FF-3): mounted only in the Reviewer chat.
    this.reviewHistoryPanel = null;
    this.reviewHistorySlot = null;
  }

  build() {
    this.root.innerHTML = `
  <div class="chat-header">
    <div class="chat-switcher-slot"></div>
    <span class="chat-pane-title"></span>
    <span class="chat-role-duty" hidden></span>
    <span class="chat-provider-container"></span>
    <span class="chat-provider-label" hidden></span>
    <span class="chat-swap-slot">
      <button type="button" class="secondary chat-swap-btn" hidden>Swap</button>
      <div class="chat-swap-menu" hidden></div>
    </span>
    <span class="chat-manager-link-slot"></span>
    <button type="button" class="secondary chat-reserve-btn" style="display:none" title="Hold the local model exclusively for this conversation until you turn it back off">Reserve</button>
    <button type="button" class="secondary chat-context-log-btn" title="View this session's context log -- a compacted, durable record built from CONTEXT-LOG: blocks at the end of each response, cross-referenced to any task discussed">Log</button>
  </div>
  <div class="chat-profession-row" hidden>
    <button type="button" class="secondary chat-profession-btn" aria-haspopup="listbox" aria-expanded="false"></button>
    <span class="chat-state-word" role="status" hidden></span>
    <div class="chat-profession-menu" role="listbox" aria-label="Profession of this chat" hidden></div>
    <div class="chat-profession-note" role="status" hidden></div>
    <div class="chat-frame-note" role="status" hidden></div>
  </div>
  <div class="chat-header-band" hidden></div>
  <div class="chat-context-log-panel" hidden>
    <div class="chat-context-log-header">
      <span>Context Log</span>
      <button type="button" class="secondary chat-context-log-close">Close</button>
    </div>
    <div class="chat-context-log-content"></div>
  </div>
  <div class="chat-project-row" hidden>
    <span class="chat-project-label"></span>
    <select class="chat-project-select" aria-label="Project this chat acts on"></select>
  </div>
  <div class="chat-body">
    <div class="chat-handler-host"></div>
    <div class="chat-transcript-host"></div>
    <div class="chat-review-history-slot"></div>
    <div class="chat-question-strip" role="status" hidden></div>
    <textarea class="chat-input" rows="3" placeholder="Talk to the chat... (Enter to send, Shift+Enter for a new line)"></textarea>
    <div class="chat-send-row">
      <button type="button" class="action chat-send-btn">Send</button>
      <button type="button" class="secondary chat-ask-btn" title="Send what you typed up to the manager instead of to the model">Ask my manager</button>
    </div>
    <div class="handback">
      <input class="handback-reason" type="text" maxlength="500" placeholder="Why send this back to a terminal?">
      <button type="button" class="secondary" data-action="handback">Hand back</button>
      <div class="handback-status" role="status"></div>
      <div class="handback-count"></div>
      <ul class="handback-reasons"></ul>
    </div>
  </div>`;
    const q = (sel) => this.root.querySelector(sel);
    this.switcherSlot = q('.chat-switcher-slot');
    this.titleEl = q('.chat-pane-title');
    this.roleDutyEl = q('.chat-role-duty');
    // The header band row: the Edits mark and its toggle (renderEditsBand). editsFor is the chat whose state was last asked for.
    this.bandEl = q('.chat-header-band');
    this.editsView = null; this.editsFor = ''; this.editsNote = ''; this.editsBusy = false;
    this.wakeNote = ''; this.wakeBusy = false;
    this.bandEl.onclick = (ev) => { if (ev.target && ev.target.closest && ev.target.closest('.chat-edits-btn')) this.toggleEdits(); };
    this.bandEl.addEventListener('click', (ev) => { if (ev.target && ev.target.closest && ev.target.closest('.chat-wake-btn')) this.toggleWake(); });
    this.bandEl.addEventListener('click', (ev) => { if (ev.target && ev.target.closest && ev.target.closest('.chat-rounds-btn')) this.toggleRounds(); });
    this.bandEl.addEventListener('click', (ev) => this.onRunClick(ev));
    // The profession selector (renderProfessionRow). The list is read once when the pane is built.
    this.professionRow = q('.chat-profession-row');
    this.professionBtn = q('.chat-profession-btn');
    this.professionMenu = q('.chat-profession-menu');
    this.professionNoteEl = q('.chat-profession-note');
    this.professionList = null; this.professionOpen = false; this.professionBusy = false; this.professionNote = ''; this.professionNoteFor = '';
    this.professionRow.onclick = (ev) => this.onProfessionClick(ev);
    // The border, the state word and the effects (renderFrame). Touching the pane counts as looking at what waits for the owner.
    this.stateWordEl = q('.chat-state-word');
    this.frameNoteEl = q('.chat-frame-note');
    this.connected = true;
    this.seenNeed = '';
    this.root.classList.add('chat-card');
    this.root.addEventListener('pointerdown', () => this.markOpened());
    this.root.addEventListener('keydown', () => this.markOpened());
    framedPanes.add(this);
    this.loadProfessions();
    this.providerContainer = q('.chat-provider-container');
    // HUB0008 10/11: header provider label + Swap menu (see syncSwapHeader below).
    this.providerLabelEl = q('.chat-provider-label');
    this.swapBtn = q('.chat-swap-btn');
    this.swapMenu = q('.chat-swap-menu');
    this.swapOpen = false;
    this.swapChoices = [];      // current menu/offer entries; data-swap-index points into this
    this.pendingSwapOffer = null; // failed-turn swapOffer (error event, piece 8), rendered by render()
    this.reserveBtn = q('.chat-reserve-btn');
    this.logBtn = q('.chat-context-log-btn');
    this.logPanel = q('.chat-context-log-panel');
    this.logContent = q('.chat-context-log-content');
    this.logClose = q('.chat-context-log-close');
    // 2026-10-25 (walkthrough): the "Acting on: <project>" selector (see renderProjectRow).
    this.projectRow = q('.chat-project-row');
    this.projectLabelEl = q('.chat-project-label');
    this.projectSelect = q('.chat-project-select');
    this.projectOptions = [];
    this.projectActiveLabel = null;
    this.projectSelect.addEventListener('change', () => this.changeProject(this.projectSelect.value));
    this.loadProjects();
    this.transcriptEl = q('.chat-transcript-host');
    this.handlerEl = q('.chat-handler-host');
    this.handlerEl.addEventListener('toggle', (e) => noteHandlerToggle(handlerOpenBySession, this.sessionId, e.target), true);
    this.input = q('.chat-input');
    this.input.value = typedText.open(this.initialSessionId, null, '');
    this.input.addEventListener('input', () => typedText.keep(this.sessionId, this.input.value));
    this.sendBtn = q('.chat-send-btn');

    this.providerBtn = document.createElement('button');
    this.providerBtn.type = 'button';
    this.providerBtn.className = 'secondary provider-toggle';
    this.providerBtn.title = 'Local model vs. your Claude subscription -- click to switch';
    this.providerContainer.appendChild(this.providerBtn);
    this.syncProviderToggle();
    this.providerBtn.onclick = async (e) => {
      e.stopPropagation();
      if (this.isSending) {
        showToast('Wait for the current reply to finish before switching provider.', 'info');
        return;
      }
      this.providerChoice = this.providerChoice === 'local' ? 'claude' : 'local';
      this.syncProviderToggle();
      await this.startNew();
    };

    // HUB0008 10/11: Swap menu button; outside clicks and Escape close it (same
    // pattern as the session switcher's menu).
    this.swapBtn.onclick = (e) => { e.stopPropagation(); this.setSwapOpen(!this.swapOpen); };
    document.addEventListener('click', (e) => { if (this.swapOpen && !this.root.contains(e.target)) this.setSwapOpen(false); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && this.swapOpen) this.setSwapOpen(false); });

    this.askBtn = q('.chat-ask-btn');
    this.askBtn.onclick = () => this.askUp();
    this.questionStrip = q('.chat-question-strip');
    this.questionStrip.onclick = (ev) => this.onQuestionClick(ev);
    this.heldDrafts = {}; // questionId -> the text typed in its held row
    this.heldBusy = new Set(); // questionIds with an answer or pass-up request running
    this.heldRefusal = {}; // questionId -> the words under a refused held row
    this.questionStrip.addEventListener('input', (ev) => this.onHeldInput(ev));
    this.questionStrip.addEventListener('click', (ev) => this.onHeldClick(ev));
    this.handbackInput = q('.handback-reason');
    this.handbackStatus = q('.handback-status');
    this.handbackCount = q('.handback-count');
    this.handbackList = q('.handback-reasons');
    this.handbackTimer = null;
    this.questions = [];
    this.answering = false; // a turn started by an arriving answer is running
    this.sendBtn.onclick = () => this.send();
    this.input.onkeydown = (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        if (this.isSending || this.answering) return;
        this.send();
      }
    };
    this.reserveBtn.onclick = () => this.toggleReserve();
    this.logBtn.onclick = () => this.showContextLog();
    this.logClose.onclick = () => { this.logPanel.hidden = true; };

    // Save button on a template proposal card (event delegation: render() rebuilds the
    // whole transcript's innerHTML, so per-card listeners would be thrown away every
    // render). Scoped to this pane's root. Reads the card's CURRENT name/text so the
    // user's edits are what get saved; the server persists the outcome (saved / why not)
    // on the proposal, so it survives a reload.
    this.root.addEventListener('click', (e) => this.onRootClick(e));
  }

  // Hand-back: validate, then POST {reason, at}. A saved note renders the stored count and reasons; a failure keeps the text and shows "Not saved".
  async submitHandback() {
    const id = this.sessionId;
    if (!id) return;
    const text = this.handbackInput.value;
    if (!validateReason(text)) { this.showHandbackNotSaved(); return; }
    const record = buildHandback(text, new Date());
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/handback`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(record),
      });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const body = await resp.json();
      if (id !== this.sessionId) return;
      this.handbackInput.value = '';
      this.setHandbackStatus('');
      this.renderHandbacks(body.handbacks);
    } catch (e) {
      if (id !== this.sessionId) return;
      this.showHandbackNotSaved();
    }
  }

  showHandbackNotSaved() {
    this.setHandbackStatus('Not saved');
    clearTimeout(this.handbackTimer);
    this.handbackTimer = setTimeout(() => this.setHandbackStatus(''), HANDBACK_NOT_SAVED_MS);
  }

  setHandbackStatus(text) {
    this.handbackStatus.textContent = text;
  }

  renderHandbacks(records) {
    const s = summarizeHandbacks(records || []);
    this.handbackCount.textContent = `${s.count} hand-back${s.count === 1 ? '' : 's'}`;
    this.handbackList.replaceChildren(...s.reasons.map((r) => {
      const li = document.createElement('li');
      li.textContent = r;
      return li;
    }));
  }

  setSession(session) {
    const prevId = this.sessionId;
    // A finished turn returns a session with no waitingMessages: keep the failed and cancelled rows of the same chat so their text does not vanish.
    const prevRows = this.session && session && this.session.id === session.id ? (this.session.waitingMessages || []) : [];
    if (session && !session.waitingMessages && prevRows.length) {
      session.waitingMessages = prevRows.filter((r) => r.state === 'failed' || r.state === 'cancelled');
    }
    this.session = session;
    this.sessionId = session ? session.id : null;
    this.readRounds(); // also after each reply: the rounds may rest now
    // A DIFFERENT chat was loaded: a pending swap offer or an open Swap menu belong to
    // the previous chat and must not leak into this one. (Same-id updates -- e.g. the
    // swap response itself -- keep state; performSwap() clears the offer explicitly.)
    if (prevId !== this.sessionId) {
      this.pendingSwapOffer = null;
      this.setSwapOpen(false);
      this.professionOpen = false;
      clearTimeout(this.handbackTimer);
      this.setHandbackStatus('');
      this.handbackInput.value = '';
      this.renderHandbacks(session ? session.handbacks : []);
      this.questions = [];
      this.setAnswering(false);
      this.renderQuestions('');
      if (this.sessionId) this.refreshQuestions(true);
      this.loadManagerLink();
    } else {
      this.loadManagerLink();
    }
    this.drawHandlerPage(session);
    this.onSessionChange(session);
    // Mount review history panel in the Reviewer chat (FF-3).
    this.updateReviewHistory(session);
  }

  // FF-3: mounts or unmounts the review history panel based on the current session.
  updateReviewHistory(session) {
    const slot = this.root.querySelector('.chat-review-history-slot');
    if (!slot) return;
    const isReviewer = session && session.title === 'Reviewer';
    if (isReviewer && !this.reviewHistoryPanel) {
      this.reviewHistoryPanel = new ReviewHistoryPanel();
      this.reviewHistoryPanel.mount(slot);
    } else if (!isReviewer && this.reviewHistoryPanel) {
      this.reviewHistoryPanel = null;
      slot.innerHTML = '';
    }
  }

  // Reads this chat's Talk-to-me flag, or clears the toggle when there is no chat.
  // Called from setSession only; a same-chat call reads again only after a failed first read.
  loadManagerLink() {
    if (!this.managerLink) return;
    if (this.sessionId) this.managerLink.load(this.sessionId);
    else this.managerLink.clear();
  }

  // What this chat asked up the chain. opened: the chat was just opened here, so the server also retries an answer that did not get in.
  // Loads the chat again when a turn this screen did not start has begun or ended.
  async refreshQuestions(opened) {
    const id = this.sessionId;
    if (!id) return;
    let body;
    try {
      body = await fetchJson(`api/chat/${encodeURIComponent(id)}/questions${opened ? '?opened=1' : ''}`);
    } catch (e) { return; } // an older plugin or no connection: the pane's own reads say so
    if (id !== this.sessionId || !Array.isArray(body.questions)) return;
    const was = this.answering;
    this.questions = body.questions;
    this.setAnswering(body.busy === true && !this.isSending);
    this.heldView = [body.note, body.toAnswer, body.toAnswerUnavailable];
    this.renderQuestions(...this.heldView);
    if (this.questions.length || this.answering) questionWatcher.watch(this);
    else questionWatcher.unwatch(this);
    const shown = ((this.session && this.session.transcript) || []).length;
    if (!this.isSending && (was !== this.answering || body.turns !== shown)) await this.load();
  }

  setAnswering(on) {
    this.answering = on;
    if (!this.sendBtn || this.isSending) return;
    this.sendBtn.disabled = on;
    this.sendBtn.textContent = on ? 'Replying...' : 'Send';
  }

  renderQuestions(note, toAnswer, toAnswerUnavailable) {
    const strip = this.questionStrip;
    if (!strip) return;
    const rows = questionRows(this.questions);
    const lines = rows.map((r) => `<div class="chat-question-row${r.bad ? ' bad' : ''}"><strong>${escapeHtml(r.title)}</strong>`
      + `<div>${escapeHtml(r.text)}</div>${r.detail ? `<div class="chat-question-detail">${escapeHtml(r.detail)}</div>` : ''}`
      + `${r.retry ? `<button type="button" class="secondary chat-question-retry" data-local="${escapeHtml(r.localId)}">Send again</button>` : ''}</div>`);
    if (this.answering) {
      lines.push('<div class="chat-question-row">Replying to an answer. <button type="button" class="secondary chat-question-stop">Stop</button></div>');
    }
    if (rows.length && note) lines.push(`<div class="chat-question-detail">Who holds it could not be read: ${escapeHtml(note)}</div>`);
    if (toAnswerUnavailable === true) lines.push(`<div class="chat-question-detail">Who holds it could not be read: ${escapeHtml(note || 'the dashboard cannot be reached')}</div>`);
    else lines.push(...toAnswerRowsHtml(toAnswer, Date.now(), this.sessionId, { drafts: this.heldDrafts, busy: this.heldBusy, refusal: this.heldRefusal }));
    strip.hidden = !lines.length;
    strip.innerHTML = lines.join('');
  }

  onQuestionClick(ev) {
    const target = ev.target && ev.target.closest ? ev.target : null;
    if (!target || !this.sessionId) return;
    if (target.closest('.chat-question-stop')) {
      fetch(`api/chat/${encodeURIComponent(this.sessionId)}/stop`, { method: 'POST' }).catch((e) => showToast('Could not stop: ' + e.message));
      return;
    }
    const retry = target.closest('.chat-question-retry');
    const row = retry && this.questions.find((q) => q.localId === retry.dataset.local);
    if (row) this.postQuestion(row.text);
  }

  // Typing in a held row writes its draft and only updates the Answer button, so the field keeps its focus.
  onHeldInput(ev) {
    const t = ev.target;
    if (!t || !t.classList || !t.classList.contains('chat-held-field')) return;
    const row = t.closest('.chat-held-row');
    if (!row) return;
    const qid = row.dataset.questionId;
    this.heldDrafts[qid] = t.value;
    const answer = row.querySelector('.chat-held-answer');
    if (answer) answer.disabled = this.heldBusy.has(qid) || !t.value.trim();
  }

  // One delegated click for the Answer and Pass up buttons of held rows; Stop and Send again are handled by onQuestionClick.
  onHeldClick(ev) {
    const target = ev.target && ev.target.closest ? ev.target : null;
    if (!target) return;
    const answer = target.closest('.chat-held-answer');
    const passUp = target.closest('.chat-held-pass-up');
    if (!answer && !passUp) return;
    const row = target.closest('.chat-held-row');
    if (!row) return;
    const qid = row.dataset.questionId;
    if (answer) this.postHeldAnswer(qid, 'answer', this.heldDrafts[qid] || '');
    else this.postHeldAnswer(qid, 'pass-up');
  }

  // Redraws the held rows from the last read, so the pane maps decide what each row shows.
  redrawHeld() {
    if (this.heldView) this.renderQuestions(...this.heldView);
  }

  // Posts one held question's answer or pass-up, once per click. Both buttons are disabled while it runs. A refusal shows under the row and keeps the typed text.
  async postHeldAnswer(questionId, action, text) {
    const sid = this.sessionId;
    if (!sid || this.heldBusy.has(questionId)) return;
    if (action === 'answer' && !String(text || '').trim()) return;
    this.heldBusy.add(questionId);
    this.redrawHeld();
    const url = `api/chat/${encodeURIComponent(sid)}/held/${encodeURIComponent(questionId)}/${action}`;
    try {
      const init = action === 'answer'
        ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text }) }
        : { method: 'POST' };
      const res = await fetch(url, init);
      if (res.ok) {
        delete this.heldDrafts[questionId];
        delete this.heldRefusal[questionId];
        this.refreshQuestions();
      } else {
        const json = await res.json().catch(() => ({}));
        this.heldRefusal[questionId] = refusalWords(res.status, json && json.error);
      }
    } catch (e) {
      this.heldRefusal[questionId] = refusalWords(undefined, undefined);
    } finally {
      this.heldBusy.delete(questionId);
      this.redrawHeld();
    }
  }

  // The "Ask my manager" button: what is typed goes up the chain, without the model. The text stays in the box unless it was sent.
  async askUp() {
    const text = this.input.value.trim();
    if (!this.session) return;
    if (!text) {
      showToast('Type your question in the box first, then tap Ask my manager.', 'info');
      return;
    }
    this.askBtn.disabled = true;
    const sent = await this.postQuestion(text);
    this.askBtn.disabled = false;
    if (sent && this.input.value.trim() === text) {
      this.input.value = '';
      typedText.keep(this.sessionId, '');
    }
  }

  async postQuestion(text) {
    const id = this.sessionId;
    let sent = false;
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/ask`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ question: text }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(body.error || `Question not sent: HTTP ${resp.status}`);
      sent = true;
    } catch (e) {
      showToast(e.message.startsWith('Question not sent') ? e.message : 'Question not sent: ' + e.message);
    }
    await this.refreshQuestions();
    return sent;
  }

  // The chat's real title, from the sessions list (the multi-chat bar passes it in); shown in the pane header while this pane still shows the same chat.
  setTitle(text) {
    this.titleText = typeof text === 'string' ? text : '';
    this.titleFor = this.sessionId;
    this.titleEl.textContent = this.titleText || (this.session ? fullTitle(this.session.title) : '');
    this.renderRoleDuty(this.session);
  }

  syncProviderToggle() {
    const claude = this.providerChoice === 'claude';
    this.providerBtn.dataset.provider = this.providerChoice;
    this.providerBtn.textContent = providerButtonLabel(this.providerChoice);
    this.providerBtn.classList.toggle('provider-toggle-claude', claude);
  }

  // HUB0008 10/11: the header provider label (swap-view.providerLabel) and the Swap
  // button's visibility track the loaded session. All decisions -- what the label is,
  // which entries the menu lists, what each POST body looks like -- live in
  // static/swap-view.js (piece 9); this method only places them in the DOM. No token
  // or token path ever touches the client here: the menu entries and the swap body
  // carry only labels (swapBody), and the accounts endpoint returns public_view only.
  syncSwapHeader() {
    const has = !!this.session;
    this.providerLabelEl.textContent = has ? providerLabel(this.session) : '';
    this.providerLabelEl.hidden = !has;
    this.swapBtn.hidden = !has;
    if (!has) this.setSwapOpen(false);
  }

  setSwapOpen(open) {
    this.swapOpen = open;
    this.swapMenu.hidden = !open;
    if (open) this.renderSwapMenu();
  }

  // Builds the Swap menu from GET api/chat/accounts (public_view shape: {accounts:
  // [{label, host, live}]}) through swap-view.swapOptions, which drops the session's
  // pinned account and appends the local model (unless the session is already local).
  async renderSwapMenu() {
    const session = this.session;
    if (!session) return;
    this.swapMenu.innerHTML = '<div class="chat-switcher-empty">Loading accounts&hellip;</div>';
    let accounts;
    try {
      const body = await fetchJson('api/chat/accounts');
      accounts = Array.isArray(body.accounts) ? body.accounts : [];
    } catch (e) {
      this.swapMenu.innerHTML = `<div class="chat-switcher-empty">Could not load accounts: ${escapeHtml(e.message)}</div>`;
      return;
    }
    const options = swapOptions(accounts, session);
    this.swapChoices = options;
    this.swapMenu.innerHTML = options.length
      ? options.map((o, i) =>
        `<div class="chat-switcher-row" role="option" data-swap-index="${i}">
           <span class="chat-switcher-main"><span class="chat-switcher-title">${escapeHtml(swapOptionLabel(o))}</span></span>
         </div>`).join('')
      : '<div class="chat-switcher-empty">Nothing else to switch to.</div>';
  }

  // Performs the swap -- the ONE code path shared by a Swap-menu entry and a
  // one-click offer button. POSTs api/chat/<id>/swap with swapBody(option) (piece 7's
  // route validates the account label server-side and returns the updated session
  // with its new marker row in the transcript); setSession + render show it.
  async performSwap(option) {
    const session = this.session;
    if (!session) return;
    if (this.isSending) {
      showToast('Wait for the current reply to finish before switching model.', 'info');
      return;
    }
    this.setSwapOpen(false);
    this.swapBtn.disabled = true;
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(session.id)}/swap`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(swapBody(option)),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(body.description || `HTTP ${resp.status}`);
      this.pendingSwapOffer = null; // the swap succeeded; the offer is stale now
      this.setSession(body);       // updated session -- the marker row renders with it
    } catch (e) {
      showToast('Could not switch model: ' + e.message);
    } finally {
      this.swapBtn.disabled = false;
    }
    this.render();
  }

  // Fetches the pane's CURRENT session (by remembered id), falling back to the most
  // recently used chat when it has none yet or the remembered one is gone. Used on page
  // load and for the host's 'agent-manager-chat-refresh' postMessage.
  async load() {
    let session = null;
    let status = 200;
    if (this.sessionId) {
      try { session = await fetchJson(`api/chat/${encodeURIComponent(this.sessionId)}`); } catch (e) { session = null; status = statusFromError(e); }
    }
    if (!session) {
      try { session = await fetchJson('api/chat/active'); status = 200; } catch (e) { session = null; status = statusFromError(e); }
    }
    this.noteConnection(status);
    // A plugin that cannot be reached says nothing about the chat: keep what is on screen, marked disconnected.
    if (!session && !this.connected) session = this.session;
    // A list that was not read is asked for again on this refresh.
    if (this.connected && this.professionList && !this.professionList.items.length) this.loadProfessions();
    this.setSession(session);
    this.render();
  }

  // Loads a specific chat into the pane (switcher pick). Keeps the current one on failure.
  async loadSession(id) {
    if (this.isSending) {
      showToast('Wait for the current reply to finish before switching chats.', 'info');
      return false;
    }
    try {
      const prevId = this.sessionId;
      this.setSession(await fetchJson(`api/chat/${encodeURIComponent(id)}`));
      if (prevId !== this.sessionId) this.input.value = typedText.open(this.sessionId, prevId, this.input.value);
      this.noteConnection(200);
    } catch (e) {
      this.noteConnection(statusFromError(e));
      showToast('Could not load that chat: ' + e.message);
      return false;
    }
    this.render();
    return true;
  }

  async startNew() {
    if (this.isSending) {
      showToast('Wait for the current reply to finish before starting a new chat.', 'info');
      return false;
    }
    let ok = false;
    try {
      const resp = await fetch('api/chat/new', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ provider: this.providerChoice, fromPage: true }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(body.description || `HTTP ${resp.status}`);
      this.setSession(body);
      // The server returns editsMark so the band shows the right value before the first toggle.
      if (typeof body.editsMark === 'boolean') {
        this.editsFor = this.sessionId;
        this.editsView = { known: true, on: body.editsMark, mark: body.editsMark ? 'red' : null, note: '' };
        this.editsNote = '';
        this.editsBusy = false;
      }
      ok = true;
    } catch (e) {
      showToast('Could not start a new conversation: ' + e.message);
    }
    this.render();
    return ok;
  }

  async onRootClick(e) {
    // Hand-back: the data-action button saves the reason typed in the pane's own input (submitHandback).
    const handbackBtn = e.target.closest && e.target.closest('[data-action="handback"]');
    if (handbackBtn && this.root.contains(handbackBtn)) { this.submitHandback(); return; }
    // HUB0008 10/11: Swap-menu entries and one-click offer buttons both resolve to a
    // data-swap-index into this.swapChoices and share performSwap (same POST body path
    // as the header menu). Checked before the template-card handler below.
    const swapEl = e.target.closest &&
      (e.target.closest('.chat-swap-menu [data-swap-index]') || e.target.closest('.chat-swap-offer-btn'));
    if (swapEl) {
      const option = this.swapChoices[Number(swapEl.dataset.swapIndex)];
      if (option) { this.setSwapOpen(false); this.performSwap(option); }
      return;
    }
    const cmdBtn = e.target.closest && e.target.closest('.cmd-confirm, .cmd-deny');
    if (cmdBtn && this.session && this.root.contains(cmdBtn)) {
      await this.decideCommand(cmdBtn);
      return;
    }
    const btn = e.target.closest && e.target.closest('.tpl-save');
    if (!btn || !this.session || !this.root.contains(btn)) return;
    const card = btn.closest('.tpl-card');
    btn.disabled = true;
    btn.textContent = 'Saving...';
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(this.session.id)}/template/save`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          entry: Number(card.dataset.entry), index: Number(card.dataset.tpl),
          key: card.querySelector('.tpl-key').value, text: card.querySelector('.tpl-text').value,
        }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(body.description || `HTTP ${resp.status}`);
      this.setSession(body.session);
      showToast(body.proposal.message, body.proposal.status === 'saved' ? 'info' : 'error');
    } catch (err) {
      showToast('Could not save template: ' + err.message);
    }
    this.render();
  }

  // Confirm / Deny on a proposed command. The route persists the decision first and, for Confirm, waits for core's runner (up to 15 minutes), so the card shows
  // 'Running...' meanwhile; the stored session that comes back holds the result. An error leaves the proposal as the server has it.
  async decideCommand(btn) {
    const card = btn.closest('.cmd-card');
    if (!card) return;
    const confirm = btn.classList.contains('cmd-confirm');
    const digest = card.dataset.digest || '';
    if (!digest) {
      showToast('Reload to see the current wording');
      return;
    }
    for (const b of card.querySelectorAll('button')) b.disabled = true;
    btn.textContent = confirm ? 'Running...' : 'Denying...';
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(this.session.id)}/command/${encodeURIComponent(card.dataset.proposal)}/${confirm ? 'confirm' : 'deny'}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ digest }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(body.description || `HTTP ${resp.status}`);
      this.setSession(body.session);
    } catch (err) {
      showToast('Could not record that decision: ' + err.message);
      await this.load();
      return;
    }
    this.render();
  }

  // Context Log panel (2026-09-15, see /home/wok/.claude/plans/immutable-noodling-axolotl.md's
  // Phase 5): shows this session's own compacted, durable record -- a plain markdown file
  // context-log-sweep.js (core repo) appends to as the conversation goes, under
  // "Agent Manager Reports/Chat Context Logs/<sessionId>.md" in the Second Brain vault.
  //
  // The fetch below is deliberately an ABSOLUTE path (`/api/second-brain/file?...`), unlike
  // every other fetch()/href/src in this file -- this page is reached through the host
  // dashboard's generic proxy (see this file's own header and chat.html's comment), so a
  // RELATIVE path would resolve against THIS PLUGIN's own routes (forwarded to port 7442,
  // which has no /api/second-brain/* route at all). /api/second-brain/file lives on the
  // CORE dashboard itself (python/dashboard/routes/second_brain.py) -- an absolute path
  // resolves against the proxy's own origin (the host dashboard, same origin the iframe is
  // served through), reaching that real route directly, bypassing the plugin-proxy prefix
  // entirely. This is the one deliberate exception to "always relative" in this file.
  contextLogNotePath() {
    return `Agent Manager Reports/Chat Context Logs/${this.session.id}.md`;
  }

  async showContextLog() {
    if (!this.session) return;
    this.logPanel.hidden = false;
    this.logContent.textContent = 'Loading...';
    try {
      const url = `/api/second-brain/file?path=${encodeURIComponent(this.contextLogNotePath())}`;
      const body = await fetchJson(url);
      this.logContent.textContent = body.content || '(empty)';
    } catch (e) {
      // A 404 here just means nothing has been swept into this session's note yet -- a
      // normal, expected state for a short or brand-new conversation, not an error worth
      // alarming over. Non-404 failures (500, network error, etc.) are logged and shown
      // with a distinct message so the user knows the service is actually broken.
      const is404 = (e && e.status === 404) ||
                    (e && typeof e.message === 'string' && /\b404\b/.test(e.message));
      if (is404) {
        this.logContent.textContent = 'No context log entries yet for this session.';
      } else {
        console.error('showContextLog: failed to load context log', e);
        this.logContent.textContent = 'Failed to load context log. Please try again.';
      }
    }
  }

  // Draws the handler block for the session on screen. A session that carries handlerPage is drawn as is. A
  // cletus-handler session without it (the stored session from a turn never has it) is read once with GET
  // api/chat/<id>; the result is drawn only if that chat is still on screen, and a failed read keeps the block
  // already shown. Any other chat clears the block. Runs only on a chat load or a turn end: no timer, no poll.
  drawHandlerPage(session) {
    if (!this.handlerEl || !session) return;
    const id = session.id;
    resolveHandlerPage(
      session,
      (chatId) => fetchJson(`api/chat/${encodeURIComponent(chatId)}`),
      (chatId) => this.sessionId === chatId,
    )
      .then((r) => {
        if (r) drawHandlerBlock(this.handlerEl, r.handlerPage, escapeHtml, id, handlerOpenBySession);
      })
      .catch((e) => {
        console.warn('handler page not refreshed:', e && e.message);
      });
  }

  // One post of a message that the chat keeps while its reply runs: 202 means the server kept it.
  async postWaiting(session, message, clientId, signal) {
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(session.id)}/message`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message, wait: true, clientId }), signal,
      });
      if (resp.status === 202) return { kept: true };
      const body = await resp.json().catch(() => ({}));
      return { kept: false, reason: body.description || `HTTP ${resp.status}` };
    } catch (err) {
      return { kept: false, reason: err.message };
    }
  }

  async send() {
    if (this.isSending || this.answering) return;
    const message = this.input.value.trim();
    if (!message || !this.session) return;
    const session = this.session; // a mid-stream switch is blocked, but never write into another chat
    this.pendingSwapOffer = null; // a new turn supersedes any previous failed-turn offer
    this.isSending = true;
    this.input.value = '';
    typedText.keep(session.id, '');
    this.input.disabled = true;
    this.sendBtn.disabled = true;
    this.sendBtn.textContent = 'Thinking...';
    const userRow = { role: 'user', text: message };
    session.transcript.push(userRow);
    const assistantEntry = { role: 'assistant', text: '' };
    session.transcript.push(assistantEntry);
    runStore.started(session.id);
    this.render();
    this.onSessionChange(session); // lets the switcher show this chat as busy
    // Idle bound on the reply: aborts the request if nothing arrives for the window (static/stream-idle.js).
    const controller = new AbortController();
    const idle = createIdleGuard(controller, {
      stillRunning: async () => (await fetchJson(`api/chat/${encodeURIComponent(session.id)}/questions`)).busy === true,
    });
    let kept = false; // true once the server has kept this message to send after the running reply
    const clientId = newClientId(); // made once: the second post of this message reuses it
    try {
      // Accept: text/event-stream is REQUIRED here, not cosmetic -- the host dashboard's
      // generic plugin proxy (routes/plugin_proxy.py) only takes its true streaming
      // passthrough path (requests+stream=True, piped chunk by chunk) when BOTH the
      // plugin's own plugins.json entry declares proxy.sse:true AND the client's request
      // carries this header; missing it falls through to the proxy's non-SSE path, which
      // reads the WHOLE upstream response into memory (urllib's r.read()) before ever
      // replying -- the connection this repo's own /api/chat/<id>/message route always
      // streams from gets fully buffered one hop upstream, so every response arrives in
      // one lump at the end instead of trickling in as the model actually generates it.
      // Root-caused live 2026-09-22 (Grimmethy, through the dashboard's proxied iframe --
      // this bug never showed hitting the plugin directly on :7442, only through :7420's
      // proxy): this fetch() had no Accept header at all.
      // Pure helper (kept dependency-free so test/chat-preempt-text.test.mjs can lift it):
      // turn the core's preempt rows into the operator-visible chat text. 'killed' -> freed,
      // 'spared' -> spared (as before); 'busy' -> a holder on this chat's GPU that
      // survived the preempt, so the operator knows their turn is queued behind it.
      // Unknown actions are ignored (no crash, no text).
      function buildPreemptText(lanes) {
        const killed = lanes.filter((l) => l.action === 'killed').map((l) => l.lane);
        const spared = lanes.filter((l) => l.action === 'spared')
          .map((l) => `${l.lane} (${Math.round((l.ageSeconds || 0) / 60)}m in)`);
        const busy = lanes.filter((l) => l.action === 'busy')
          .map((l) => `busy: ${l.lane} ${l.taskId} (${l.phase}) - your turn is queued behind it`);
        const bits = [];
        if (killed.length) bits.push('freed ' + killed.join(', '));
        if (spared.length) bits.push('spared ' + spared.join(', '));
        if (busy.length) bits.push(busy.join(', '));
        if (!bits.length) return '';
        return `⚡ ${bits.join(' · ')}\n\n`;
      }
      idle.touch(); // the window covers the wait for headers as well as the stream
      const resp = await fetch(`api/chat/${encodeURIComponent(session.id)}/message`, {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'Accept': 'text/event-stream' },
        body: JSON.stringify({ message }), signal: controller.signal,
      });
      this.noteConnection(resp.status);
      if (!resp.ok || !resp.body) {
        const body = await resp.json().catch(() => ({}));
        throw new Error(body.description || `HTTP ${resp.status}`);
      }
      const reader = resp.body.getReader();
      const decoder = new TextDecoder();
      let buf = '';
      let finalSession = null;
      let streamErr = null;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        idle.touch(); // a chunk arrived: re-arm the idle window
        buf += decoder.decode(value, { stream: true });
        const frames = buf.split('\n\n');
        buf = frames.pop();
        for (const frame of frames) {
          const line = frame.split('\n').find((l) => l.startsWith('data: '));
          if (!line) continue;
          const evt = JSON.parse(line.slice(6));
          if (evt.type === 'preempt') {
            const preemptText = buildPreemptText(evt.lanes || []);
            if (preemptText) { assistantEntry.text = preemptText; this.render(); }
          } else if (evt.type === 'chunk') {
            assistantEntry.text += evt.text;
            this.render();
          } else if (evt.type === 'stopped') {
            runStore.sawStopped(session.id);
            this.renderRunControls();
          } else if (evt.type === 'final') {
            finalSession = evt.session;
          } else if (evt.type === 'error') {
            streamErr = evt.error;
            // HUB0008 10/11: a failed CLAUDE turn classified as a limit error carries
            // swapOffer {kind, options} on the SAME error event (routes/chat.py, piece
            // 8). Hold it so render() shows the one-click offer; absent on every other
            // error (local turns, unclassified) -- then nothing extra is rendered.
            this.pendingSwapOffer = evt.swapOffer || null;
          }
        }
      }
      if (streamErr) throw new Error(streamErr);
      // Every turn ends with a `final` frame. A stream that just stops (the chat service restarted) must not look like a blank answer.
      if (!finalSession) throw new Error('the reply stopped before the turn finished (the chat service may have restarted)');
      this.setSession(finalSession);
    } catch (e) {
      // The idle window ended the request: say so plainly instead of showing a raw AbortError.
      if (idle.fired) e = new Error(STREAM_STALL_MESSAGE);
      // Refused because an answer's turn holds the chat: nothing was stored, so the message goes back in the box.
      if (e.message.includes('already running') && !this.input.value) {
        this.input.value = message;
        typedText.keep(session.id, message);
        const posted = await this.postWaiting(session, message, clientId, controller.signal);
        if (posted.kept) {
          kept = true;
          this.input.value = '';
          typedText.keep(session.id, '');
          const i = session.transcript.indexOf(userRow);
          if (i !== -1) session.transcript.splice(i, 1);
          const j = session.transcript.indexOf(assistantEntry);
          if (j !== -1) session.transcript.splice(j, 1);
          session.waitingMessages = (session.waitingMessages || []).concat([{ clientId, text: message, state: 'waiting', error: '' }]);
        } else {
          e = new Error(posted.reason);
        }
      }
      if (!kept) {
      showToast('Chat message failed: ' + e.message);
      // The server persists stream errors into the transcript; re-read it so the saved
      // entry shows. If it couldn't (dropped connection, server down) keep the local
      // transcript and write the error into it ourselves -- never let it only flash.
      let refreshed = null;
      try {
        refreshed = await fetchJson(`api/chat/${encodeURIComponent(session.id)}`);
        this.noteConnection(200);
      } catch (e2) { this.noteConnection(statusFromError(e2)); /* fall back below */ }
      const last = refreshed && refreshed.transcript && refreshed.transcript[refreshed.transcript.length - 1];
      if (refreshed && refreshed.id === session.id && last && last.error) {
        this.setSession(refreshed);
      } else {
        assistantEntry.text = (assistantEntry.text ? assistantEntry.text + '\n\n' : '') + 'Error: ' + e.message;
        assistantEntry.error = true;
      }
      }
    } finally {
      idle.stop(); // no idle timer outlives the request, on any exit
      runStore.finished(session.id);
      this.isSending = false;
      this.input.disabled = false;
      this.sendBtn.disabled = false;
      this.sendBtn.textContent = 'Send';
    }
    this.render();
    this.onSessionChange(this.session);
    this.refreshQuestions(); // the reply may have asked something, or an answer was waiting for this turn to end
  }

  async toggleReserve() {
    if (!this.session) return;
    const btn = this.reserveBtn;
    const wantOn = !this.session.reserved;
    btn.disabled = true;
    // No client-side timeout, deliberately -- reserving ON can genuinely block
    // server-side (the core dashboard's own acquire() waiting on a busy worker lane).
    btn.textContent = wantOn ? 'Reserving...' : 'Releasing...';
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(this.session.id)}/reserve`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ on: wantOn }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error(body.description || `HTTP ${resp.status}`);
      this.setSession(body);
    } catch (e) {
      showToast('Could not toggle reservation: ' + e.message);
    } finally {
      btn.disabled = false;
    }
    this.render();
  }

  // 2026-10-25 (walkthrough): "Acting on: <label> (active|chosen)" under the chat title.
  // A new chat used to open with no indication of its target project, so the dashboard's
  // active project could silently become the wrong task queue. Options come from
  // GET api/chat/projects (the same registry the core list_projects tool reads);
  // changing one PATCHes api/chat/<id>/project and appends a one-line system note
  // to the transcript (rendered as a "System" row by chatRenderTranscript).
  async loadProjects() {
    try {
      const data = await fetchJson('api/chat/projects');
      this.projectOptions = Array.isArray(data && data.projects) ? data.projects : [];
      this.projectActiveLabel = data && data.active;
    } catch (e) {
      this.projectOptions = [];
      this.projectActiveLabel = null;
    }
    this.renderProjectRow();
  }

  renderProjectRow() {
    // Alphabetical, case-insensitive, so the selector is easy to scan (the server sorts too).
    const cmp = (x, y) => String(x).localeCompare(String(y), undefined, { sensitivity: 'base' });
    const tagOf = (o) => o.tag || 'Other';
    const opts = [...(this.projectOptions || [])].sort((a, b) => cmp(tagOf(a), tagOf(b)) || cmp(a.label, b.label));
    if (!opts.length) { this.projectRow.hidden = true; return; }
    this.projectRow.hidden = false;
    const chosen = this.session && this.session.chosen_project;
    const current = chosen || this.projectActiveLabel || opts[0].label;
    this.projectSelect.innerHTML = opts.map(o =>
      `<option value="${escapeHtml(o.label)}"${o.label === current ? ' selected' : ''}>${escapeHtml(tagOf(o) + ' \u00b7 ' + o.label)}</option>`
    ).join('');
    this.projectLabelEl.textContent = `Acting on: ${current}${chosen ? ' (chosen)' : ' (active)'}`;
  }

  async changeProject(label) {
    if (!label || !this.session || !this.session.id) return;
    if (label === this.session.chosen_project) { this.renderProjectRow(); return; }
    if (this.isSending) {
      showToast('Wait for the current reply to finish before changing project.', 'info');
      this.renderProjectRow();
      return;
    }
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(this.session.id)}/project`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ project: label }),
      });
      const body = await resp.json().catch(() => ({}));
      if (!resp.ok) throw new Error((body && body.error) || `HTTP ${resp.status}`);
      if (this.session) this.session.chosen_project = body.chosen_project || label;
      this.renderProjectRow();
      showToast(`Now acting on: ${label}`, 'info');
    } catch (e) {
      this.renderProjectRow();
      showToast('Could not change project: ' + e.message);
    }
  }

  // The owner has looked at this chat: what waits now stops shaking. A later approval request is a new key and shakes again.
  markOpened() {
    const key = needKey(this.session);
    if (key === this.seenNeed) return;
    this.seenNeed = key;
    this.renderFrame();
  }

  // What a request of this pane found out about the chat plugin: its status, or 0 when there was no answer.
  noteConnection(status) {
    const connected = connectedFromStatus(status);
    if (connected === this.connected) return;
    this.connected = connected;
    this.renderFrame();
  }

  renderFrame() {
    if (!this.professionRow) return;
    const view = paneState({
      session: this.session, list: this.professionList, connected: this.connected, seenNeed: this.seenNeed,
      busy: this.isSending || this.rowBusy, reducedMotion: readReducedMotion(window),
    });
    const set = (name, value) => { if (value) this.root.style.setProperty(name, value); else this.root.style.removeProperty(name); };
    set('--card-colour', view.colour);
    set('--card-text', view.textColour);
    this.professionRow.classList.toggle('has-colour', !!view.colour);
    this.professionRow.hidden = !(this.session && this.professionList) && this.connected;
    this.stateWordEl.hidden = false;
    this.stateWordEl.textContent = view.stateWord;
    this.stateWordEl.classList.toggle('chat-fx-marker', !!view.marker);
    this.frameNoteEl.hidden = !view.note;
    this.frameNoteEl.textContent = view.note;
    // The shake moves the pane sideways; its parent clips that so the page never scrolls.
    if (this.root.parentElement) this.root.parentElement.classList.add('chat-fx-host');
    applyEffects(this.root, view);
  }

  async loadProfessions() {
    let status = 0; let body = null;
    try {
      const resp = await fetch('api/chat/professions');
      status = resp.status;
      body = await resp.json().catch(() => null);
    } catch (e) { /* no answer: professionsFromResponse words it */ }
    this.noteConnection(status);
    this.professionList = professionsFromResponse(status, body);
    this.renderProfessionRow();
  }

  onProfessionClick(ev) {
    const target = ev.target && ev.target.closest ? ev.target : null;
    if (!target) return;
    const option = target.closest('.chat-profession-option');
    if (option) { this.chooseProfession(option.dataset.profession); return; }
    if (target.closest('.chat-profession-btn')) { this.professionOpen = !this.professionOpen; this.renderProfessionRow(); }
  }

  async chooseProfession(profession) {
    const id = this.sessionId;
    this.professionOpen = false;
    if (!id || this.professionBusy || (this.session && this.session.profession === profession)) { this.renderProfessionRow(); return; }
    if (this.isSending) {
      showToast('Wait for the current reply to finish before changing the profession.', 'info');
      this.renderProfessionRow();
      return;
    }
    this.professionBusy = true;
    this.renderProfessionRow();
    let status = 0; let body = null;
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/profession`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ profession }),
      });
      status = resp.status;
      body = await resp.json().catch(() => null);
    } catch (e) { /* no answer: professionOutcome words it */ }
    this.noteConnection(status);
    this.professionBusy = false;
    if (this.sessionId !== id) { this.renderProfessionRow(); return; }
    const out = professionOutcome(status, body);
    this.professionNote = out.note; this.professionNoteFor = id;
    if (out.ok) { this.setSession(out.session); this.render(); } else { this.renderProfessionRow(); }
  }

  renderProfessionRow() {
    const note = this.professionNoteFor === this.sessionId ? this.professionNote : '';
    const view = professionBand(this.professionList, this.session, this.professionBusy, note);
    this.renderFrame();
    if (!view.show) return;
    const swatch = (colour) => {
      const dot = document.createElement('span');
      dot.className = 'chat-profession-swatch';
      if (colour) dot.style.background = colour;
      return dot;
    };
    this.professionBtn.textContent = '';
    this.professionBtn.appendChild(swatch(view.colour));
    this.professionBtn.appendChild(document.createTextNode(view.label + ' \u25BE'));
    this.professionBtn.disabled = view.disabled;
    const open = this.professionOpen && !view.disabled;
    this.professionBtn.setAttribute('aria-expanded', String(open));
    this.professionMenu.hidden = !open;
    this.professionMenu.textContent = '';
    for (const item of view.items) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'secondary chat-profession-option';
      btn.dataset.profession = item.id;
      btn.setAttribute('role', 'option');
      btn.setAttribute('aria-selected', String(item.selected));
      btn.appendChild(swatch(item.colour));
      btn.appendChild(document.createTextNode(item.label));
      this.professionMenu.appendChild(btn);
    }
    this.professionNoteEl.hidden = !view.note;
    this.professionNoteEl.textContent = view.note;
  }

  // Stop and End (static/stop-view.js), drawn into the header band beside the Edits mark. Redrawn only when what they show changes, so
  // a button is not replaced under a finger while reply chunks arrive.
  runView() {
    return runStore.view(this.sessionId, this.rowBusy);
  }

  renderRunControls() {
    if (JSON.stringify(this.runView()) !== this.runKey) this.renderEditsBand();
  }

  setRowBusy(busy) {
    this.rowBusy = !!busy;
    this.renderRunControls();
    this.renderFrame();
  }

  appendRunControls(run) {
    const button = (cls, text, disabled) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'secondary chat-run-btn ' + cls;
      btn.textContent = text;
      btn.disabled = disabled;
      this.bandEl.appendChild(btn);
    };
    if (run.showStop) button('chat-stop-btn', run.stopLabel, run.stopDisabled);
    button('chat-end-btn', 'End', false);
    if (run.note) {
      const note = document.createElement('div');
      note.className = 'chat-run-note';
      note.setAttribute('role', 'alert');
      note.textContent = run.note;
      this.bandEl.appendChild(note);
    }
  }

  onRunClick(ev) {
    const target = ev.target && ev.target.closest ? ev.target : null;
    if (!target || !this.sessionId) return;
    if (target.closest('.chat-stop-btn')) this.stopRun();
    else if (target.closest('.chat-end-btn')) this.endRun();
  }

  async stopRun() {
    await runStore.stop(this.sessionId, (url, options) => fetch(url, options), () => { this.renderRunControls(); this.onRunChange(); });
  }

  // End closes the chat on the server (which also stops its running turn). The multi-chat page passes onEnd so the pane leaves the grid.
  async endRun() {
    const id = this.sessionId;
    if (this.onEnd) { await this.onEnd(id); return; }
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/close`, { method: 'POST' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    } catch (e) {
      showToast('Could not end that chat: ' + e.message);
      return;
    }
    runStore.forget(id);
    this.sessionId = null;
    await this.load();
  }

  // Edits toggle (chat toggles FF-1). Read once for each chat shown (an event, never a timer); a chat that cannot be read says why in the band.
  async loadEdits() {
    const id = this.sessionId;
    if (!id) return;
    let status = 0; let body = null;
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/edits`);
      status = resp.status;
      body = await resp.json().catch(() => null);
    } catch (e) { /* no answer: editsFromResponse words it */ }
    this.noteConnection(status);
    if (this.sessionId !== id) return; // another chat is on screen now
    this.editsView = editsFromResponse(status, body);
    this.renderEditsBand();
  }

  async toggleEdits() {
    const id = this.sessionId;
    if (!id || !this.editsView || !this.editsView.known || this.editsBusy) return;
    this.editsBusy = true;
    this.renderEditsBand();
    let status = 0; let body = null;
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/edits`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(editsPatchBody(this.editsView)),
      });
      status = resp.status;
      body = await resp.json().catch(() => null);
    } catch (e) { /* no answer: editsToggleOutcome words it */ }
    this.noteConnection(status);
    this.editsBusy = false;
    if (this.sessionId !== id) return;
    const out = editsToggleOutcome(status, body);
    if (out.ok) { this.editsView = out.view; this.editsNote = ''; } else { this.editsNote = out.note; }
    this.renderEditsBand();
  }

  renderEditsBand() {
    const band = editsBand(this.editsView, this.editsBusy, this.editsNote);
    const run = this.runView();
    this.runKey = JSON.stringify(run);
    this.bandEl.hidden = !band.show && !run.show;
    this.bandEl.textContent = '';
    if (run.show) this.appendRunControls(run);
    if (!band.show) return;
    const label = document.createElement('span');
    label.className = 'chat-edits-label' + (band.mark ? ' chat-edits-red' : '');
    label.textContent = band.label;
    this.bandEl.appendChild(label);
    if (band.buttonLabel) {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'secondary chat-edits-btn';
      btn.textContent = band.buttonLabel;
      btn.disabled = band.buttonDisabled;
      this.bandEl.appendChild(btn);
    }
    if (band.note) {
      const note = document.createElement('div');
      note.className = 'chat-edits-note';
      note.textContent = band.note;
      this.bandEl.appendChild(note);
    }
    this.appendSwitches();
  }

  appendSwitches() {
    this.appendSwitch(wakeBand(this.session, this.wakeBusy, this.wakeNote), 'chat-wake-btn');
    const rounds = this.rounds && this.rounds.id === this.sessionId ? this.rounds : null; // never those of the chat shown before
    this.appendSwitch(roundsBand(this.session, rounds, rounds && rounds.busy, rounds && rounds.note), 'chat-rounds-btn');
  }

  appendSwitch(wake, buttonClass) {
    if (!wake.show) return;
    const label = document.createElement('span');
    label.className = 'chat-wake-label';
    label.textContent = wake.label;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'secondary ' + buttonClass;
    btn.textContent = wake.buttonLabel;
    btn.disabled = wake.buttonDisabled;
    this.bandEl.append(label, btn);
    if (!wake.note) return;
    const note = document.createElement('div');
    note.className = 'chat-edits-note';
    note.textContent = wake.note;
    this.bandEl.appendChild(note);
  }

  async toggleWake() {
    const id = this.sessionId;
    const session = this.session;
    if (!id || !session || this.wakeBusy) return;
    this.wakeBusy = true;
    this.renderEditsBand();
    let status = 0; let body = null;
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/wake-on-events`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ on: session.wakeOnEvents !== true }),
      });
      status = resp.status;
      body = await resp.json().catch(() => null);
    } catch (e) { /* no answer: wakeOutcome words it */ }
    this.noteConnection(status);
    if (this.sessionId !== id) return; // another chat is on screen now
    this.wakeBusy = false;
    const out = wakeOutcome(status, body);
    if (out.ok && this.session) this.session.wakeOnEvents = out.on;
    this.wakeNote = out.note;
    this.renderEditsBand();
  }

  // Reads the rounds switch of the chat on screen. A failed read keeps what is shown.
  async readRounds(note = '', pressed = false) {
    const id = this.sessionId;
    if (!id || !this.bandEl || (this.rounds && this.rounds.id === id && this.rounds.busy && !pressed)) return; // a press reads it at its end
    const read = this.roundsRead = (this.roundsRead || 0) + 1;
    let got = null;
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/auto-rounds`);
      if (resp.status === 200) got = await resp.json();
    } catch (e) { /* the switch stays as it was */ }
    if (this.roundsRead !== read) return; // a later read, a press or another chat came in between
    const before = this.rounds && this.rounds.id === id ? this.rounds : {};
    this.rounds = Object.assign({}, got || before, { id, busy: false, note });
    this.renderEditsBand();
  }

  async toggleRounds() {
    const rounds = this.rounds;
    const id = this.sessionId;
    if (!id || !rounds || rounds.id !== id || rounds.busy) return;
    rounds.busy = true;
    this.roundsRead = (this.roundsRead || 0) + 1; // a read sent before this press may not answer after it
    this.renderEditsBand();
    let status = 0; let body = null;
    try {
      const resp = await fetch(`api/chat/${encodeURIComponent(id)}/auto-rounds`, {
        method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ on: rounds.on !== true }),
      });
      status = resp.status;
      body = await resp.json().catch(() => null);
    } catch (e) { /* no answer: roundsRefusal words it */ }
    if (this.sessionId === id) await this.readRounds(roundsRefusal(status, body), true);
    else rounds.busy = false;
  }

  // The role beside the duty in the header (roleDutyText in profession-view.js decides the words); hidden when there is nothing to show.
  renderRoleDuty(session) {
    if (!this.roleDutyEl) return;
    const text = roleDutyText(this.professionList, session);
    this.roleDutyEl.textContent = text;
    this.roleDutyEl.hidden = !text;
  }

  render() {
    const session = this.session;
    this.syncSwapHeader();
    this.renderRunControls();
    this.renderProfessionRow();
    if (this.sessionId && this.editsFor !== this.sessionId) {
      this.editsFor = this.sessionId; this.editsView = null; this.editsNote = ''; this.editsBusy = false;
      this.wakeNote = ''; this.wakeBusy = false;
      this.renderEditsBand();
      this.loadEdits();
    }
    // A loaded session has no `title` (only the sessions list does), so the host page hands the real title in through setTitle(); it counts only while this pane still shows that chat.
    this.titleEl.textContent = this.titleText && this.titleFor === this.sessionId ? this.titleText : (session ? fullTitle(session.title) : '');
    this.renderRoleDuty(session);
    this.renderProjectRow();
    if (session && session.provider && this.providerChoice !== session.provider) {
      this.providerChoice = session.provider;
      this.syncProviderToggle();
    }

    const showReserve = !!session && session.provider === 'local';
    this.reserveBtn.style.display = showReserve ? '' : 'none';
    if (showReserve) {
      this.reserveBtn.classList.toggle('active', !!session.reserved);
      this.reserveBtn.textContent = session.reserved ? 'Reserved' : 'Reserve';
      this.reserveBtn.title = session.reserved
        ? 'Holding the local model exclusively -- click to release it back to the worker lanes'
        : 'Hold the local model exclusively for this conversation until you turn it back off';
    }

    this.transcriptEl.innerHTML = session && session.transcript.length
      ? chatRenderTranscript(session.transcript, session)
      : '<div class="empty">Say something to the chat.</div>';
    // HUB0008 10/11: the failed-turn one-click swap offer. offerText (swap-view, piece 9)
    // decides whether there is anything to offer at all -- null/missing offer, unknown
    // kind or an empty options list all yield '' and we render NOTHING extra. When it
    // speaks, one button per option, each wired (via onRootClick) to the same
    // performSwap POST as the header Swap menu. Appended INSIDE the transcript scroll
    // box when one exists so it scrolls with the failed turn.
    if (this.pendingSwapOffer) {
      const offer = this.pendingSwapOffer;
      const text = offerText(offer);
      const options = Array.isArray(offer.options) ? offer.options : [];
      if (text && options.length) {
        this.swapChoices = options;
        const html =
          `<div class="chat-swap-offer">` +
          `<div class="chat-swap-offer-text">${escapeHtml(text)}</div>` +
          `<div class="chat-swap-offer-actions">` +
          options.map((o, i) =>
            `<button type="button" class="secondary chat-swap-offer-btn" data-swap-index="${i}">` +
            `Switch to ${escapeHtml(swapOptionLabel(o))}</button>`).join('') +
          `</div></div>`;
        const target = this.transcriptEl.querySelector('.chat-transcript') || this.transcriptEl;
        target.insertAdjacentHTML('beforeend', html);
      }
    }
    const scrollBox = this.transcriptEl.querySelector('.chat-transcript');
    if (scrollBox) scrollBox.scrollTop = scrollBox.scrollHeight;
  }
}

// Session switcher: the header dropdown listing GET api/chat/sessions. Pure formatting
// lives in sessions-view.js; this class only does DOM + fetches. The list re-fetches every
// 5s while the dropdown is open and after any action.
class SessionSwitcher {
  constructor(slot, { getSelectedId, onSelect, onNew, onClose, getRoots, getProfessions, buttonLabel }) {
    this.slot = slot;
    this.getProfessions = getProfessions || (() => null); // the profession list, for the role beside each row's duty
    this.buttonLabel = buttonLabel || null; // a fixed button text (the multi-chat bar's 'All chats'); null shows the selected chat's title
    this.getSelectedId = getSelectedId;
    this.onSelect = onSelect;
    this.onNew = onNew;
    this.onClose = onClose;
    this.getRoots = getRoots || (() => []);
    this.rows = [];
    // Read-only terminal sessions from the optional session agent (see agent_client.py).
    this.terminal = { enabled: false, reachable: false, rows: [], hosts: [], skipped: [] };
    // One EventSource per host (HUB0017), keyed by host name; '' is the single-host
    // fallback stream. Closed together by stopEvents().
    this.hostEvents = {};
    this._eventSignature = null;
    // Terminal-section host filter: '' means All.
    this.hostFilter = '';
    // HUB0010 9/10: the type-to-filter query (terminal rows only), the terminal rows as
    // last DISPLAYED (what Ctrl+1..9 counts), and the key of the row Ctrl+N jumped to.
    this.filterQuery = '';
    this.displayedTerminalRows = [];
    this.jumpedKey = null;
    this.open = false;
    // Archive: the Archived list is read from api/chat/session-index only while it is open; `archiveNote` is the one line the last
    // archive request answered with (the reason when it was refused).
    this.archivedOpen = false;
    this.archivedRows = [];
    this.archiveNote = null;
    this.pollTimer = null;
    // Attention state (piece 2/10): the previous {key: status} map returned by
    // attentionStep (attention-view.js, piece 1), the set of keys that newly became
    // waiting on the last step (drives the amber flash class), the count we last
    // posted, and the page's original <title> so we can prefix/restore it. Holds only
    // row identity + status strings -- never any token/credential.
    this.attentionPrev = null;
    this.attentionNewlyWaiting = new Set();
    this.lastAttentionCount = null;
    this.originalTitle = (typeof document !== 'undefined' && document) ? document.title : null;
    // Chime (HUB0010 3/10): off by default, remembered under localStorage 'chat-chime'; the AudioContext is created lazily after a user gesture.
    this.chimeEnabled = readChimeSetting();
    this.audioCtx = null;
    this.slot.innerHTML = `
      <div class="chat-handoffs-line" hidden><span class="chat-handoffs-text" role="status"></span><button type="button" class="secondary chat-handoffs-stop">Stop</button></div>
      <button type="button" class="secondary chat-switcher-btn" aria-haspopup="listbox" aria-expanded="false"></button>
      <div class="chat-switcher-menu" hidden></div>`;
    this.btn = this.slot.querySelector('.chat-switcher-btn');
    this.menu = this.slot.querySelector('.chat-switcher-menu');
    // The filter box lives outside the list that render() rebuilds, so typing never
    // loses its value or focus when the list refreshes.
    this.menu.innerHTML = '<input type="text" class="chat-switcher-filter" placeholder="Filter chats" aria-label="Filter chats" autocomplete="off"><div class="chat-switcher-list"></div>';
    this.filterInput = this.menu.querySelector('.chat-switcher-filter');
    this.list = this.menu.querySelector('.chat-switcher-list');
    this.handoffsLine = this.slot.querySelector('.chat-handoffs-line');
    this.handoffsText = this.slot.querySelector('.chat-handoffs-text');
    this.handoffsStop = this.slot.querySelector('.chat-handoffs-stop');
    this.handoffs = { enabled: false, queued: 0, error: '' };
    this.handoffsStop.onclick = (e) => { e.stopPropagation(); this.pressHandoffStop(); };
    this.filterInput.addEventListener('input', () => { this.filterQuery = this.filterInput.value; this.jumpedKey = null; this.render(); });
    this.btn.onclick = (e) => { e.stopPropagation(); this.setOpen(!this.open); };
    this.menu.addEventListener('click', (e) => this.onMenuClick(e));
    this.menu.addEventListener('change', (e) => this.onMenuChange(e));
    document.addEventListener('click', (e) => { if (this.open && !this.slot.contains(e.target)) this.setOpen(false); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && this.open) this.setOpen(false); });
    document.addEventListener('keydown', (e) => this.onJumpKey(e));
    // refresh() is called from the 5 s timer, every pane change and every multi-chat render; a stack of callers used to
    // become a stack of request pairs (22/s seen). The gate coalesces them: one run in flight, at most one per second.
    this.refresh = createRefreshGate(() => this._refreshNow(), { minGapMs: 1000 });
    this.renderButton();
  }

  setOpen(open) {
    this.open = open;
    if (!open) this.jumpedKey = null;
    this.menu.hidden = !open;
    this.btn.setAttribute('aria-expanded', String(open));
    clearInterval(this.pollTimer);
    this.pollTimer = null;
    this.stopEvents();
    if (open) {
      this.refresh().then(() => { if (this.open) this.startEvents(); });
      this.pollTimer = setInterval(() => this.refresh(), 5000);
    }
  }

  // Live terminal-session updates while the dropdown is open. One EventSource per host
  // (HUB0017); each reconnects by itself, and the 5s refresh() above is the fallback
  // when a stream is down. A single host uses the plain single-host URL.
  startEvents() {
    if (!this.terminal.enabled || !this.terminal.reachable || typeof EventSource === 'undefined') return;
    const hosts = (Array.isArray(this.terminal.hosts) && this.terminal.hosts.length)
      ? this.terminal.hosts
      : hostsOf(this.terminal.rows);
    if (!hosts.length) return;
    const signature = hosts.join('\u0000');
    if (this._eventSignature === signature) return; // streams already match the host list
    this.stopEvents(); // host list changed: close all, reopen fresh
    this._eventSignature = signature;
    if (hosts.length === 1) {
      this.openEventStream(hosts[0], 'api/chat/terminal-sessions/events');
    } else {
      for (const host of hosts) {
        this.openEventStream(host, 'api/chat/terminal-sessions/events?host=' + encodeURIComponent(host));
      }
    }
  }

  openEventStream(host, url) {
    const events = new EventSource(url);
    this.hostEvents[host] = events;
    for (const name of ['session.updated', 'session.removed']) {
      events.addEventListener(name, (e) => {
        let data = null;
        try { data = JSON.parse(e.data); } catch (err) { return; }
        this.terminal.rows = applyTerminalEvent(this.terminal.rows, name, data);
        this.applyAttention(); // piece 2/10: after each terminal-rows update
        this.render();
      });
    }
  }

  stopEvents() {
    for (const host of Object.keys(this.hostEvents)) this.hostEvents[host].close();
    this.hostEvents = {};
    this._eventSignature = null;
  }

  // Piece 2/10: after EVERY terminal-rows update, run the pure attention step
  // (attention-view.js, piece 1) and apply its result to the DOM:
  //   - the amber classes come from this.attentionNewlyWaiting (used in
  //     renderTerminalSection/renderTerminalRow below),
  //   - the tab <title> becomes '(N) <original>' while anything is waiting and is
  //     restored at 0,
  //   - the parent (dashboard) is told the count via postMessage.
  // NOTE: the dashboard's own tab BADGE is a separate change in the dashboard repo and
  // is intentionally NOT implemented here -- we only post the count.
  // All decision logic stays in attention-view.js; this method only reads its result
  // and wires the DOM. Every browser API (document, window.parent, postMessage,
  // location.origin) is guarded so nothing throws in a non-DOM / test environment.
  applyAttention() {
    if (typeof attentionStep !== 'function') return;
    const rows = (this.terminal && Array.isArray(this.terminal.rows)) ? this.terminal.rows : [];
    let res;
    try {
      res = attentionStep(this.attentionPrev, rows);
    } catch (err) {
      return; // never let attention break the switcher
    }
    this.attentionPrev = res.map;
    this.attentionNewlyWaiting = new Set(res.newlyWaiting);
    if (res.newlyWaiting.length) this.maybeChime(res.newlyWaiting);

    // Tab title: '(N) <original>' while N > 0, restored when N is 0.
    if (typeof document !== 'undefined' && document && this.originalTitle != null) {
      document.title = res.count > 0 ? '(' + res.count + ') ' + this.originalTitle : this.originalTitle;
    }

    // Tell the dashboard on every change of count (its badge is a separate repo change).
    if (res.count !== this.lastAttentionCount) {
      this.lastAttentionCount = res.count;
      try {
        if (typeof window !== 'undefined' && window && window.parent &&
            typeof window.parent.postMessage === 'function') {
          const origin = (window.location && window.location.origin) ? window.location.origin : '*';
          window.parent.postMessage({ type: 'chat-attention', count: res.count }, origin);
        }
      } catch (err) {
        // postMessage to an opaque/unknown origin can throw SecurityError -- ignore.
      }
    }
  }

  // Reads the handoff count (GET api/chat/handoffs) and shows it. A failed read shows its reason in the line.
  async readHandoffs() {
    try {
      const h = await fetchJson('api/chat/handoffs');
      this.handoffs = { enabled: !!h.enabled, queued: Number(h.queued) || 0, error: '' };
    } catch (e) {
      this.handoffs = Object.assign({}, this.handoffs, { error: 'Handoffs could not be read: ' + e.message });
    }
    this.renderHandoffs();
  }

  renderHandoffs() {
    const h = this.handoffs || {};
    const show = !!h.error || h.queued > 0;
    this.handoffsLine.hidden = !show;
    this.handoffsText.textContent = h.error || ('Handoffs: ' + h.queued + ' queued');
  }

  // One press: POST the stop, then read the count again. A failed press shows its reason and the button works again.
  async pressHandoffStop() {
    this.handoffsStop.disabled = true;
    try {
      const r = await fetch('api/chat/handoffs/stop', { method: 'POST' });
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.error || ('HTTP ' + r.status));
    } catch (e) {
      this.handoffs = Object.assign({}, this.handoffs, { error: 'Stop failed: ' + e.message });
      this.renderHandoffs();
      this.handoffsStop.disabled = false;
      return;
    }
    this.handoffsStop.disabled = false;
    await this.readHandoffs();
  }

  async _refreshNow() {
    try {
      this.rows = orderSessions(await fetchJson('api/chat/sessions'));
    } catch (e) {
      // Keep the last known rows; the dropdown just goes stale until the next tick.
    }
    await this.readHandoffs(); // the count follows the same refresh as the list
    try {
      const t = await fetchJson('api/chat/terminal-sessions');
      this.terminal = {
        enabled: !!t.enabled,
        reachable: !!t.reachable,
        rows: Array.isArray(t.sessions) ? t.sessions : [],
        hosts: Array.isArray(t.hosts) ? t.hosts : [],
        skipped: Array.isArray(t.skipped) ? t.skipped : [],
      };
    } catch (e) {
      // Same: keep what we had.
    }
    if (this.archivedOpen) {
      try {
        const a = await fetchJson('api/chat/session-index?archived=1');
        this.archivedRows = Array.isArray(a.rows) ? a.rows : [];
      } catch (e) {
        this.archiveNote = { ok: false, message: 'The archived list could not be read: ' + e.message };
      }
    }
    this.applyAttention(); // piece 2/10: after each terminal-rows update
    // Host list can change between polls (agent added/removed): re-sync the streams.
    if (this.open) this.startEvents();
    this.render();
    return this.rows;
  }

  renderButton() {
    const row = this.rows.find((r) => r.id === this.getSelectedId());
    this.btn.textContent = (this.buttonLabel || (row ? fullTitle(row.title) : 'Chats')) + ' ▾';
    const roots = this.getRoots();
    this.btn.title = roots.length
      ? 'Switch chat. Accessible repos (roots[0] is primary):\n' + roots.join('\n')
      : 'Switch chat';
  }

  // One dropdown row. `fmt.context` is the reserved slot for a later context-token figure
  // (plugin chats do not report one yet) -- render it here when sessions-view.js starts
  // returning a value.
  renderRow(fmt, selected, row) {
    const roleDuty = roleDutyText(this.getProfessions(), row || {});
    const roleHtml = roleDuty ? `<div class="chat-switcher-role">${escapeHtml(roleDuty)}</div>` : '';
    const contextHtml = fmt.context ? `<span class="chat-switcher-context">${escapeHtml(fmt.context)}</span>` : '';
    return `<div class="chat-switcher-row${selected ? ' selected' : ''}" role="option" data-id="${escapeHtml(fmt.id)}" aria-selected="${selected}">
      <div class="chat-switcher-main" title="${escapeHtml(fmt.fullTitle)}">
        <div class="chat-switcher-title">${escapeHtml(fmt.title)}</div>
        ${roleHtml}
        <div class="chat-switcher-meta">
          <span>${escapeHtml(fmt.provider)}</span>
          <span class="chat-switcher-status${fmt.busy ? ' busy' : ''}">${escapeHtml(fmt.status)}</span>
          <span>${escapeHtml(fmt.timer)}</span>
          <span>${escapeHtml(fmt.turns)}</span>${contextHtml}
        </div>
      </div>
      <button type="button" class="secondary chat-switcher-archive" title="Archive this chat (kept, never deleted)" aria-label="Archive this chat">Archive</button>
      <button type="button" class="secondary chat-switcher-close" title="Close this chat" aria-label="Close this chat">×</button>
    </div>`;
  }

  // A terminal session row: display only (no select, no close) until a handoff exists.
  // `showHost` gates the host badge: pointless when every row shares one host. `newlyWaiting` (piece 2/10): a row that just became waiting also flashes amber.
  renderTerminalRow(fmt, newlyWaiting, showHost, jumped) {
    const ctx = fmt.context ? `<span class="chat-switcher-context">${escapeHtml(fmt.context)}</span>` : '';
    const step = fmt.step ? `<div class="chat-switcher-step">${escapeHtml(fmt.step)}</div>` : '';
    const badge = (showHost && fmt.host)
      ? `<span class="terminal-row-host-badge">${escapeHtml(fmt.host)}</span>`
      : '';
    // Piece 2/10: a waiting row is steady-amber (.waiting); a row that newly became
    // waiting additionally flashes amber (.waiting-flash) for 10s via chat.css.
    const trowCls = 'chat-switcher-trow'
      + (fmt.waiting ? ' waiting' : '')
      + (fmt.waiting && newlyWaiting ? ' waiting-flash' : '')
      + (jumped ? ' jumped' : '');
    return `<div class="${trowCls}" title="${escapeHtml(fmt.fullTitle)}">
      <div class="chat-switcher-title">${escapeHtml(fmt.title)}${badge}</div>
      <div class="chat-switcher-meta">
        <span class="chat-switcher-status${fmt.busy ? ' busy' : ''}${fmt.waiting ? ' waiting' : ''}">${escapeHtml(fmt.status)}</span>
        <span>${escapeHtml(fmt.timer)}</span>${ctx}
      </div>${step}
    </div>`;
  }

  renderTerminalSection(now) {
    const t = this.terminal;
    if (!t.enabled) return '';
    const rows = orderTerminalSessions(t.rows);
    // Host badge + All/each-host filter only make sense with more than one host.
    const hosts = hostsOf(rows);
    const multiHost = hosts.length > 1;
    // A stale filter (e.g. its host vanished from the list) would empty the rows; clamp.
    let selectedHost = multiHost ? this.hostFilter : '';
    if (selectedHost && !hosts.includes(selectedHost)) selectedHost = '';
    let body;
    // What is on screen, in order (host filter, then the text filter): Ctrl+1..9 counts these.
    const displayed = (t.reachable && t.rows.length) ? filterRows(filterByHost(rows, selectedHost), this.filterQuery) : [];
    this.displayedTerminalRows = displayed;
    if (!t.reachable) body = '<div class="chat-switcher-empty">Session agent unreachable</div>';
    else if (!t.rows.length) body = `<div class="chat-switcher-empty">${escapeHtml(emptyLabel(t.hosts))}</div>`;
    else if (!displayed.length) body = '<div class="chat-switcher-empty">No sessions match</div>';
    else body = displayed.map((r) => {
      // Piece 2/10: match this row against the newly-waiting keys from the last
      // attention step (key rule mirrors attention-view.js keyOf: host/id when a host
      // is present, else the id) to add the amber-flash class.
      const key = r.host ? (r.host || '') + '/' + r.id : r.id;
      const newly = (r.status === 'waiting') && this.attentionNewlyWaiting.has(key);
      return this.renderTerminalRow(formatTerminalRow(r, now), newly, multiHost, key === this.jumpedKey);
    }).join('');
    let filterHtml = '';
    if (multiHost) {
      const options = [''].concat(hosts);
      filterHtml = '<div class="chat-switcher-host-filter">'
        + options.map((h) => {
            const active = (selectedHost || '') === (h || '');
            return `<button type="button" class="secondary chat-switcher-host-filter-btn${active ? ' active' : ''}" data-host-filter="${escapeHtml(h || '')}">${h ? escapeHtml(h) : 'All'}</button>`;
          }).join('')
        + '</div>';
    }
    const skippedText = skippedLabel(t.skipped);
    const skippedLine = skippedText
      ? `<div class="chat-switcher-empty">Some hosts were skipped: ${escapeHtml(skippedText)}</div>`
      : '';
    return `<div class="chat-switcher-group">Terminal sessions · read-only</div>${filterHtml}${body}${skippedLine}`;
  }

  // The chime setting row at the foot of the switcher menu.
  renderChimeSetting() {
    return `<label class="chat-chime-setting"><input type="checkbox" class="chat-chime-input"${this.chimeEnabled ? ' checked' : ''}> Chime when another chat needs me</label>`;
  }

  // Keys of the chat panes on screen: the panes multi-chat.js mounts, or just the active chat when multi-chat.js is not loaded. chat.js must not import
  // multi-chat.js statically (that module's browser adapter sets window.__CHAT_MULTI_PANES__ and imports this file), so it is loaded on demand, and only
  // when the flag shows it is already running: the import then returns the same module instance.
  async onScreenKeys() {
    const active = this.getSelectedId();
    const fallback = active ? [active] : [];
    try {
      if (typeof window === 'undefined' || !window.__CHAT_MULTI_PANES__) return fallback;
      let raw = null;
      try { raw = window.localStorage.getItem(LAYOUT_KEY); } catch (e) { raw = null; }
      if (raw == null) return fallback;
      const mc = await import('./multi-chat.js');
      return [...mc.mountedSet(mc.deserialize(raw), active)];
    } catch (e) {
      return fallback;
    }
  }

  ensureAudio() {
    try {
      if (this.audioCtx) {
        if (this.audioCtx.state === 'suspended') this.audioCtx.resume();
        return this.audioCtx;
      }
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return null;
      this.audioCtx = new Ctx();
      return this.audioCtx;
    } catch (e) {
      return null;
    }
  }

  // One short beep (880 Hz, about 200 ms); no audio file. Silent when audio is unavailable or blocked.
  beep() {
    try {
      const ctx = this.ensureAudio();
      if (!ctx) return;
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.value = 880;
      gain.gain.value = 0.08;
      osc.connect(gain);
      gain.connect(ctx.destination);
      osc.start();
      osc.stop(ctx.currentTime + 0.2);
    } catch (e) { /* never let a chime break the switcher */ }
  }

  async maybeChime(newlyWaiting) {
    try {
      if (!this.chimeEnabled) return;
      const keys = await this.onScreenKeys();
      if (shouldChime(newlyWaiting, keys, this.chimeEnabled)) this.beep();
    } catch (e) { /* attention must never break the switcher */ }
  }

  onMenuChange(e) {
    const box = e.target.closest ? e.target.closest('.chat-chime-input') : null;
    if (!box) return;
    this.chimeEnabled = !!box.checked;
    writeChimeSetting(this.chimeEnabled);
    if (this.chimeEnabled) this.ensureAudio(); // the change event is the user gesture that lets audio start
  }

  render() {
    this.renderButton();
    const now = Date.now();
    const selectedId = this.getSelectedId();
    const chats = filterChats(this.rows, this.filterQuery);
    const chatsEmpty = this.rows.length && !chats.length
      ? '<div class="chat-switcher-empty">No chats match</div>' : '';
    this.list.innerHTML = `<div class="chat-switcher-new" role="option">+ New chat</div>`
      + chats.map((r) => this.renderRow(formatRow(r, now), r.id === selectedId, r)).join('') + chatsEmpty
      + this.renderArchiveSection(now)
      + this.renderTerminalSection(now)
      + this.renderChimeSetting();
  }

  // The Archived chats section: a note line for the last archive or restore answer, the toggle, and (open) one row per archived chat with an Open button.
  renderArchiveSection(now) {
    const note = this.archiveNote
      ? `<div class="chat-switcher-note${this.archiveNote.ok ? '' : ' error'}" role="status">${escapeHtml(this.archiveNote.message)}</div>` : '';
    const rows = !this.archivedOpen ? '' : (this.archivedRows.length
      ? this.archivedRows.map((r) => {
        const f = formatArchivedRow(r, now);
        return `<div class="chat-switcher-arow" title="${escapeHtml(f.title)}"><div class="chat-switcher-title">${escapeHtml(f.title)}</div><div class="chat-switcher-meta"><span>${escapeHtml(f.when)}</span></div><button type="button" class="secondary chat-switcher-restore" data-id="${escapeHtml(f.id)}">Open</button></div>`;
      }).join('')
      : '<div class="chat-switcher-empty">No archived chats</div>');
    return note + `<button type="button" class="secondary chat-switcher-archived-toggle" aria-expanded="${this.archivedOpen}">${escapeHtml(archivedHeading(this.archivedOpen, this.archivedRows))}</button>` + rows;
  }

  // Archive one chat through the plugin's route (the move is done there, nothing is deleted) and show the answer on the screen.
  async archiveChat(id) {
    const row = this.rows.find((r) => r.id === id);
    const block = archiveBlock(row, this.getSelectedId());
    if (block) { this.archiveNote = { ok: false, message: block }; this.render(); return; }
    let status = 0;
    let body = null;
    try {
      const resp = await fetch(`api/chat/sessions/${encodeURIComponent(id)}/archive`, { method: 'POST' });
      status = resp.status;
      body = await resp.json().catch(() => null);
    } catch (e) { /* no answer at all: archiveOutcome words it */ }
    this.archiveNote = archiveOutcome(status, body);
    await this.refresh();
    this.render();
  }

  // Restore one archived chat through the plugin's route (the file moves back, nothing is deleted or overwritten) and, when it worked,
  // open it as the chat on screen; a refusal shows the server's reason and the chat stays archived.
  async restoreChat(id) {
    let status = 0;
    let body = null;
    try {
      const resp = await fetch(`api/chat/sessions/${encodeURIComponent(id)}/restore`, { method: 'POST' });
      status = resp.status;
      body = await resp.json().catch(() => null);
    } catch (e) { /* no answer at all: restoreOutcome words it */ }
    this.archiveNote = restoreOutcome(status, body);
    await this.refresh();
    if (this.archiveNote.ok) {
      this.setOpen(false);
      await this.onSelect(id);
      await this.refresh();
    }
    this.render();
  }

  // Ctrl+1..Ctrl+9 while the switcher is open: jump to the nth DISPLAYED terminal row. Terminal
  // rows are read-only (no hand-off exists yet), so "select" means highlight the row and scroll it
  // into view. Nothing else is touched, and the key is left alone (no preventDefault) unless a
  // row was actually found.
  onJumpKey(e) {
    try {
      if (!this.open || !e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
      if (typeof e.key !== 'string' || !/^[1-9]$/.test(e.key)) return;
      const key = jumpTarget(this.displayedTerminalRows, Number(e.key));
      if (key === null) return;
      e.preventDefault();
      this.jumpedKey = key;
      this.render();
      const el = this.list.querySelector('.chat-switcher-trow.jumped');
      if (el && typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'nearest' });
    } catch (err) { /* a shortcut must never break the switcher */ }
  }

  async onMenuClick(e) {
    e.stopPropagation();
    // Host filter (terminal section): pick All / one host and re-render only.
    const hostFilterBtn = e.target.closest('.chat-switcher-host-filter-btn');
    if (hostFilterBtn) {
      this.hostFilter = hostFilterBtn.dataset.hostFilter || '';
      this.render();
      return;
    }
    if (e.target.closest('.chat-switcher-archived-toggle')) {
      this.archivedOpen = !this.archivedOpen;
      this.archiveNote = null;
      await this.refresh();
      this.render();
      return;
    }
    const restoreBtn = e.target.closest('.chat-switcher-restore');
    if (restoreBtn) {
      await this.restoreChat(restoreBtn.dataset.id);
      return;
    }
    const archiveBtn = e.target.closest('.chat-switcher-archive');
    if (archiveBtn) {
      const arow = archiveBtn.closest('.chat-switcher-row');
      if (arow) await this.archiveChat(arow.dataset.id);
      return;
    }
    if (e.target.closest('.chat-switcher-new')) {
      this.setOpen(false);
      await this.onNew();
      await this.refresh();
      return;
    }
    const row = e.target.closest('.chat-switcher-row');
    if (!row) return;
    const id = row.dataset.id;
    if (e.target.closest('.chat-switcher-close')) {
      await this.onClose(id);
      await this.refresh();
      return;
    }
    this.setOpen(false);
    await this.onSelect(id);
    await this.refresh();
  }
}

function mountChat() {
  if (window.__CHAT_MULTI_PANES__) return;
  // #chat-panel (in templates/chat.html) is the sole id-based contract between
  // this file and the template; every other selector here is class-based.
  const root = document.getElementById('chat-panel');
  if (!root) {
    const msg = 'Chat failed to mount: #chat-panel not found in the template';
    console.error(msg);
    const err = document.createElement('div');
    err.className = 'chat-mount-error';
    err.textContent = msg;
    // Minimal inline styling so the message is readable even if chat.css never loads.
    err.style.cssText =
      'padding:16px 24px;margin:24px auto;max-width:480px;' +
      'border:2px solid #c00;border-radius:6px;background:#fff0f0;' +
      'color:#900;font:14px/1.5 system-ui,sans-serif;text-align:center;';
    document.body.appendChild(err);
    return;
  }
  let switcher = null;
  const pane = new ChatPane(root, { onSessionChange: () => { if (switcher) switcher.refresh(); } });
  switcher = new SessionSwitcher(pane.switcherSlot, {
    getProfessions: () => pane.professionList,
    getSelectedId: () => pane.sessionId,
    getRoots: () => (pane.session && Array.isArray(pane.session.roots) ? pane.session.roots : []),
    onSelect: (id) => (id === pane.sessionId ? true : pane.loadSession(id)),
    onNew: () => pane.startNew(),
    onClose: async (id) => {
      if (id === pane.sessionId && pane.isSending) {
        showToast('Wait for the current reply to finish before closing this chat.', 'info');
        return;
      }
      try {
        const resp = await fetch(`api/chat/${encodeURIComponent(id)}/close`, { method: 'POST' });
        if (!resp.ok) {
          const body = await resp.json().catch(() => ({}));
          throw new Error(body.description || `HTTP ${resp.status}`);
        }
      } catch (e) {
        showToast('Could not close that chat: ' + e.message);
        return;
      }
      if (id !== pane.sessionId) return;
      const rows = await switcher.refresh(); // already excludes the closed chat
      const next = nextSelectionAfterClose(rows, id);
      if (next) await pane.loadSession(next); else await pane.startNew();
    },
  });
  pane.load().then(() => switcher.refresh());

  // The host dashboard's sendTextToChat() (core-ui.js) POSTs directly to our own
  // api/chat/inject, then postMessages this page's iframe rather than calling into it --
  // separate documents/origins, so a postMessage listener is the only way back. No origin
  // check: the host serves us through its own same-origin proxy path, and the payload
  // carries no sensitive data, just "go re-fetch your own current session." Skipped while
  // a reply is streaming: replacing the session mid-stream would orphan the stream.
  window.addEventListener('message', (e) => {
    if (e.data && e.data.type === 'agent-manager-chat-refresh' && !pane.isSending) {
      pane.load();
    }
  });
}

if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mountChat);
else mountChat();

export { ChatPane, SessionSwitcher, showToast };

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { chatSegmentsWithStamps };
}
