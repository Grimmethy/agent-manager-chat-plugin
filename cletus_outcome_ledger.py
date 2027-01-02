'''Append-only ledger of what Cletus did with each member request: one JSON line per request.

Each line holds message_id, timestamp (UTC ISO 8601), outcome and reason only. record_outcome takes no message
text, and nothing here writes it. The ledger path is outcome_ledger_path from the Discord settings.
'''
import datetime
import json
import logging
import os

import cletus_discord_config as cdc

log = logging.getLogger('cletus_outcome_ledger')


def record_outcome(message_id, outcome, reason):
    '''Append one record for this request. On a write failure, log at ERROR and set the status to error; never raise.'''
    record = {
        'message_id': message_id,
        'timestamp': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'outcome': outcome,
        'reason': reason,
    }
    try:
        path = cdc.load()['outcome_ledger_path']
        line = json.dumps(record, ensure_ascii=False)
        os.makedirs(os.path.dirname(path) or '.', exist_ok=True)
        with open(path, 'a', encoding='utf-8') as f:
            f.write(line + '\n')
    except Exception as exc:
        log.error('outcome ledger write failed for message %s (%s)', message_id, type(exc).__name__)
        cdc.set_status('error', f'the outcome ledger could not be written ({type(exc).__name__})')
