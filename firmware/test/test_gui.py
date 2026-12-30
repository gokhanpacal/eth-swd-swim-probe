"""Drives tools/gui.py against the simulated chips: python test_gui.py <test_swim program>"""
import ast, os, re, struct, subprocess, sys, tempfile, time
import tkinter as tk

here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.join(here, "..", "..", "tools")]
import gui, gui_texts, stm8
from sim_stm32 import SimStm32


class PipeLink:
    def __init__(self, exe):
        self.p = subprocess.Popen([exe, "--pipe"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def cmd(self, p):
        self.p.stdin.write(struct.pack("<H", len(p)) + p)
        self.p.stdin.flush()
        return self.p.stdout.read(struct.unpack("<H", self.p.stdout.read(2))[0])

    def close(self):
        pass


tmp = tempfile.TemporaryDirectory()
path = lambda n: os.path.join(tmp.name, n)
swim, swd = PipeLink(os.path.abspath(sys.argv[1])), SimStm32()
links = {"STM8S": swim, "STM32F1": swd}
root = tk.Tk()
app = gui.App(root, link=lambda host: links[app.family], settings=path("s.json"))


def finish(state, text):
    end = time.time() + 15
    while app.busy:
        assert time.time() < end, "still busy"
        root.update()
        time.sleep(0.01)
    root.update()
    assert app.state == state and text in app.message, (app.state, app.message, app.lines[-3:])


def program(family, start, n, text, state="ok", seed=1):
    app.choose_family(family)
    code = bytes(i * 7 + seed & 0xFF for i in range(n))
    stm8.save(path("p.hex"), [(start, code)])
    app.load_file(path("p.hex"))
    app.flash_button.press()
    finish(state, text)
    return code


root.update()
assert not app.flash_button.enabled and app.detect_button.enabled
for family, start, areas in (("STM8S", 0x8000, 0x2000 + 640), ("STM32F1", 0x08000000, 65536)):
    app.choose_family(family)
    app.detect_button.press()
    assert app.busy and not app.reset_button.enabled
    finish("ok", "Connected")
    code = program(family, start + 100, 3000, "Programmed")
    app.flash_button.press()
    finish("ok", "already")
    app.backup_to(path("b.hex"))
    finish("ok", "saved")
    image = stm8.load(path("b.hex"))
    assert len(image) == areas and bytes(image[start + 100 + i] for i in range(3000)) == code
    # a backup can be programmed back
    program(family, start, 5000, "Programmed", seed=9)
    app.load_file(path("b.hex"))
    app.flash_button.press()
    finish("ok", "Programmed")
    app.backup_to(path("c.hex"))
    finish("ok", "saved")
    assert open(path("b.hex")).read() == open(path("c.hex")).read()
    app.reset_button.press()
    finish("ok", "restarted")
assert swd.running

# a file for the other chip, a bad file, no chip, no probe
program("STM32F1", 0x8000, 10, "outside", "bad")
program("STM8S", 0x08000000, 10, "outside", "bad")
open(path("x.hex"), "w").write("hello\n")
app.load_file(path("x.hex"))
assert app.state == "bad" and "line 1" in app.message and not app.flash_button.enabled
app.choose_family("STM32F1")
swd.absent = True
app.detect_button.press()
finish("bad", "No response from the STM32")
swd.absent = False
app.backup_to(os.path.join(tmp.name, "no such folder", "b.hex"))
finish("bad", "no such folder")
app.open_link = gui.open_link
app.host.set("127.0.0.1")
app.detect_button.press()
finish("bad", "does not answer")
app.host.set("no-such-probe.invalid")
app.detect_button.press()
finish("bad", "not found")
app.host.set(" ")
app.detect_button.press()
assert app.state == "bad" and "Enter" in app.message and not app.busy

# the theme change keeps everything, settings survive a restart
app.host.set("10.0.0.5")
lines = list(app.lines)
app.toggle_theme()
root.update()
assert app.theme == "light" and app.lines == lines and app.host_entry.get() == "10.0.0.5"
app.close()
root = tk.Tk()
app = gui.App(root, settings=path("s.json"))
assert (app.theme, app.family, app.host.get()) == ("light", "STM32F1", "10.0.0.5")
app.close()

# every language has every text with the same placeholders, and every error of the tools is translated
fields = lambda s: sorted(re.findall(r"\{\w+\}", s))
for lang, t in gui.TEXTS.items():
    assert t.keys() == gui.TEXTS["en"].keys(), lang
    assert all(fields(v) == fields(gui.TEXTS["en"][k]) for k, v in t.items()), lang
    assert lang == "en" or all(fields(v) == fields(en) for en, v in gui_texts.ERRORS[lang].items()), lang


def messages(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value
    elif isinstance(node, ast.JoinedStr):
        yield "".join(v.value if isinstance(v, ast.Constant) else "7F" for v in node.values)
    elif isinstance(node, ast.IfExp):
        yield from messages(node.body)
        yield from messages(node.orelse)
    elif isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "get":
        yield from messages(node.args[1])


found = set(stm8.STATUS.values())
for name in ("stm8", "stm32", "gui"):
    with open(os.path.join(here, "..", "..", "tools", name + ".py"), encoding="utf-8") as f:
        for n in ast.walk(ast.parse(f.read())):
            if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "Error":
                found.update(messages(n.args[0]))
            elif isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "_until":
                found.update(messages(n.args[3]))
assert len(found) > 25
for lang in gui_texts.ERRORS:
    for m in found:
        assert gui_texts.translate_error(lang, m) != m, (lang, m)

# all languages fit at the smallest window size, and the choice survives a restart
root = tk.Tk()
app = gui.App(root, settings=path("l.json"))
assert gui.LANG == "en"
root.geometry(f"{app.px(560)}x{app.px(660)}")


def overflowing(w):
    bad = []
    for c in w.winfo_children():
        if isinstance(c, gui.Button) and c.font.measure(c.text) > c.winfo_width() - app.px(12):
            bad.append(c.text)
        if isinstance(c, tk.Label) and not c.cget("wraplength") and c is not app.file_name and \
                c.winfo_ismapped() and c.winfo_reqwidth() > c.winfo_width():
            bad.append(c.cget("text"))
        bad += overflowing(c)
    return bad


for i, lang in enumerate(gui.TEXTS):
    app.choose_language(i)
    app.load_file(path("c.hex"))
    for family in gui.CHIPS:
        app.choose_family(family)
        root.update()
        root.update()
        assert app.lang_box.get() == gui.TEXTS[lang]["language"] and not overflowing(root), (lang, overflowing(root))
app.choose_language(list(gui.TEXTS).index("tr"))
app.load_file(path("x.hex"))
assert "1. satır" in app.message, app.message
root.update()
assert app.log_box.yview()[1] == 1  # the newest line is visible
app.close()
root = tk.Tk()
app = gui.App(root, settings=path("l.json"))
assert gui.LANG == "tr" and app.message == "Hazır"
app.close()
swim.p.stdin.close()
swim.p.wait(5)
print("GUI test passed")
