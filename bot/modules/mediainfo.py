#!/usr/bin/env python3
from aiohttp import ClientSession
from html import escape
from re import search as re_search, sub as re_sub
from shlex import split as ssplit
from aiofiles import open as aiopen
from aiofiles.os import remove as aioremove, path as aiopath, mkdir
from os import path as ospath, getcwd

from pyrogram.handlers import MessageHandler
from pyrogram.filters import command

from bot import LOGGER, bot, config_dict
from bot.helper.telegram_helper.filters import CustomFilters
from bot.helper.telegram_helper.bot_commands import BotCommands
from bot.helper.telegram_helper.message_utils import editMessage, sendMessage
from bot.helper.ext_utils.bot_utils import cmd_exec
from bot.helper.ext_utils.telegraph_helper import telegraph


async def gen_mediainfo(message, link=None, media=None, mmsg=None):
    temp_send = await sendMessage(message, "<i>Generating MediaInfo...</i>")
    size = 0
    try:
        path = "Mediainfo/"
        if not await aiopath.isdir(path):
            await mkdir(path)
        if link:
            filename = re_search(".+/(.+)", link).group(1)
            des_path = ospath.join(path, filename)
            headers = {
                "user-agent": "Mozilla/5.0 (Linux; Android 12; 2201116PI) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/107.0.0.0 Mobile Safari/537.36"
            }
            async with ClientSession() as session:
                async with session.get(link, headers=headers) as response:
                    if response.status == 200:
                        size = response.content_length or 0
                    async with aiopen(des_path, "wb") as f:
                        async for chunk in response.content.iter_chunked(10000000):
                            await f.write(chunk)
                            break
        elif media:
            des_path = ospath.join(path, media.file_name)
            size = media.file_size or 0
            if media.file_size <= 50000000:
                await mmsg.download(ospath.join(getcwd(), des_path))
            else:
                async for chunk in bot.stream_media(media, limit=5):
                    async with aiopen(des_path, "ab") as f:
                        await f.write(chunk)
        stdout, _, _ = await cmd_exec(ssplit(f'mediainfo "{des_path}"'))
        tc = f"<h4>📌 {ospath.basename(des_path)}</h4><br><br>"
        if len(stdout) != 0:
            tc += parseinfo(stdout)
    except Exception as e:
        LOGGER.error(e)
        await editMessage(temp_send, f"MediaInfo Stopped due to {str(e)}")
    finally:
        await aioremove(des_path)
    link_id = (await telegraph.create_page(title="MediaInfo X", content=tc))["path"]
    link_line = f"\n\n➲ <b>Link :</b> https://graph.org/{link_id}"
    await temp_send.edit(
        mediainfo_message(
            ospath.basename(des_path), size, stdout, 4096 - len(link_line)
        )
        + link_line,
        disable_web_page_preview=False,
    )


section_dict = {"General": "🗒", "Video": "🎞", "Audio": "🔊", "Text": "🔠", "Menu": "🗃"}


def parseinfo(out):
    tc = ""
    trigger = False
    for line in out.split("\n"):
        for section, emoji in section_dict.items():
            if line.startswith(section):
                trigger = True
                if not line.startswith("General"):
                    tc += "</pre><br>"
                tc += f"<h4>{emoji} {line.replace('Text', 'Subtitle')}</h4>"
                break
        if trigger:
            tc += "<br><pre>"
            trigger = False
        else:
            tc += line + "\n"
    tc += "</pre><br>"
    return tc


def parse_mediainfo_text(out):
    secs = []
    for line in out.replace("\r", "").split("\n"):
        if not line.strip():
            continue
        if " : " not in line:
            if ":" not in line:
                secs.append((line.strip().split(" #")[0], {}))
            continue
        if not secs:
            continue
        key, value = line.split(" : ", 1)
        secs[-1][1].setdefault(key.strip(), value.strip())
    return secs


def mi_tree(rows):
    lines = []
    for i, (key, value) in enumerate(rows):
        if i == len(rows) - 1:
            mark = "<b>╰</b>"
        elif i == 0:
            mark = "<b>╭</b>"
        else:
            mark = "<b>┊</b>"
        lines.append(f"{mark} <b>{key} :</b> {value}")
    return "\n".join(lines)


def mi_bitrate(value):
    if not value:
        return ""
    value = value.replace("kb/s", "kbps").replace("Mb/s", "Mbps")
    parts = value.split()
    if len(parts) < 2:
        return value
    number = "".join(parts[:-1])
    if number.endswith(".0"):
        number = number[:-2]
    return f"{number} {parts[-1]}"


def mi_size(size):
    if size < 1024:
        return f"{size} B"
    index = -1
    while size >= 1024 and index < 4:
        size /= 1024
        index += 1
    return f"{size:.2f} {('KB', 'MB', 'GB', 'TB', 'PB')[index]}"


def mediainfo_message(file_name, size, out, limit=4096):
    def add(rows, key, value):
        if value and value.strip():
            rows.append((key, escape(value.strip())))

    def digits(value):
        return re_sub(r"\D+", "", value or "")

    file = [("Name", f"<code>{escape(file_name)}</code>")]
    if size and size > 0:
        add(file, "Size", mi_size(size))
    video, audio, subs = [], [], []
    secs = parse_mediainfo_text(out or "")
    for kind, kv in secs:
        if kind == "General":
            add(file, "Duration", kv.get("Duration"))
            add(file, "Format", kv.get("Format"))
        elif kind == "Video":
            if video:
                continue
            width, height = digits(kv.get("Width")), digits(kv.get("Height"))
            if width and height:
                add(video, "Resolution", f"{width}x{height}")
            add(video, "Codec", kv.get("Format"))
            if bit_depth := digits(kv.get("Bit depth")):
                add(video, "Bit Depth", f"{bit_depth}bit")
            add(video, "Chroma", kv.get("Chroma subsampling"))
            if hdr := kv.get("HDR format"):
                add(video, "HDR", "Dolby Vision" if "Dolby Vision" in hdr else "HDR10")
            if frame_rate := kv.get("Frame rate", "").split():
                add(video, "Frame Rate", f"{frame_rate[0]} fps")
            add(video, "Bitrate", mi_bitrate(kv.get("Bit rate")))
        elif kind == "Audio":
            audio.append(kv)
        elif kind == "Text":
            subs.append(kv)
    text = f"㊂ <b><u>MediaInfo :</u></b>\n\n<blockquote>{mi_tree(file)}</blockquote>"
    if video:
        text += f"\n<blockquote>{mi_tree(video)}</blockquote>"
    if not secs:
        return text
    tracks = []
    for i, kv in enumerate(audio, 1):
        rows = []
        add(rows, "Format", kv.get("Format"))
        channels = digits(kv.get("Channel(s)"))
        if channels and kv.get("Channel layout"):
            channels += f" ({kv['Channel layout']})"
        add(rows, "Channels", channels)
        add(rows, "Bitrate", mi_bitrate(kv.get("Bit rate")))
        add(rows, "Language", kv.get("Language"))
        add(rows, "Title", kv.get("Title"))
        tracks.append(f"⌬ <b>Audio {i}</b>\n{mi_tree(rows)}")
    for i, kv in enumerate(subs, 1):
        rows = []
        add(rows, "Format", kv.get("Format"))
        add(rows, "Language", kv.get("Language"))
        add(rows, "Title", kv.get("Title"))
        tracks.append(f"⌬ <b>Subtitle {i}</b>\n{mi_tree(rows)}")
    if not subs:
        tracks.append("⌬ <i>No embedded subtitles</i>")

    def build(shown):
        body = "\n\n".join(shown)
        if hidden := len(tracks) - len(shown):
            body += f"\n\n⌬ <i>+{hidden} more in the link</i>"
        return f"{text}\n<blockquote expandable>{body}</blockquote>"

    shown = list(tracks)
    while shown and len(build(shown)) > limit:
        shown.pop()
    return build(shown) if shown else text


async def mediainfo(_, message):
    rply = message.reply_to_message
    help_msg = "<b>By replying to media:</b>"
    help_msg += (
        f"\n<code>/{BotCommands.MediaInfoCommand[0]} or /{BotCommands.MediaInfoCommand[1]}"
        + " {media}"
        + "</code>"
    )
    help_msg += "\n\n<b>By reply/sending download link:</b>"
    help_msg += (
        f"\n<code>/{BotCommands.MediaInfoCommand[0]} or /{BotCommands.MediaInfoCommand[1]}"
        + " {link}"
        + "</code>"
    )
    if len(message.command) > 1 or rply and rply.text:
        link = rply.text if rply else message.command[1]
        return await gen_mediainfo(message, link)
    elif rply:
        if file := next(
            (
                i
                for i in [
                    rply.document,
                    rply.video,
                    rply.audio,
                    rply.voice,
                    rply.animation,
                    rply.video_note,
                ]
                if i is not None
            ),
            None,
        ):
            return await gen_mediainfo(message, None, file, rply)
        else:
            return await sendMessage(message, help_msg)
    else:
        return await sendMessage(message, help_msg)


bot.add_handler(
    MessageHandler(
        mediainfo,
        filters=command(BotCommands.MediaInfoCommand)
        & CustomFilters.authorized
        & ~CustomFilters.blacklisted,
    )
)
