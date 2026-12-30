'''Messages kept for a chat whose reply is running (POST /api/chat/<id>/message with "wait": true).

A kept message is stored on disk before the route answers 202, sent as the chat's next turn when the running turn ends,
and sent again after a restart. Stop cancels the waiting rows and does not send them. A kept message never answers a
permission or question card; the fixed NOTE below says so. Other chats do not use this route (they hand over).
'''
import json
import os
import sys
import threading
from pathlib import Path

import chat_quiet
import chat_sessions

NOTE = ('Written while your previous reply was still running, before its writer had seen it. '
        'It is not an answer or an approval to anything asked in that reply.')
WAITING, SENDING, SENT, FAILED, CANCELLED = 'waiting', 'sending', 'sent', 'failed', 'cancelled'
RESTART_NOTE = 'Written while the chat was waiting to restart; kept and sent now.'

_lock = threading.RLock()


def _file(storage_dir, chat_id):
    return Path(storage_dir) / 'waiting' / (str(chat_id) + '.json')


def _read(storage_dir, chat_id):
    try:
        rows = json.loads(_file(storage_dir, chat_id).read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return []
    return rows if isinstance(rows, list) else []


def _write(storage_dir, chat_id, rows):
    path = _file(storage_dir, chat_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(rows, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _set(storage_dir, chat_id, client_id, state, **extra):
    with _lock:
        rows = _read(storage_dir, chat_id)
        for row in rows:
            if row.get('clientId') == client_id:
                row['state'] = state
                row.update(extra)
        _write(storage_dir, chat_id, rows)


def keep(storage_dir, chat_id, client_id, text, for_restart=False):
    '''Stores the message as a waiting row before it returns. The same clientId gives the row already stored.'''
    with _lock:
        rows = _read(storage_dir, chat_id)
        for row in rows:
            if row.get('clientId') == client_id:
                return dict(row)
        row = {'clientId': client_id, 'text': text, 'state': WAITING, 'chat': str(chat_id)}
        if for_restart:
            row['forRestart'] = True
        rows.append(row)
        _write(storage_dir, chat_id, rows)
        return dict(row)


def _send(storage_dir, chat_id):
    '''Sends the oldest waiting row as the chat's next turn, if the chat is not busy. Keeps the row when the chat is busy.'''
    with _lock:
        rows = _read(storage_dir, chat_id)
        row = next((r for r in rows if r.get('state') == WAITING), None)
        if row is None or chat_sessions.is_busy(chat_id) or chat_quiet.held():
            return
        row['state'] = SENDING
        _write(storage_dir, chat_id, rows)
    client_id = row['clientId']
    try:
        for _event in chat_sessions.stream_message(storage_dir, chat_id, (RESTART_NOTE if row.get('forRestart') else NOTE) + '\n\n' + row['text'],
                                                   user_extra={'clientId': client_id}):
            pass
    except chat_sessions.ChatBusyError:
        _set(storage_dir, chat_id, client_id, WAITING)
        chat_quiet.check()  # the other turn may have ended while this row still said sending
        return
    except Exception as e:  # noqa: BLE001 -- the owner sees the failed row with its text
        print(f'[chat-waiting] {type(e).__name__}: {e}', file=sys.stderr, flush=True)
        _set(storage_dir, chat_id, client_id, FAILED, error=str(e))
        chat_quiet.check()
        return
    _set(storage_dir, chat_id, client_id, SENT)
    chat_quiet.check()  # the turn ended before the row was marked
    _send(storage_dir, chat_id)


def start_send(storage_dir, chat_id):
    threading.Thread(target=_send, args=(storage_dir, chat_id), daemon=True, name='chat-waiting-send').start()


def _on_turn_ended(storage_dir, chat_id):
    start_send(storage_dir, chat_id)


def cancel_for_chat(storage_dir, chat_id):
    '''Stop: waiting rows become cancelled with their text kept. Nothing is sent.'''
    with _lock:
        rows = _read(storage_dir, chat_id)
        cancelled = 0
        for row in rows:
            if row.get('state') == WAITING:
                row['state'] = CANCELLED
                cancelled += 1
        if cancelled:
            _write(storage_dir, chat_id, rows)
    return cancelled


def rows(storage_dir, chat_id):
    '''The rows the chat page shows: waiting, sending, failed and cancelled, as {clientId, text, state, error}. Writes nothing.'''
    shown = (WAITING, SENDING, FAILED, CANCELLED)
    with _lock:
        stored = _read(storage_dir, chat_id)
    return [{'clientId': r.get('clientId'), 'text': r.get('text') or '', 'state': r.get('state'),
             'error': r.get('error') or ''}
            for r in stored if r.get('state') in shown]


def sending(storage_dir):
    '''The chats with a kept message being sent now.'''
    folder = Path(storage_dir) / 'waiting'
    if not folder.is_dir():
        return set()
    return {p.stem for p in folder.glob('*.json') if any(r.get('state') == SENDING for r in _read(storage_dir, p.stem))}


def replay_on_start(storage_dir):
    '''Run once at startup: a sending row is sent again unless the transcript already holds its clientId; waiting rows are sent.'''
    folder = Path(storage_dir) / 'waiting'
    if not folder.is_dir():
        return
    for path in folder.glob('*.json'):
        chat_id = path.stem
        with _lock:
            rows = _read(storage_dir, chat_id)
            session = chat_sessions._read_session(storage_dir, chat_id)
            held = {r.get('clientId') for r in ((session or {}).get('transcript') or []) if r.get('role') == 'user'}
            changed = False
            for row in rows:
                if row.get('state') == SENDING:
                    row['state'] = SENT if row.get('clientId') in held else WAITING
                    changed = True
            if changed:
                _write(storage_dir, chat_id, rows)
        start_send(storage_dir, chat_id)


if _on_turn_ended not in chat_sessions.turn_listeners:
    chat_sessions.turn_listeners.append(_on_turn_ended)
