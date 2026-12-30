"""Window for programming STM8S (SWIM) and STM32F1 (SWD) chips over the Ethernet probe.

    python gui.py

Needs only Python 3 with Tkinter.
"""
import json
import os
import queue
import socket
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, font as tkfont, messagebox, ttk

import stm8
import stm32
from stm8 import Error, TcpLink

# Everything the window says. For another language add a table with the same keys.
TEXTS = {"en": {
    "title": "ETH Probe",
    "subtitle": "STM8 and STM32 programmer",
    "light": "Light", "dark": "Dark",
    "address": "Probe name or IP address",
    "chip": "Chip", "auto": "Detected automatically (STM32F1)",
    "selected": "STM8 (set to {part})",
    "detect": "Test connection",
    "file": "Firmware file", "choose": "Choose file", "no_file": "No file selected",
    "file_info": "{size:,} bytes, 0x{lo:0{w}X} to 0x{hi:0{w}X}",
    "flash": "Program", "backup": "Back up chip", "reset": "Reset chip",
    "log": "Activity",
    "ready": "Ready",
    "detecting": "Connecting to the chip", "flashing": "Programming", "reading": "Reading the chip",
    "resetting": "Resetting the chip",
    "detected": "Connected to {name}", "flashed": "Programmed and verified",
    "same": "The chip already holds this program", "saved": "Backup saved", "was_reset": "Chip restarted",
    "failed": "Failed",
    "log_probe": "Probe firmware {v}",
    "log_chip": "{name}, {flash} KB flash, read-out {ro}", "open": "open", "protected": "protected",
    "log_flash": "{n} of {total} {unit} changed, written and verified in {s:.1f} s",
    "blocks": "blocks", "pages": "pages",
    "log_saved": "{n:,} bytes saved to {file}",
    "log_reset": "The program in the chip was restarted",
    "need_file": "Choose a firmware file first",
    "need_host": "Enter the probe's name or IP address",
    "not_found": "The probe \"{host}\" was not found. Check the name or use its IP address",
    "no_probe": "The probe at \"{host}\" does not answer. Check its power and the network cable",
    "lost": "The connection to the probe was lost",
    "busy_close": "The chip is being accessed. Closing now can leave it with an incomplete program. Close anyway?",
    "types_fw": "Firmware (HEX, S-record)", "types_all": "All files", "types_hex": "Intel HEX",
}}
LANG = "en"


def tr(key, **kw):
    s = TEXTS[LANG][key]
    return s.format(**kw) if kw else s


THEMES = {
    "dark": dict(bg="#0F1218", card="#191E27", field="#232A36", hover="#2D3645", text="#EDF0F5", dim="#98A2B3",
                 accent="#3B82F6", accent_hover="#5A97F8", on_accent="#FFFFFF", off="#5B6575",
                 ok="#3FCF8E", bad="#FF6B6B", busy="#F5B84B"),
    "light": dict(bg="#EEF1F5", card="#FFFFFF", field="#E9EDF3", hover="#DCE2EB", text="#161B24", dim="#596579",
                  accent="#2563EB", accent_hover="#1D4FD0", on_accent="#FFFFFF", off="#98A2B3",
                  ok="#0F8A55", bad="#C93434", busy="#A86400"),
}
SETTINGS = os.path.join(os.path.expanduser("~"), ".eth-probe-gui.json")


# ---- work on the chip, without any window code ----

class Stm8Chip:
    unit, width = "blocks", 4

    def __init__(self, link, part):
        self.t, self.part = stm8.Stm8(link), part

    def _session(self, job):
        self.t.connect()
        try:
            return job()
        finally:
            self.t.run()

    def detect(self):
        flash = stm8.PARTS[self.part][0] // 1024
        prot = self._session(self.t.protected)
        return tr("selected", part=self.part.upper()), flash, prot  # SWIM cannot tell which STM8S it is

    def flash(self, image, progress):
        return self._session(lambda: self.t.program(image, self.part, progress))

    def backup(self, progress):
        flash, eeprom, _ = stm8.PARTS[self.part]

        def job():
            if self.t.protected():
                raise Error("the chip is read-out protected")
            return read_parts(self.t.read, [(stm8.EEPROM, eeprom), (stm8.FLASH, flash)], progress)
        return self._session(job)

    def reset(self):
        self._session(lambda: None)


class Stm32Chip:
    unit, width = "pages", 8

    def __init__(self, link, part=None):
        self.t = stm32.Stm32(link)

    def _session(self, job):
        self.t.connect()
        try:
            self.t.halt()
            return job()
        finally:
            self.t.run()
            self.t.disconnect()

    def detect(self):
        self.t.connect()
        r = self.t.name, self.t.size // 1024, self.t.protected()
        self.t.disconnect()
        return r

    def flash(self, image, progress):
        return self._session(lambda: self.t.program(image, progress))

    def backup(self, progress):
        def job():
            if self.t.protected():
                raise Error("the chip is read-out protected")
            return read_parts(self.t.read, [(stm32.FLASH, self.t.size)], progress)
        return self._session(job)

    def reset(self):
        self._session(lambda: None)


CHIPS = {"STM8S": Stm8Chip, "STM32F1": Stm32Chip}


def read_parts(read, areas, progress):
    total, done, out = sum(n for _, n in areas), 0, []
    for start, n in areas:
        data = b""
        while len(data) < n:
            data += read(start + len(data), min(2048, n - len(data)))
            progress(done + len(data), total)
        done += n
        out.append((start, data))
    return out


def probe_version(link):
    r = link.cmd(b"\x00\x09")
    return r[2:2 + r[1]].rstrip(b"\0").decode("ascii", "replace")


def open_link(host):
    for last in (False, True):
        try:
            return TcpLink(host)
        except socket.gaierror:  # the first lookup after the probe starts can fail
            if last:
                raise Error(tr("not_found", host=host)) from None
            time.sleep(0.5)
        except OSError:
            raise Error(tr("no_probe", host=host)) from None


# ---- widgets ----

def mix(a, b, t):
    p = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(*p))


class Rounded(tk.Canvas):
    """Canvas with a filled rounded rectangle. Tk has no smooth edges, so the corners are images."""
    corners = {}

    def __init__(self, parent, fill, back, radius, **kw):
        super().__init__(parent, bg=back, highlightthickness=0, bd=0, **kw)
        self.fill, self.back, self.radius = fill, back, radius
        self.bind("<Configure>", lambda e: self.paint())

    def corner(self, fill):
        key, r = (str(self.winfo_toplevel()), fill, self.back, self.radius), self.radius
        if key not in self.corners:
            cover = [[sum((r - x - (i + .5) / 4) ** 2 + (r - y - (j + .5) / 4) ** 2 <= r * r
                          for i in range(4) for j in range(4)) / 16 for x in range(r)] for y in range(r)]
            images = []
            for fx, fy in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
                img = tk.PhotoImage(master=self.winfo_toplevel(), width=r, height=r)
                img.put(" ".join("{" + " ".join(mix(self.back, fill, c) for c in row[::fx]) + "}"
                                 for row in cover[::fy]))
                images.append(img)
            self.corners[key] = images
        return self.corners[key]

    def paint(self):
        w, h, r, f = self.winfo_width(), self.winfo_height(), self.radius, self.fill
        self.delete("shape")
        if w > 2 * r and h >= 2 * r:
            self.create_rectangle(r, 0, w - r, h, fill=f, width=0, tags="shape")
            self.create_rectangle(0, r, w, h - r, fill=f, width=0, tags="shape")
            for img, x, y in zip(self.corner(f), (0, w - r, 0, w - r), (0, 0, h - r, h - r)):
                self.create_image(x, y, image=img, anchor="nw", tags="shape")
        self.tag_lower("shape")


class Button(Rounded):
    def __init__(self, app, parent, text, command, back, primary=False, small=False):
        self.app, self.text, self.command = app, text, command
        self.primary, self.enabled, self.hovering = primary, True, False
        self.font = app.f_small if small else app.f_bold
        h = app.px(30 if small else 40)
        super().__init__(parent, "#000000", back, app.px(8), height=h, takefocus=1, cursor="hand2",
                         width=self.font.measure(text) + app.px(24 if small else 36))
        for ev, fn in (("<Enter>", lambda e: self.hover(True)), ("<Leave>", lambda e: self.hover(False)),
                       ("<Button-1>", lambda e: self.press()), ("<space>", lambda e: self.press()),
                       ("<Return>", lambda e: self.press()), ("<FocusIn>", lambda e: self.paint()),
                       ("<FocusOut>", lambda e: self.paint())):
            self.bind(ev, fn)

    def hover(self, on):
        self.hovering = on
        self.paint()

    def press(self):
        if self.enabled:
            self.command()

    def set(self, enabled=None, primary=None):
        self.enabled = self.enabled if enabled is None else enabled
        self.primary = self.primary if primary is None else primary
        self.configure(cursor="hand2" if self.enabled else "arrow", takefocus=int(self.enabled))
        self.paint()

    def paint(self):
        c, hot = self.app.c, self.hovering and self.enabled
        if self.primary and self.enabled:
            self.fill, ink = c["accent_hover" if hot else "accent"], c["on_accent"]
        else:
            self.fill, ink = c["hover" if hot else "card" if self.back == c["bg"] else "field"], \
                c["text" if self.enabled else "off"]
        super().paint()
        self.delete("label")
        w, h = self.winfo_width(), self.winfo_height()
        self.create_text(w // 2, h // 2, text=self.text, fill=ink, font=self.font, tags="label")
        if self.enabled and self.focus_get() is self:
            m = self.app.px(5)
            self.create_line(w // 2 - self.font.measure(self.text) // 2, h - m,
                             w // 2 + self.font.measure(self.text) // 2, h - m, fill=ink, width=self.app.px(2),
                             tags="label")


class Card(Rounded):
    """Rounded panel as tall as what is in .body."""
    def __init__(self, app, parent, expand=False):
        self.pad = app.px(16)
        super().__init__(parent, app.c["card"], app.c["bg"], app.px(12), height=app.px(60))
        self.body = tk.Frame(self, bg=app.c["card"])
        self.win = self.create_window(self.pad, self.pad, window=self.body, anchor="nw")
        self.expand = expand
        if not expand:
            self.body.bind("<Configure>", lambda e: self.configure(height=self.body.winfo_reqheight() + 2 * self.pad))

    def paint(self):
        super().paint()
        self.itemconfigure(self.win, width=max(1, self.winfo_width() - 2 * self.pad))
        if self.expand:
            self.itemconfigure(self.win, height=max(1, self.winfo_height() - 2 * self.pad))


class App:
    def __init__(self, root, link=open_link, settings=SETTINGS):
        self.root, self.open_link, self.settings = root, link, settings
        self.events, self.busy = queue.Queue(), False
        try:
            with open(settings, encoding="utf-8") as f:
                s = json.load(f)
            s = s if isinstance(s, dict) else {}
        except (OSError, ValueError):
            s = {}
        self.theme = s.get("theme") if s.get("theme") in THEMES else "dark"
        self.family = s.get("chip") if s.get("chip") in CHIPS else "STM8S"
        self.host = tk.StringVar(root, str(s.get("host", "ETH-PROBE")))
        self.part = tk.StringVar(root, s.get("part") if s.get("part") in stm8.PARTS else "stm8s103f3")
        self.file, self.image = None, None
        self.state, self.message, self.done, self.lines = "ready", tr("ready"), 0.0, []
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96)
        fam = "Segoe UI" if "Segoe UI" in tkfont.families(root) else tkfont.nametofont("TkDefaultFont").actual("family")
        font = lambda size, weight="normal", f=fam: tkfont.Font(root, family=f, size=-self.px(size), weight=weight)
        self.f, self.f_bold, self.f_small = font(14), font(14, "bold"), font(12)
        self.f_title, self.f_head = font(22, "bold"), font(12, "bold")
        self.f_mono = font(12, f="Consolas" if "Consolas" in tkfont.families(root) else "TkFixedFont")
        root.title(tr("title"))
        root.minsize(self.px(560), self.px(660))
        root.geometry(f"{self.px(640)}x{self.px(760)}")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.frame = None
        self.build()
        self.poll()

    def px(self, n):
        return round(n * self.scale)

    # ---- layout ----

    def build(self):
        """Draws everything from the current state; also used to change the theme."""
        c = self.c = THEMES[self.theme]
        if self.frame:
            self.frame.destroy()
        self.root.configure(bg=c["bg"])
        self.style()
        f = self.frame = tk.Frame(self.root, bg=c["bg"])
        f.pack(fill="both", expand=True, padx=self.px(20), pady=self.px(18))
        gap = self.px(12)

        top = tk.Frame(f, bg=c["bg"])
        top.pack(fill="x", pady=(0, gap))
        names = tk.Frame(top, bg=c["bg"])
        names.pack(side="left")
        self.label(names, tr("title"), self.f_title, "text", "bg").pack(anchor="w")
        self.label(names, tr("subtitle"), self.f, "dim", "bg").pack(anchor="w")
        Button(self, top, tr("light" if self.theme == "dark" else "dark"), self.toggle_theme, c["bg"],
               small=True).pack(side="right", anchor="n")

        card = Card(self, f)
        card.pack(fill="x", pady=(0, gap))
        b = card.body
        b.columnconfigure(0, weight=1, uniform="x")
        b.columnconfigure(1, weight=1, uniform="x")
        self.label(b, tr("address"), self.f_head, "dim").grid(row=0, column=0, sticky="w")
        self.label(b, tr("chip"), self.f_head, "dim").grid(row=0, column=1, sticky="w", padx=(gap, 0))
        box = Rounded(b, c["field"], c["card"], self.px(8), height=self.px(40), width=1)
        box.grid(row=1, column=0, sticky="ew", pady=(self.px(6), 0))
        self.host_entry = tk.Entry(box, textvariable=self.host, font=self.f, bg=c["field"], fg=c["text"], bd=0,
                                   insertbackground=c["text"], highlightthickness=0, disabledbackground=c["field"],
                                   disabledforeground=c["off"], selectbackground=c["accent"],
                                   selectforeground=c["on_accent"])
        self.host_entry.place(x=self.px(12), rely=0.5, anchor="w", relwidth=1, width=-self.px(24))
        self.host_entry.bind("<Return>", lambda e: self.detect())
        seg = tk.Frame(b, bg=c["card"])
        seg.grid(row=1, column=1, sticky="ew", padx=(gap, 0), pady=(self.px(6), 0))
        self.families = {}
        for i, name in enumerate(CHIPS):
            seg.columnconfigure(i, weight=1, uniform="s")
            w = self.families[name] = Button(self, seg, name, lambda n=name: self.choose_family(n), c["card"],
                                             primary=name == self.family)
            w.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else self.px(6), 0))
        self.detect_button = Button(self, b, tr("detect"), self.detect, c["card"])
        self.detect_button.grid(row=2, column=0, sticky="ew", pady=(gap, 0))
        self.part_area = Rounded(b, c["field"], c["card"], self.px(8), height=self.px(40), width=1)
        self.part_box = ttk.Combobox(self.part_area, textvariable=self.part, values=sorted(stm8.PARTS), state="readonly",
                                     font=self.f, style="Probe.TCombobox")
        self.part_box.place(x=self.px(4), rely=0.5, anchor="w", relwidth=1, width=-self.px(8), height=self.px(34))
        self.part_note = self.label(b, tr("auto"), self.f_small, "dim")

        card = Card(self, f)
        card.pack(fill="x", pady=(0, gap))
        b = card.body
        b.columnconfigure(0, weight=1)
        self.label(b, tr("file"), self.f_head, "dim").grid(row=0, column=0, sticky="w")
        self.file_name = self.label(b, "", self.f_bold, "text")
        self.file_name.grid(row=1, column=0, sticky="ew")
        self.file_name.configure(anchor="w", width=1)
        self.file_note = self.label(b, "", self.f_small, "dim")
        self.file_note.grid(row=2, column=0, sticky="w")
        self.choose_button = Button(self, b, tr("choose"), self.choose_file, c["card"])
        self.choose_button.grid(row=0, column=1, rowspan=3, padx=(gap, 0))

        row = tk.Frame(f, bg=c["bg"])
        row.pack(fill="x", pady=(0, gap))
        for i, (name, text, cmd) in enumerate((("flash_button", "flash", self.flash),
                                               ("backup_button", "backup", self.backup),
                                               ("reset_button", "reset", self.reset))):
            row.columnconfigure(i, weight=2 if i == 0 else 1, uniform="a" if i else "b")
            w = Button(self, row, tr(text), cmd, c["bg"], primary=i == 0)
            w.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else self.px(8), 0))
            setattr(self, name, w)

        card = Card(self, f, expand=True)
        card.pack(fill="both", expand=True)
        b = card.body
        self.status = self.label(b, "", self.f_bold, "text")
        self.status.configure(anchor="w", justify="left")
        self.status.pack(fill="x")
        self.status.bind("<Configure>", lambda e: self.status.configure(wraplength=e.width))
        self.bar = tk.Canvas(b, height=self.px(6), bg=c["field"], highlightthickness=0, bd=0)
        self.bar.pack(fill="x", pady=(self.px(10), gap))
        self.bar.bind("<Configure>", lambda e: self.show_state())
        self.label(b, tr("log"), self.f_head, "dim").pack(anchor="w", pady=(0, self.px(4)))
        self.log_box = tk.Text(b, font=self.f_mono, bg=c["card"], fg=c["dim"], bd=0, highlightthickness=0,
                               wrap="word", height=1, state="disabled", selectbackground=c["accent"],
                               selectforeground=c["on_accent"], spacing3=self.px(3))
        self.log_box.pack(fill="both", expand=True)
        self.show_family()
        self.show_file()
        self.show_log()
        self.show_state()

    def label(self, parent, text, font, ink, back="card"):
        return tk.Label(parent, text=text, font=font, fg=self.c[ink], bg=self.c[back], bd=0, padx=0)

    def style(self):
        c, s = self.c, ttk.Style(self.root)
        s.theme_use("clam")
        s.configure("Probe.TCombobox", fieldbackground=c["field"], background=c["field"], foreground=c["text"],
                    arrowcolor=c["text"], bordercolor=c["field"], lightcolor=c["field"], darkcolor=c["field"],
                    padding=self.px(8), arrowsize=self.px(14))
        s.map("Probe.TCombobox", fieldbackground=[("readonly", c["field"])], background=[("active", c["hover"])],
              foreground=[("disabled", c["off"]), ("readonly", c["text"])],
              selectbackground=[("readonly", c["field"])], selectforeground=[("readonly", c["text"])],
              bordercolor=[("focus", c["accent"])], arrowcolor=[("disabled", c["off"])])
        for k, v in (("background", c["field"]), ("foreground", c["text"]), ("selectBackground", c["accent"]),
                     ("selectForeground", c["on_accent"]), ("font", self.f)):
            self.root.option_add("*TCombobox*Listbox." + k, v)

    # ---- showing the state ----

    def show_family(self):
        for name, w in self.families.items():
            w.set(primary=name == self.family)
        self.part_area.grid_forget()
        self.part_note.grid_forget()
        w = self.part_area if self.family == "STM8S" else self.part_note
        w.grid(row=2, column=1, sticky="ew" if w is self.part_area else "w", padx=(self.px(12), 0),
               pady=(self.px(12), 0))

    def show_file(self):
        self.file_name.configure(text=os.path.basename(self.file) if self.file else tr("no_file"))
        lo, hi = (min(self.image), max(self.image)) if self.image else (0, 0)
        self.file_note.configure(text=tr("file_info", size=len(self.image), lo=lo, hi=hi, w=8 if hi > 0xFFFF else 4)
                                 if self.image else tr("types_fw"))

    def show_state(self):
        c = self.c
        ink = {"ready": "text", "busy": "busy", "ok": "ok", "bad": "bad"}[self.state]
        self.status.configure(text=self.message, fg=c[ink])
        self.bar.delete("all")
        self.bar.create_rectangle(0, 0, self.bar.winfo_width() * self.done, self.bar.winfo_height(), width=0,
                                  fill=c["bad" if self.state == "bad" else "ok" if self.state == "ok" else "accent"])
        for w in (self.detect_button, self.choose_button, self.backup_button, self.reset_button,
                  *self.families.values()):
            w.set(enabled=not self.busy)
        self.flash_button.set(enabled=not self.busy and self.image is not None)
        self.part_box.configure(state="disabled" if self.busy else "readonly")
        self.host_entry.configure(state="disabled" if self.busy else "normal")

    def show_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.insert("end", "\n".join(self.lines))
        self.log_box.configure(state="disabled")
        self.log_box.see("end")

    def log(self, text):
        self.lines = (self.lines + [time.strftime("%H:%M:%S  ") + text])[-300:]
        self.show_log()

    def set_state(self, state, message, done=None):
        self.state, self.message = state, message
        self.done = self.done if done is None else done
        self.show_state()

    # ---- what the user does ----

    def toggle_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.build()

    def choose_family(self, name):
        self.family = name
        self.show_family()

    def choose_file(self):
        path = filedialog.askopenfilename(parent=self.root, title=tr("choose"), filetypes=[
            (tr("types_fw"), "*.hex *.ihx *.s19 *.srec *.mot"), (tr("types_all"), "*.*")])
        if path:
            self.load_file(path)

    def load_file(self, path):
        try:
            self.image, self.file = stm8.load(path), path
        except (Error, OSError) as e:
            self.image, self.file = None, None
            self.fail(str(e))
        else:
            self.set_state("ready", tr("ready"), 0)
        self.show_file()
        self.show_state()

    def detect(self):
        def job(chip, progress):
            name, flash, prot = chip.detect()
            return tr("detected", name=name), tr("log_chip", name=name, flash=flash,
                                                 ro=tr("protected" if prot else "open"))
        self.start("detecting", job)

    def flash(self):
        if self.image is None:
            return self.fail(tr("need_file"))
        try:  # the file may have been rebuilt since it was chosen
            self.image = stm8.load(self.file)
        except (Error, OSError) as e:
            return self.fail(str(e))
        self.show_file()
        image = self.image
        self.log(os.path.basename(self.file))

        def job(chip, progress):
            t = time.monotonic()
            n, total = chip.flash(image, progress)
            return tr("flashed" if n else "same"), tr("log_flash", n=n, total=total, unit=tr(chip.unit),
                                                      s=time.monotonic() - t)
        self.start("flashing", job)

    def backup(self):
        name = (self.part.get() if self.family == "STM8S" else "stm32") + time.strftime("-%Y%m%d-%H%M%S.hex")
        path = filedialog.asksaveasfilename(parent=self.root, title=tr("backup"), initialfile=name,
                                            defaultextension=".hex", filetypes=[(tr("types_hex"), "*.hex")])
        if path:
            self.backup_to(path)

    def backup_to(self, path):
        def job(chip, progress):
            parts = chip.backup(progress)
            stm8.save(path, parts)
            return tr("saved"), tr("log_saved", n=sum(len(d) for _, d in parts), file=path)
        self.start("reading", job)

    def reset(self):
        def job(chip, progress):
            chip.reset()
            return tr("was_reset"), tr("log_reset")
        self.start("resetting", job)

    def close(self):
        if self.busy and not messagebox.askyesno(tr("title"), tr("busy_close"), parent=self.root, icon="warning",
                                                 default="no"):
            return
        self.save_settings()
        self.root.destroy()

    def save_settings(self):
        try:
            with open(self.settings, "w", encoding="utf-8") as f:
                json.dump(dict(theme=self.theme, chip=self.family, host=self.host.get().strip(),
                               part=self.part.get()), f)
        except OSError:
            pass

    # ---- background work ----

    def fail(self, text):
        text = text[:1].upper() + text[1:]
        self.set_state("bad", text)
        self.log(f"{tr('failed')}: {text}")

    def start(self, what, job):
        host = self.host.get().strip()
        if self.busy:
            return
        if not host:
            return self.fail(tr("need_host"))
        family, part, put = CHIPS[self.family], self.part.get(), self.events.put
        self.busy = True
        self.set_state("busy", tr(what), 0)

        def work():
            link = None
            try:
                link = self.open_link(host)
                put(("log", tr("log_probe", v=probe_version(link))))
                put(("ok", *job(family(link, part), lambda i, n: put(("progress", i / n)))))
            except Error as e:
                put(("bad", str(e)))
            except OSError as e:
                # a file error has a name, everything else here is the network
                put(("bad", str(e) if e.filename else tr("lost")))
            except Exception as e:  # a bug must not leave the window waiting forever
                put(("bad", f"{type(e).__name__}: {e}"))
            finally:
                if link:
                    link.close()
        threading.Thread(target=work, daemon=True).start()

    def poll(self):
        progress = None
        while True:
            try:
                kind, *args = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                progress = args[0]
            elif kind == "log":
                self.log(args[0])
            else:
                progress, self.busy = None, False
                if kind == "ok":
                    self.log(args[1])
                    self.set_state("ok", args[0], 1)
                else:
                    self.fail(args[0])
        if progress is not None:
            self.done = progress
            self.show_state()
        self.root.after(40, self.poll)


def main():
    if sys.platform == "win32":  # sharp text on scaled displays
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
