#!/usr/bin/env python3
"""Auto Leech (/us -> Leech -> Auto Leech), like the Go bot: a link or a file sent with no command
is leeched as "/leech <link> <the user's Auto Flags>". Only the messages of a user who turned it on."""
from copy import copy
from os.path import splitext
from re import fullmatch
from urllib.parse import urlparse

from pyrogram import filters
from pyrogram.handlers import MessageHandler

from bot import bot, user_data, LOGGER
from bot.helper.telegram_helper.bot_commands import BotCommands
from bot.helper.telegram_helper.filters import CustomFilters
from bot.helper.telegram_helper.message_utils import sendMessage
from bot.modules.mirror_leech import _mirror_leech
from bot.modules.ytdlp import _ytdl

# sites of video pages (not files): a link of them goes to /ytdl
YTDL_SITES = (
    "youtube.com", "youtu.be", "instagram.com", "tiktok.com", "twitter.com", "x.com",
    "facebook.com", "fb.watch", "vimeo.com", "dailymotion.com", "reddit.com", "twitch.tv",
    "soundcloud.com", "pinterest.com", "bilibili.com", "rumble.com", "threads.net", "snapchat.com",
)
# of the Auto Flags, the ones /ytdl has too
YTDL_BOOL = ("-z", "-zip")
YTDL_VALUE = ("-ss", "-screenshots", "-t", "-thumb", "-up", "-upload", "-ud", "-dump")


def is_auto_link(word):
    return word.startswith(("http://", "https://", "magnet:"))


def is_ytdl_site(link):
    try:
        url = urlparse(link)
    except ValueError:
        return False
    if url.scheme not in ("http", "https"):
        return False
    host = (url.hostname or "").lower().removeprefix("www.")
    return any(host == site or host.endswith("." + site) for site in YTDL_SITES)


def message_flags(text):
    """The message without its links, if it is flags ("-e", "-z -ss 3"), else ""."""
    rest = [w for w in text.split() if not is_auto_link(w)]
    if not rest or not rest[0].startswith("-") or len(rest[0]) < 2:
        return ""
    return " ".join(rest)


def ytdl_flags(flags):
    toks, out, i = flags.split(), [], 0
    while i < len(toks):
        if toks[i] in YTDL_BOOL:
            out.append(toks[i])
        elif toks[i] in YTDL_VALUE and i + 1 < len(toks):
            out += [toks[i], toks[i + 1]]
            i += 1
        i += 1
    return " ".join(out)


def has_file_ext(name):
    """The name ends with an extension (".mkv", ".srt"), not "Vol. 1.5" or "Mr. X"."""
    ext = splitext(name)[1].removeprefix(".")
    if not 2 <= len(ext) <= 4 or len(name) < len(ext) + 2 or name[-len(ext) - 2] == " ":
        return False
    return bool(fullmatch(r"[A-Za-z0-9]+", ext)) and any(c.isalpha() for c in ext)


def caption_name(caption, file_name):
    """The first line of the caption as a file name, with the file's extension if it has none."""
    line = (caption or "").strip().split("\n", 1)[0]
    line = " ".join("".join(c for c in line if c not in '/\\:*?"<>|').split())[:200]
    if not line:
        return ""
    ext = splitext(file_name or "")[1]
    if ext and not has_file_ext(line):
        line += ext
    return line


def build_commands(text, flags, is_file, cap_name=False, file_name=""):
    """The commands of one message: [(kind, "/cmd ..."), ...], kind is "leech" or "ytdl"."""
    flags = (flags or "").strip()
    msg_flags = message_flags(text)
    if msg_flags:  # flags written in the message itself ("link -e", a file with caption "-z")
        flags = f"{flags} {msg_flags}".strip()
    leech, ytdl = f"/{BotCommands.LeechCommand[0]}", f"/{BotCommands.YtdlLeechCommand[0]}"
    if is_file:
        cmd = f"{leech} {flags}".strip()
        if cap_name and not msg_flags and (name := caption_name(text, file_name)):
            cmd += f" -n {name}"
        return [("leech", cmd)]
    cmds = []
    for word in text.split():
        if is_ytdl_site(word):
            cmds.append(("ytdl", f"{ytdl} {word} {ytdl_flags(flags)}".strip()))
        elif is_auto_link(word):
            cmds.append(("leech", f"{leech} {word} {flags}".strip()))
    return cmds


async def _waits_for_input(client, message):
    """A settings page (or another dialog) is waiting for this message: it is not ours."""
    for handler in list(client.dispatcher.groups.get(-1, [])):
        try:
            if isinstance(handler, MessageHandler) and await handler.check(client, message):
                return True
        except Exception:
            continue
    return False


def _run(client, kind, msg):
    if kind == "ytdl":
        _ytdl(client, msg, isLeech=True)
    else:
        _mirror_leech(client, msg, isLeech=True)


async def auto_leech(client, message):
    user = message.from_user
    if not user or user.is_bot or message.via_bot:
        return
    user_dict = user_data.get(user.id, {})
    if not user_dict.get("auto_leech"):
        return
    text = message.text or message.caption or ""
    if text.startswith("/"):
        return
    file_ = getattr(message, message.media.value, None) if message.media else None
    is_file = file_ is not None and not message.photo
    cmds = build_commands(
        text,
        user_dict.get("auto_flags", ""),
        is_file,
        bool(user_dict.get("auto_cap_name")),
        getattr(file_, "file_name", "") or ("video.mp4" if message.video else ""),
    )
    if not cmds or await _waits_for_input(client, message):
        return
    LOGGER.info(f"Auto Leech of {user.id}: {len(cmds)} task(s)")
    for index, (kind, cmd) in enumerate(cmds):
        if index == 0:
            # the user's own message is the command; a file is its own "reply"
            msg = copy(message)
            msg.text = cmd
            msg.reply_to_message = message if is_file else None
        else:
            # every other link gets its own message (a task is known by its message id)
            sent = await sendMessage(message, cmd)
            if isinstance(sent, str):
                continue
            msg = await client.get_messages(chat_id=message.chat.id, message_ids=sent.id)
            msg.from_user = user
            msg.reply_to_message = None
        _run(client, kind, msg)


bot.add_handler(
    MessageHandler(
        auto_leech,
        filters=(filters.text | filters.document | filters.video | filters.audio)
        & filters.incoming
        & CustomFilters.authorized
        & ~CustomFilters.blacklisted,
    ),
    group=-2,  # before the dialogs that wait for a message (group -1): they are checked first
)
