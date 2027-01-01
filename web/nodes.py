from anytree import NodeMixin
from re import findall as re_findall, split as re_split
from os import environ
from os.path import splitext
from html import escape

DOWNLOAD_DIR = environ.get("DOWNLOAD_DIR", "")
if len(DOWNLOAD_DIR) == 0:
    DOWNLOAD_DIR = "/usr/src/app/downloads/"
elif not DOWNLOAD_DIR.endswith("/"):
    DOWNLOAD_DIR += "/"


class TorNode(NodeMixin):
    def __init__(
        self,
        name,
        is_folder=False,
        is_file=False,
        parent=None,
        size=None,
        priority=None,
        file_id=None,
        progress=None,
    ):
        super().__init__()
        self.name = name
        self.is_folder = is_folder
        self.is_file = is_file

        if parent is not None:
            self.parent = parent
        if size is not None:
            self.size = size
        if priority is not None:
            self.priority = priority
        if file_id is not None:
            self.file_id = file_id
        if progress is not None:
            self.progress = progress


def qb_get_folders(path):
    return path.split("/")


def get_folders(path):
    fs = re_findall(f"{DOWNLOAD_DIR}[0-9]+/(.+)", path)[0]
    return fs.split("/")


def make_tree(res, aria2=False):
    parent = TorNode("Torrent")
    if not aria2:
        for i in res:
            folders = qb_get_folders(i.name)
            if len(folders) > 1:
                previous_node = parent
                for j in range(len(folders) - 1):
                    current_node = next(
                        (k for k in previous_node.children if k.name == folders[j]),
                        None,
                    )
                    if current_node is None:
                        previous_node = TorNode(
                            folders[j], parent=previous_node, is_folder=True
                        )
                    else:
                        previous_node = current_node
                TorNode(
                    folders[-1],
                    is_file=True,
                    parent=previous_node,
                    size=i.size,
                    priority=i.priority,
                    file_id=i.id,
                    progress=round(i.progress * 100, 5),
                )
            else:
                TorNode(
                    folders[-1],
                    is_file=True,
                    parent=parent,
                    size=i.size,
                    priority=i.priority,
                    file_id=i.id,
                    progress=round(i.progress * 100, 5),
                )
    else:
        for i in res:
            folders = get_folders(i["path"])
            priority = 1
            if i["selected"] == "false":
                priority = 0
            if len(folders) > 1:
                previous_node = parent
                for j in range(len(folders) - 1):
                    current_node = next(
                        (k for k in previous_node.children if k.name == folders[j]),
                        None,
                    )
                    if current_node is None:
                        previous_node = TorNode(
                            folders[j], parent=previous_node, is_folder=True
                        )
                    else:
                        previous_node = current_node
                TorNode(
                    folders[-1],
                    is_file=True,
                    parent=previous_node,
                    size=i["length"],
                    priority=priority,
                    file_id=i["index"],
                    progress=round(
                        (int(i["completedLength"]) / int(i["length"])) * 100, 5
                    ),
                )
            else:
                TorNode(
                    folders[-1],
                    is_file=True,
                    parent=parent,
                    size=i["length"],
                    priority=priority,
                    file_id=i["index"],
                    progress=round(
                        (int(i["completedLength"]) / int(i["length"])) * 100, 5
                    ),
                )
    return create_list(parent, ["", 0])


"""
def print_tree(parent):
    for pre, _, node in RenderTree(parent):
        treestr = u"%s%s" % (pre, node.name)
        print(treestr.ljust(8), node.is_folder, node.is_file)
"""


KINDS = {
    "video": (".mkv", ".mp4", ".avi", ".mov", ".webm", ".m4v", ".ts", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".m2ts"),
    "audio": (".mp3", ".flac", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".wma", ".ac3", ".dts", ".eac3"),
    "image": (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tiff"),
    "archive": (".zip", ".rar", ".7z", ".tar", ".gz", ".xz", ".bz2", ".iso", ".zst"),
    "sub": (".srt", ".ass", ".ssa", ".vtt", ".sub", ".idx", ".sup"),
}


def file_kind(name):
    """The icon of a file by its extension."""
    ext = splitext(name)[1].lower()
    return next((k for k, exts in KINDS.items() if ext in exts), "file")


def readable_size(size):
    size = float(size or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024:
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} PB"


def nat_key(node):
    """Folders first, then natural order like a file manager: E2 before E10."""
    parts = re_split(r"(\d+)", node.name.lower())
    return (not node.is_folder, [(0, int(p)) if p.isdigit() else (1, p) for p in parts])


def tree_stats(node):
    """(files, size) under a folder."""
    files = size = 0
    for c in node.children:
        if c.is_folder:
            f, s = tree_stats(c)
            files, size = files + f, size + s
        else:
            files, size = files + 1, size + int(c.size or 0)
    return files, size


def create_list(par, msg):
    """The tree as the HTML of the selection page (the same markup as the Go bot).
    msg = [html, folder counter]."""
    for i in sorted(par.children, key=nat_key):
        name = escape(i.name)
        if i.is_folder:
            if i.name == ".unwanted":  # qBittorrent keeps unselected files here: show them in place
                create_list(i, msg)
                continue
            msg[1] += 1
            files, size = tree_stats(i)
            msg[0] += (
                '<div class="fold open"><div class="fhead"><span class="ic k-folder"><svg><use href="#i-folder"/></svg></span>'
                f'<span class="tx"><span class="nm">{name}</span><span class="mt">{files} files · {readable_size(size)}</span></span>'
                f'<svg class="chev"><use href="#i-chev"/></svg><input class="ck fcb" type="checkbox" name="foldernode_{msg[1]}" '
                'aria-label="select folder"></div><div class="kids">'
            )
            create_list(i, msg)
            msg[0] += "</div></div>"
            continue
        kind = file_kind(i.name)
        ext = splitext(i.name)[1].lstrip(".").upper()
        if not ext or len(ext) > 5:
            ext = "FILE"
        meta = readable_size(i.size)
        progress = float(getattr(i, "progress", 0) or 0)
        if progress > 0:
            meta += f" · {progress:.1f}%"
        checked = "" if i.priority == 0 else " checked"
        msg[0] += (
            f'<label class="item" data-kind="{kind}"><span class="ic k-{kind}"><svg><use href="#i-{kind}"/></svg>'
            f'<b>{escape(ext)}</b></span><span class="tx"><span class="nm">{name}</span><span class="mt">{meta}</span></span>'
            f'<input class="ck fb" type="checkbox" name="filenode_{i.file_id}" data-size="{int(i.size or 0)}"{checked}></label>'
            f'<input type="hidden" value="off" name="filenode_{i.file_id}">'
        )
    return msg
