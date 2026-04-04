"""Interactive curses TUI for mailbox-cli."""

from __future__ import annotations

import curses
import textwrap
from typing import List, Optional, Tuple

from .imap_client import IMAPClient, IMAPError
from .models import AccountConfig, FullMessage, MessageSummary
from .store import AccountStore
from .utils import format_date, format_size


# ---------------------------------------------------------------------------
# Wide-char helpers
# ---------------------------------------------------------------------------

def _cw(ch: str) -> int:
    """Display column width of a single character (1 or 2)."""
    cp = ord(ch)
    if cp < 0x1100:
        return 1
    # CJK / fullwidth / wide ranges
    if (0x1100 <= cp <= 0x115F or 0x2E80 <= cp <= 0x303E or
            0x3040 <= cp <= 0xA4CF or 0xAC00 <= cp <= 0xD7A3 or
            0xF900 <= cp <= 0xFAFF or 0xFE10 <= cp <= 0xFE19 or
            0xFE30 <= cp <= 0xFE6F or 0xFF01 <= cp <= 0xFF60 or
            0xFFE0 <= cp <= 0xFFE6 or 0x1F300 <= cp <= 0x1FAFF):
        return 2
    return 1


def _disp_width(s: str) -> int:
    return sum(_cw(c) for c in s)


def _trunc(s: str, max_cols: int) -> str:
    """Truncate s to fit in max_cols display columns."""
    out, w = [], 0
    for ch in s:
        cw = _cw(ch)
        if w + cw > max_cols:
            out.append("…")
            break
        out.append(ch)
        w += cw
    return "".join(out)


def _pad(s: str, width: int) -> str:
    """Left-align s in a field of `width` display columns."""
    gap = width - _disp_width(s)
    return s + " " * max(gap, 0)


# ---------------------------------------------------------------------------
# Color pairs
# ---------------------------------------------------------------------------

_C_HEADER   = 1
_C_SEL      = 2
_C_UNREAD   = 3
_C_STATUS   = 4
_C_ERR      = 5
_C_HINT     = 6
_C_ATTACH   = 7
_C_DIM      = 8


def _init_colors() -> None:
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(_C_HEADER,  curses.COLOR_BLACK,  curses.COLOR_CYAN)
    curses.init_pair(_C_SEL,     curses.COLOR_BLACK,  curses.COLOR_WHITE)
    curses.init_pair(_C_UNREAD,  curses.COLOR_CYAN,   -1)
    curses.init_pair(_C_STATUS,  curses.COLOR_GREEN,  -1)
    curses.init_pair(_C_ERR,     curses.COLOR_RED,    -1)
    curses.init_pair(_C_HINT,    curses.COLOR_YELLOW, -1)
    curses.init_pair(_C_ATTACH,  curses.COLOR_MAGENTA, -1)
    curses.init_pair(_C_DIM,     curses.COLOR_WHITE,  -1)


_HINTS = "↑/k ↓/j  Enter读  d删  f标记  u未读  /搜索  F文件夹  A账号  r刷新  q退出"


# ---------------------------------------------------------------------------
# MailTUI
# ---------------------------------------------------------------------------

class MailTUI:
    def __init__(
        self,
        stdscr,
        store: AccountStore,
        account: AccountConfig,
        credential: str,
    ) -> None:
        self.stdscr = stdscr
        self.store = store
        self.account = account
        self.credential = credential

        self.messages: List[MessageSummary] = []
        self.cursor = 0
        self.top = 0                      # scroll offset in list
        self.folder = "INBOX"
        self.folders: List[str] = []
        self.search_query: Optional[str] = None
        self.status = "加载中…"
        self.status_err = False
        self._client: Optional[IMAPClient] = None

    # ------------------------------------------------------------------
    # Connection
    # ------------------------------------------------------------------

    def _ensure_client(self) -> IMAPClient:
        if self._client is None:
            self._client = IMAPClient(self.account, self.credential)
            self._client.connect()
        return self._client

    def _disconnect(self) -> None:
        if self._client:
            try:
                self._client.disconnect()
            except Exception:
                pass
            self._client = None

    def _reconnect(self) -> None:
        self._disconnect()
        self._ensure_client()

    # ------------------------------------------------------------------
    # Data
    # ------------------------------------------------------------------

    def _load(self) -> None:
        self._set_status("加载中…")
        self._draw()
        try:
            client = self._ensure_client()
            if self.search_query:
                self.messages = client.search_messages(
                    folder=self.folder, subject=self.search_query, limit=100
                )
            else:
                self.messages = client.list_messages(folder=self.folder, limit=100)
            self.cursor = min(self.cursor, max(len(self.messages) - 1, 0))
            self.top = min(self.top, self.cursor)
            n = len(self.messages)
            suffix = f'  搜索: "{self.search_query}"' if self.search_query else ""
            self._set_status(f"{n} 封邮件{suffix}")
        except IMAPError as exc:
            self._set_status(str(exc), err=True)

    def _load_folders(self) -> None:
        try:
            self.folders = self._ensure_client().list_folders()
        except IMAPError:
            self.folders = []

    def _fetch(self, uid: int) -> Optional[FullMessage]:
        self._set_status("读取邮件…")
        self._draw()
        try:
            return self._ensure_client().fetch_message(uid, folder=self.folder)
        except IMAPError as exc:
            self._set_status(str(exc), err=True)
            return None

    # ------------------------------------------------------------------
    # Status
    # ------------------------------------------------------------------

    def _set_status(self, msg: str, err: bool = False) -> None:
        self.status = msg
        self.status_err = err

    # ------------------------------------------------------------------
    # Drawing helpers
    # ------------------------------------------------------------------

    def _addstr(self, row: int, col: int, s: str, attr: int = 0) -> None:
        try:
            self.stdscr.addstr(row, col, s, attr)
        except curses.error:
            pass

    def _hline(self, row: int, w: int, s: str, attr: int = 0) -> None:
        """Fill entire row with s (padded/truncated to w)."""
        try:
            self.stdscr.addstr(row, 0, (s[:w]).ljust(w)[:w], attr)
        except curses.error:
            pass

    # ------------------------------------------------------------------
    # Main draw
    # ------------------------------------------------------------------

    def _draw(self) -> None:
        h, w = self.stdscr.getmaxyx()
        self.stdscr.erase()

        # ── Header bar ──────────────────────────────────────────────
        title = f" mbox  {self.folder}  {self.account.email}"
        if self.search_query:
            title += f'  / "{self.search_query}"'
        self._hline(0, w, title, curses.color_pair(_C_HEADER) | curses.A_BOLD)

        # ── Message list ────────────────────────────────────────────
        list_h = h - 3          # rows 1 … h-3
        visible = self.messages[self.top: self.top + list_h]

        # Column widths (fixed layout, fluid subject)
        w_uid  = 10
        w_from = 20
        w_date = 10
        w_size = 7
        fixed  = 1 + 1 + 1 + w_uid + 1 + w_from + 1 + w_date + 1 + w_size + 1
        w_subj = max(w - fixed, 10)

        for i, msg in enumerate(visible):
            row = i + 1
            idx = self.top + i
            selected = (idx == self.cursor)

            dot  = "●" if not msg.is_read else " "
            clip = "@" if msg.has_attachments else " "

            uid_s  = _trunc(str(msg.uid), w_uid)
            from_s = _trunc(msg.from_name or msg.from_addr or "", w_from)
            date_s = _trunc(format_date(msg.date) if msg.date else "", w_date)
            size_s = _trunc(format_size(msg.size), w_size)
            subj_s = _trunc(msg.subject or "(no subject)", w_subj)

            line = (
                f" {dot}{clip}"
                f" {_pad(uid_s, w_uid)}"
                f" {_pad(from_s, w_from)}"
                f" {_pad(date_s, w_date)}"
                f" {_pad(size_s, w_size)}"
                f" {subj_s}"
            )

            if selected:
                attr = curses.color_pair(_C_SEL) | curses.A_BOLD
            elif not msg.is_read:
                attr = curses.color_pair(_C_UNREAD) | curses.A_BOLD
            else:
                attr = 0

            self._hline(row, w, "", attr)
            self._addstr(row, 0, line[:w], attr)

        # blank unused rows
        for row in range(len(visible) + 1, list_h + 1):
            self._hline(row, w, "")

        # ── Status bar ──────────────────────────────────────────────
        st_attr = curses.color_pair(_C_ERR if self.status_err else _C_STATUS)
        self._hline(h - 2, w, f" {self.status}", st_attr)

        # ── Hint bar ────────────────────────────────────────────────
        self._hline(h - 1, w, _trunc(_HINTS, w), curses.color_pair(_C_HINT))

        self.stdscr.refresh()

    # ------------------------------------------------------------------
    # Reader
    # ------------------------------------------------------------------

    def _reader(self, msg: FullMessage) -> None:
        lines: List[str] = []
        _, w = self.stdscr.getmaxyx()
        wrap_w = min(w - 2, 100)

        lines += [
            f"From:    {msg.from_display}",
            f"To:      {', '.join(msg.to)}",
        ]
        if msg.cc:
            lines.append(f"Cc:      {', '.join(msg.cc)}")
        lines += [
            f"Date:    {format_date(msg.date) if msg.date else '—'}",
            f"Subject: {msg.subject or '(no subject)'}",
        ]
        if msg.attachments:
            lines.append(f"Attach:  {len(msg.attachments)} file(s): "
                         + ", ".join(a.filename for a in msg.attachments))
        lines.append("─" * min(w - 1, 70))

        for para in msg.body.splitlines():
            if para.strip():
                lines += textwrap.wrap(para, wrap_w) or [para]
            else:
                lines.append("")

        scroll = 0
        while True:
            h, w = self.stdscr.getmaxyx()
            view_h = h - 2
            self.stdscr.erase()

            hdr = f" UID {msg.uid}  {msg.folder}  {self.account.email}"
            self._hline(0, w, hdr, curses.color_pair(_C_HEADER) | curses.A_BOLD)

            for i, line in enumerate(lines[scroll: scroll + view_h]):
                self._addstr(i + 1, 1, _trunc(line, w - 2))

            max_scroll = max(0, len(lines) - view_h)
            pct = int(100 * scroll / max_scroll) if max_scroll else 100
            hint = f" ↑/k ↓/j  PgUp/PgDn  q/Esc 返回  [{pct}%]"
            self._hline(h - 1, w, hint, curses.color_pair(_C_HINT))
            self.stdscr.refresh()

            key = self.stdscr.getch()
            if key in (ord('q'), 27):
                break
            elif key in (curses.KEY_DOWN, ord('j')):
                scroll = min(scroll + 1, max_scroll)
            elif key in (curses.KEY_UP, ord('k')):
                scroll = max(0, scroll - 1)
            elif key == curses.KEY_NPAGE:
                scroll = min(scroll + view_h, max_scroll)
            elif key == curses.KEY_PPAGE:
                scroll = max(0, scroll - view_h)
            elif key == curses.KEY_RESIZE:
                pass

    # ------------------------------------------------------------------
    # Overlays
    # ------------------------------------------------------------------

    def _pick_list(self, title: str, items: List[str], current: int = 0) -> Optional[int]:
        """Arrow-key picker overlay. Returns selected index or None."""
        sel = current
        while True:
            h, w = self.stdscr.getmaxyx()
            self.stdscr.erase()
            self._hline(0, w, f" {title}  ↑/k ↓/j  Enter确认  q取消",
                        curses.color_pair(_C_HEADER) | curses.A_BOLD)
            view_h = h - 2
            top = max(0, sel - view_h // 2)
            for i, item in enumerate(items[top: top + view_h]):
                attr = curses.color_pair(_C_SEL) | curses.A_BOLD if (top + i == sel) else 0
                self._hline(i + 1, w, "", attr)
                self._addstr(i + 1, 2, _trunc(item, w - 3), attr)
            self._hline(h - 1, w,
                        f" {sel + 1}/{len(items)}",
                        curses.color_pair(_C_HINT))
            self.stdscr.refresh()

            key = self.stdscr.getch()
            if key in (ord('q'), 27):
                return None
            elif key in (curses.KEY_DOWN, ord('j')):
                sel = min(sel + 1, len(items) - 1)
            elif key in (curses.KEY_UP, ord('k')):
                sel = max(0, sel - 1)
            elif key in (curses.KEY_ENTER, 10, 13):
                return sel

    def _folder_picker(self) -> Optional[str]:
        if not self.folders:
            self._load_folders()
        if not self.folders:
            return None
        cur = self.folders.index(self.folder) if self.folder in self.folders else 0
        idx = self._pick_list("选择文件夹", self.folders, cur)
        return self.folders[idx] if idx is not None else None

    def _account_picker(self) -> Optional[Tuple[AccountConfig, str]]:
        accounts = self.store.list_accounts()
        if len(accounts) <= 1:
            return None
        labels = [
            f"{'▶ ' if a.email == self.account.email else '  '}{a.email}  {a.display_name or ''}"
            for a in accounts
        ]
        cur = next((i for i, a in enumerate(accounts) if a.email == self.account.email), 0)
        idx = self._pick_list("切换账号", labels, cur)
        if idx is None:
            return None
        acct = accounts[idx]
        try:
            return acct, self.store.get_credential(acct.email)
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Input helpers
    # ------------------------------------------------------------------

    def _prompt(self, label: str) -> str:
        h, w = self.stdscr.getmaxyx()
        curses.echo()
        curses.curs_set(1)
        try:
            prompt = f" {label} "
            self._hline(h - 2, w, prompt, curses.color_pair(_C_STATUS))
            self.stdscr.refresh()
            raw = self.stdscr.getstr(h - 2, len(prompt), w - len(prompt) - 1)
            return raw.decode("utf-8", errors="replace").strip()
        finally:
            curses.noecho()
            curses.curs_set(0)

    def _confirm(self, label: str) -> bool:
        h, w = self.stdscr.getmaxyx()
        self._hline(h - 2, w, f" {label} [y/N] ", curses.color_pair(_C_ERR))
        self.stdscr.refresh()
        return self.stdscr.getch() in (ord('y'), ord('Y'))

    # ------------------------------------------------------------------
    # Main loop
    # ------------------------------------------------------------------

    def run(self) -> None:
        _init_colors()
        curses.curs_set(0)
        self.stdscr.keypad(True)

        self._load()
        self._draw()

        while True:
            h, _ = self.stdscr.getmaxyx()
            list_h = h - 3
            key = self.stdscr.getch()

            # ── Navigation ──────────────────────────────────────────
            if key in (curses.KEY_DOWN, ord('j')):
                if self.cursor < len(self.messages) - 1:
                    self.cursor += 1
                    if self.cursor >= self.top + list_h:
                        self.top += 1

            elif key in (curses.KEY_UP, ord('k')):
                if self.cursor > 0:
                    self.cursor -= 1
                    if self.cursor < self.top:
                        self.top -= 1

            elif key == curses.KEY_NPAGE:
                self.cursor = min(self.cursor + list_h, max(len(self.messages) - 1, 0))
                self.top = max(0, self.cursor - list_h + 1)

            elif key == curses.KEY_PPAGE:
                self.cursor = max(self.cursor - list_h, 0)
                self.top = min(self.top, self.cursor)

            # ── Read ────────────────────────────────────────────────
            elif key in (curses.KEY_ENTER, 10, 13):
                if self.messages:
                    msg = self.messages[self.cursor]
                    full = self._fetch(msg.uid)
                    if full:
                        msg.is_read = True
                        try:
                            self._ensure_client().mark_read([msg.uid], self.folder)
                        except IMAPError:
                            pass
                        self._reader(full)
                        self._set_status(f"UID {msg.uid}")

            # ── Delete ──────────────────────────────────────────────
            elif key == ord('d'):
                if self.messages:
                    msg = self.messages[self.cursor]
                    if self._confirm(f"删除 UID {msg.uid}?"):
                        try:
                            self._ensure_client().delete_messages(
                                [msg.uid], self.folder, use_trash=True
                            )
                            self.messages.pop(self.cursor)
                            self.cursor = min(self.cursor, max(len(self.messages) - 1, 0))
                            self._set_status(f"已删除 UID {msg.uid}")
                        except IMAPError as exc:
                            self._set_status(str(exc), err=True)

            # ── Flag ────────────────────────────────────────────────
            elif key == ord('f'):
                if self.messages:
                    msg = self.messages[self.cursor]
                    try:
                        self._ensure_client().flag_messages([msg.uid], self.folder)
                        self._set_status(f"已标记 UID {msg.uid}")
                    except IMAPError as exc:
                        self._set_status(str(exc), err=True)

            # ── Mark unread ─────────────────────────────────────────
            elif key == ord('u'):
                if self.messages:
                    msg = self.messages[self.cursor]
                    try:
                        self._ensure_client().mark_unread([msg.uid], self.folder)
                        msg.is_read = False
                        self._set_status(f"已标为未读 UID {msg.uid}")
                    except IMAPError as exc:
                        self._set_status(str(exc), err=True)

            # ── Search ──────────────────────────────────────────────
            elif key == ord('/'):
                query = self._prompt("搜索主题:")
                if query:
                    self.search_query = query
                else:
                    self.search_query = None
                self._load()

            # ── Clear search / refresh ───────────────────────────────
            elif key == ord('r'):
                self.search_query = None
                self._reconnect()
                self._load()

            # ── Folder picker ────────────────────────────────────────
            elif key in (ord('F'), ord('\t')):
                chosen = self._folder_picker()
                if chosen and chosen != self.folder:
                    self.folder = chosen
                    self.search_query = None
                    self.cursor = self.top = 0
                    self._load()

            # ── Account switcher ─────────────────────────────────────
            elif key == ord('A'):
                result = self._account_picker()
                if result:
                    self._disconnect()
                    self.account, self.credential = result
                    self.folder = "INBOX"
                    self.folders = []
                    self.search_query = None
                    self.cursor = self.top = 0
                    self._load()

            # ── Quit ────────────────────────────────────────────────
            elif key in (ord('q'), 27):
                break

            elif key == curses.KEY_RESIZE:
                h, _ = self.stdscr.getmaxyx()
                # clamp cursor/top after resize
                list_h = h - 3
                if self.top + list_h <= self.cursor:
                    self.top = max(0, self.cursor - list_h + 1)

            self._draw()


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def launch(store: AccountStore, account: AccountConfig, credential: str) -> None:
    def _run(stdscr):
        tui = MailTUI(stdscr, store, account, credential)
        try:
            tui.run()
        finally:
            tui._disconnect()

    curses.wrapper(_run)
