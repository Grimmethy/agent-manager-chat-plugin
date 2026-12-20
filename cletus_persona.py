'''Who Cletus is when he answers in Discord: the Conversational profile (profiles/conversational.json).

The profile file says what the profession is; what Cletus may do stays in code. It is read on every message, so an edit
counts at once. When it cannot be used he answers nothing new and the dashboard says why. Property Forager Cletus has its
own profile and does not come here.
'''
import logging
import os

import cletus_profiles

log = logging.getLogger('cletus_persona')

PROFILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'profiles', 'conversational.json')

# The profile is written for a chat on the dashboard; this says what its words mean in Discord.
IN_DISCORD = ('Here you are Cletus, talking in Discord. Where the text above says to ask for a consult, pass the request to your '
              'handler as described here; you never claim you did it yourself.')


def load(path=PROFILE):
    '''The persona text, or None when the profile cannot be used.'''
    profile, why = cletus_profiles.load_profile(path)
    if why:
        log.error('Cletus cannot use the Conversational profile: %s', why)
        return None
    try:
        text = cletus_profiles.resolve_persona(profile, os.path.dirname(path)).strip()
    except (OSError, UnicodeDecodeError):
        log.exception('Cletus cannot read the Conversational persona')
        return None
    return f'{text}\n\n{IN_DISCORD}' if text else None
