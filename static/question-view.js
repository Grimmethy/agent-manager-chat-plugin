// Questions a chat sends up the chain (question_link.py): the words the pane shows and the one event stream the page listens to.
// static/chat.js does the DOM and the requests.

const HOLDERS = { 'dev-manager': 'your manager', ceo: 'the CEO', owner: 'you' };

export function holderName(holder) {
  return HOLDERS[holder] || (holder ? 'the ' + holder : 'your manager');
}

function clock(iso) {
  const m = String(iso || '').match(/T(\d{2}:\d{2})/);
  return m ? ' since ' + m[1] + ' UTC' : '';
}

// One line per question that is not yet in the chat: { localId, title, text, detail, bad, retry }.
export function questionRows(questions) {
  return (Array.isArray(questions) ? questions : []).filter((q) => q && q.state !== 'delivered').map((q) => {
    const row = { localId: q.localId, title: '', text: q.text || '', detail: '', bad: false, retry: false };
    if (q.state === 'sending') row.title = 'Sending your question';
    else if (q.state === 'not_sent') {
      row.title = 'Question not sent';
      row.detail = q.error || '';
      row.bad = true;
      row.retry = true;
    } else if (q.state === 'answered') {
      row.title = q.error ? 'Answer received, not yet in the chat' : 'Answer received, waiting for this chat';
      row.detail = q.error || '';
      row.bad = !!q.error;
    } else {
      row.title = 'Waiting on ' + holderName(q.holder) + clock(q.since);
      if (q.holder === 'owner') row.detail = 'Answer it on the Waiting questions page.';
    }
    return row;
  });
}

// The heading and body of the transcript row an answer arrived as.
export function answerRow(turn) {
  const a = (turn && turn.answer) || null;
  if (!a) return null;
  return { label: 'Answer from ' + a.who, question: a.question || '', text: a.text || '' };
}

// The heading of an assistant row: the automatic reply to an arriving answer says it ran read-only (it never writes, whatever Edits says).
export function replyRole(turn, base) {
  return turn && turn.autoReadOnly === true ? base + ' \u00b7 automatic reply, ran read-only' : base;
}

// One toAnswer item as the words a row shows: sender, text (unescaped), age, and the page it links to.
// Pure: `now` (ms since epoch) is passed in; the function never reads the clock and never throws.
export function answerWords(item, now) {
  const a = item && typeof item === 'object' ? item : {};
  const sender = typeof a.who === 'string' ? (HOLDERS[a.who] || a.who) : '';
  const text = typeof a.text === 'string' ? a.text : '';
  const then = typeof a.iso === 'string' ? Date.parse(a.iso) : NaN;
  const ms = Number(now) - then;
  let age = '';
  if (Number.isFinite(then) && Number.isFinite(ms)) {
    const mins = Math.max(0, Math.floor(ms / 60000));
    if (mins < 1) age = 'just now';
    else if (mins < 60) age = mins + ' min ago';
    else if (mins < 1440) age = Math.floor(mins / 60) + ' h ago';
    else age = Math.floor(mins / 1440) + ' d ago';
  }
  return { sender, text, age, href: '/api/questions/page' };
}

// The words of a held question row: sender, text and age (as answerWords), the button labels and the field placeholder.
// Pure: `now` is passed in; the function never reads the clock and never throws.
export function heldRowWords(item, now) {
  const words = answerWords(item, now);
  return {
    sender: words.sender,
    text: words.text,
    age: words.age,
    open: 'Open',
    answer: 'Answer as developer',
    passUp: 'Pass up',
    placeholder: 'Type your answer for the developer',
  };
}

// The line under a held row after a refused answer: the reason when there is one, otherwise a fixed wording that says the typed text is kept.
// `status` is accepted to match the contract; it is not branched on.
export function refusalWords(status, reason) {
  return typeof reason === 'string' && reason !== '' ? reason : 'Not sent. Your text is kept.';
}

// One event stream for the whole page, open only while some pane waits for something: a browser allows few connections to one host.
// A pane is told to refresh when its chat is named, and once each time the stream (re)connects, so nothing is missed.
export function createQuestionWatcher(openSource) {
  const panes = new Set();
  let source = null;
  let fresh = false;
  function close() {
    if (source) source.close();
    source = null;
  }
  function unwatch(pane) {
    panes.delete(pane);
    if (!panes.size) close();
  }
  function onMessage(event) {
    let chats = [];
    try { chats = JSON.parse(event.data).chats || []; } catch (e) { return; }
    const all = fresh;
    fresh = false;
    for (const pane of [...panes]) {
      if (pane.root && pane.root.isConnected === false) unwatch(pane);
      else if (all || chats.includes(pane.sessionId)) pane.refreshQuestions();
    }
  }
  function watch(pane) {
    panes.add(pane);
    if (source) return;
    source = openSource();
    if (!source) return;
    fresh = true;
    source.onopen = () => { fresh = true; };
    source.onmessage = onMessage;
  }
  return { watch, unwatch };
}
