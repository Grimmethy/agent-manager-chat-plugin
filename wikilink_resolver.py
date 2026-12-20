"""The context panel's resolver: asks the wikilink command what a slug is, as the reader one chat serves.

context_panel takes the resolver as an injected callable; resolver_for_chat(access) builds it. This module parses no link and reads no
page: trust levels, titles and page text are wikilink's answers. profession_context.py calls it on a chat turn.

Where the command and the pages are is read from a TOML file outside the repo (default ~/.config/agent-manager-chat/wikilink.toml,
or the file named by CHAT_WIKILINK_CONFIG):

    [wikilink]
    command = "<the wikilink program>"
    registry = "<the saved slug registry>"

    [wikilink.roots]
    skill = "<folder of the skill pages>"
    ff = "<...>"
    mem = "<...>"
    doc = "<...>"
    vault = "<...>"

A posted link may be of any kind, and a kind with no folder cannot be read, so every kind of wikilink's needs its folder here.

It is read on each call, so a corrected file or a returned command is picked up by the next refresh.
"""
import datetime
import json
import os
import subprocess
import tomllib

from context_panel import Closed, ResolverUnavailable

CONFIG_PATH = "~/.config/agent-manager-chat/wikilink.toml"
CONFIG_ENV = "CHAT_WIKILINK_CONFIG"
# wikilink's slug kinds. Each needs a --root, or links of that kind cannot be read.
KINDS = ("skill", "ff", "mem", "doc", "vault")
# A chat's access -> what wikilink calls that reader.
READERS = {"open": "none", "invited": "invited", "owner": "owner"}
# (config file, slug kind) -> when asking first failed; removed when asking works again. In memory: a restart starts it afresh.
_down_since = {}


def load_config(path):
    """(command, registry, {kind: folder}) from the file. Raises ValueError saying what is wrong."""
    try:
        with open(path, "rb") as f:
            data = tomllib.load(f)
    except (OSError, ValueError) as exc:
        raise ValueError("the config file cannot be read (%s)" % exc.__class__.__name__) from None
    section = data.get("wikilink")
    section = section if isinstance(section, dict) else {}
    command, registry, roots = section.get("command"), section.get("registry"), section.get("roots")
    for name, value in (("command", command), ("registry", registry)):
        if not isinstance(value, str) or not value:
            raise ValueError("the config file has no %s" % name)
    if not isinstance(roots, dict) or not roots or not all(isinstance(v, str) and v for v in roots.values()):
        raise ValueError("the config file has no roots")
    missing = [kind for kind in KINDS if kind not in roots]
    if missing:
        raise ValueError("the config file has no folder for: %s" % ", ".join(missing))
    return (os.path.expanduser(command), os.path.expanduser(registry), {k: os.path.expanduser(v) for k, v in roots.items()})


def _ask(path, reader, slug, texts=None):
    """Closed, a title, or None (nothing to read). With texts (a dict) the page's text is asked for too and put in texts[slug]. Raises ValueError or OSError when the command could not answer."""
    command, registry, roots = load_config(path)
    args = [command, "--registry", registry]
    for kind, folder in roots.items():
        args += ["--root", "%s=%s" % (kind, folder)]
    # --no-text unless a caller wants the text: the panel never shows page text, so none is ever handed to it
    if texts is None:
        args.append("--no-text")
    done = subprocess.run(args + ["--reader", reader, "resolve", slug], capture_output=True, encoding="utf-8")
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise ValueError("exit %d and no readable answer" % done.returncode) from None
    answer = answer if isinstance(answer, dict) else {}
    if done.returncode == 1 and answer.get("ok") is False:
        return None
    if done.returncode != 0:
        raise ValueError("exit %d %s" % (done.returncode, answer.get("error", "")))
    title, restricted = answer.get("title"), answer.get("restricted")
    if answer.get("ok") is not True or not isinstance(title, str) or not isinstance(restricted, bool):
        raise ValueError("the answer has no title or no restricted flag")
    if restricted:
        return Closed("%s (closed)" % title)  # a closed page's text is never kept
    if texts is not None:
        if not isinstance(answer.get("text"), str):
            raise ValueError("the answer has no text")
        texts[slug] = answer["text"]
    return title


def resolver_for_chat(access, config_path=None, texts=None):
    """The resolver for a chat whose access is 'open', 'invited' or 'owner'. Any other value is a ValueError: no reader is guessed."""
    if access not in READERS:
        raise ValueError("unknown chat access: %r" % (access,))
    reader = READERS[access]

    def resolve(slug):
        path = os.path.expanduser(config_path or os.environ.get(CONFIG_ENV) or CONFIG_PATH)
        key = (path, slug.split("/", 1)[0])
        try:
            answer = _ask(path, reader, slug, texts)
        except (OSError, ValueError) as exc:
            since = _down_since.setdefault(key, datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
            raise ResolverUnavailable(str(exc), since) from exc
        _down_since.pop(key, None)
        return answer

    return resolve
