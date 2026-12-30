"""Drives tools/gui.py against the simulated chips: python test_gui.py <test_swim program>"""
import os, struct, subprocess, sys, tempfile, time
import tkinter as tk

here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.join(here, "..", "..", "tools")]
import gui, stm8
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
assert all(t.keys() == gui.TEXTS["en"].keys() for t in gui.TEXTS.values())
swim.p.stdin.close()
swim.p.wait(5)
print("GUI test passed")
