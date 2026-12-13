"""Application-owned modal windows; no native Tk message boxes in the UI."""
from __future__ import annotations

from pathlib import Path
import sys
import tkinter as tk
import customtkinter as ctk

from fineops_runtime import redact
from fineops_ui import BG, CARD, TEXT, SUB, PRIMARY, SOFT, Button, label, icon, text_area


def cancel_widget_callbacks(widget):
    """Cancel timers registered by this widget subtree, preserving other windows."""
    commands = {}
    def collect(current):
        commands.update((command, current) for command in (getattr(current, "_tclCommands", ()) or ()))
        for child in current.winfo_children():
            collect(child)
    collect(widget)
    for token in widget.tk.splitlist(widget.tk.call("after", "info")):
        script, _ = widget.tk.call("after", "info", token)
        parts = widget.tk.splitlist(script)
        if parts and parts[0] in commands:
            commands[parts[0]].after_cancel(token)


class ModalWindow(ctk.CTkToplevel):
    """A scaled, bounded modal that restores its parent's grab and focus."""
    def __init__(self, parent, title, width=780, height=560, minimum=(360, 260)):
        self._prior_grab = parent.grab_current()
        self._prior_focus = parent.focus_get()
        self._modal_destroyed = False
        super().__init__(parent, fg_color=BG)
        self.title(title)
        self.transient(parent)
        self.fit(width, height, minimum)
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.bind("<Escape>", lambda _: self.destroy())
        self.grab_set()
        self.after(220, self._apply_icon)

    def after(self, ms, func=None, *args):
        # CTk's shared DPI poll must outlive the first modal that starts it.
        if func == ctk.ScalingTracker.check_dpi_scaling:
            return self._root().after(ms, func, *args)
        return super().after(ms, func, *args)

    def fit(self, width, height, minimum=(360, 260)):
        scale = ctk.ScalingTracker.get_window_scaling(self)
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        w = min(width, max(240, int((sw - 64) / scale)))
        h = min(height, max(200, int((sh - 110) / scale)))
        parent = self.master
        x = max(16, min(round(parent.winfo_rootx() + (parent.winfo_width() - w * scale) / 2), round(sw - w * scale - 24)))
        y = max(16, min(round(parent.winfo_rooty() + (parent.winfo_height() - h * scale) / 2), round(sh - h * scale - 70)))
        self.geometry(f"{w}x{h}+{x}+{y}")
        self.minsize(min(minimum[0], w), min(minimum[1], h))

    def _apply_icon(self):
        if not self.winfo_exists():
            return
        resource = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "assets" / "fineops.ico"
        try:
            self.iconbitmap(str(resource))
        except tk.TclError:
            pass

    def destroy(self):
        if self._modal_destroyed:
            return
        self._modal_destroyed = True
        try:
            owns_grab = self.grab_current() is self
            if owns_grab:
                self.grab_release()
            cancel_widget_callbacks(self)
            super().destroy()
            if owns_grab and self._prior_grab is not None and self._prior_grab.winfo_exists():
                self._prior_grab.grab_set()
            if self._prior_focus is not None and self._prior_focus.winfo_exists():
                self._prior_focus.focus_set()
        except tk.TclError:
            pass


class MessageDialog(ModalWindow):
    def __init__(self, parent, title, message, *, severity="info", confirm=False,
                 confirm_text="确认继续", cancel_text="取消", danger=False):
        self.result = False if confirm else "ok"
        content = redact(message)
        lines = sum(max(1, (len(line) + 43) // 44) for line in content.splitlines())
        super().__init__(parent, title, 580, min(600, max(320, 208 + lines * 23)), (400, 280))
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew", padx=24, pady=(24, 16))
        header.grid_columnconfigure(1, weight=1)
        tone = "#B8413A" if severity == "error" or danger else "#9A680D" if severity == "warning" else PRIMARY
        self.symbol = icon("check" if severity == "success" else "info", tone, 26)
        ctk.CTkLabel(header, text="", image=self.symbol, width=44, height=44,
                     fg_color=SOFT if tone == PRIMARY else "#FFF2E9", corner_radius=12).grid(row=0, column=0, rowspan=2, padx=(0, 14))
        self.heading = label(header, title, 19, bold=True, wraplength=430)
        self.heading.grid(row=0, column=1, sticky="w")
        label(header, "请核对内容后再继续" if confirm else {"error": "请检查原因后重试", "warning": "需要留意的事项"}.get(severity, "FineOps 周报助手"), 12, SUB).grid(row=1, column=1, sticky="w", pady=(3, 0))
        frame, self.body = text_area(self)
        frame.grid(row=1, column=0, sticky="nsew", padx=24)
        self.body.insert("1.0", content)
        self.body.configure(state="disabled")
        footer = ctk.CTkFrame(self, fg_color="transparent")
        footer.grid(row=2, column=0, sticky="ew", padx=24, pady=(16, 22))
        footer.grid_columnconfigure(0, weight=1)
        self.copy_button = Button(footer, "复制内容", self.copy, kind="quiet", width=88)
        self.copy_button.grid(row=0, column=0, sticky="w")
        if confirm:
            self.cancel_button = Button(footer, cancel_text, lambda: self.finish(False), width=92)
            self.cancel_button.grid(row=0, column=1, padx=(8, 10))
        else:
            self.cancel_button = None
        self.accept_button = Button(footer, confirm_text if confirm else "知道了", lambda: self.finish(True),
                                    kind="danger" if danger else "primary", width=112)
        self.accept_button.grid(row=0, column=2)
        self.default_button = self.cancel_button or self.accept_button
        self.bind("<Return>", self._return)
        self.protocol("WM_DELETE_WINDOW", lambda: self.finish(False))
        self.bind("<Escape>", lambda _: self.finish(False))
        self.bind("<Configure>", self._wrap, add="+")
        self.after(30, self.default_button.focus_set)

    def _wrap(self, event):
        if event.widget is self:
            self.heading.configure(wraplength=max(180, event.width - 150))

    def _return(self, _):
        focused = self.focus_get()
        for button in (self.accept_button, self.cancel_button, self.copy_button):
            current = focused
            while button is not None and current is not None:
                if current is button:
                    button.invoke()
                    return "break"
                current = getattr(current, "master", None)
        self.default_button.invoke()
        return "break"

    def copy(self):
        self.clipboard_clear()
        self.clipboard_append(self.body.get("1.0", "end-1c"))
        self.copy_button.configure(text="已复制")

    def finish(self, accepted):
        if isinstance(self.result, bool):
            self.result = bool(accepted)
        self.destroy()


def _show(title, message, *, parent=None, severity="info", confirm=False, **options):
    owned = None
    if parent is None:
        parent = tk._default_root
        if parent is None:
            owned = parent = ctk.CTk()
            parent.withdraw()
        else:
            parent = parent.grab_current() or parent
    window = MessageDialog(parent, title or "FineOps", message, severity=severity, confirm=confirm, **options)
    try:
        parent.wait_window(window)
        return window.result
    finally:
        if owned is not None:
            cancel_widget_callbacks(owned)
            owned.destroy()


def showinfo(title=None, message="", *, parent=None, **options):
    return _show(title, message, parent=parent, **options)


def showwarning(title=None, message="", *, parent=None, **options):
    return _show(title, message, parent=parent, severity="warning", **options)


def showerror(title=None, message="", *, parent=None, **options):
    return _show(title, message, parent=parent, severity="error", **options)


def askyesno(title=None, message="", *, parent=None, **options):
    return _show(title, message, parent=parent, confirm=True, **options)
