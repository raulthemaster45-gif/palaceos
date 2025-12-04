import json
import os
import sys
import time
import random
import shlex
import re
import math
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog, colorchooser
import subprocess
import platform

FS_FILENAME = "palaceos_fs.json"
BOOT_MSG = [
    "PALACE-OS SIMULATOR v0.1 ",
    "Single-user, single-process. Behold the simple glory. /commands on the right    =====║========>",
]
PROMPT = "PALACE> "

def load_fs():
    if os.path.exists(FS_FILENAME):
        try:
            with open(FS_FILENAME, "r", encoding="utf-8") as f:
                data = json.load(f)
                if isinstance(data, dict) and "files" in data:
                    return data
        except Exception:
            pass
    return {"files": {}, "meta": {"created": time.time()}}


def save_fs(fs):
    with open(FS_FILENAME, "w", encoding="utf-8") as f:
        json.dump(fs, f, indent=2, ensure_ascii=False)



TOKEN_RE = re.compile(r'''
    "(?:[^"\\]|\\.)*"   |   # double quoted string
    [A-Za-z_]\w*        |   # identifiers
    \d+                 |   # integers
    [\+\-\*/%\(\),:=<>] |   # operators and punctuation
    <=|>=|<>             # double-char operators
''', re.VERBOSE)


def tokenize(line):
    parts = TOKEN_RE.findall(line)
    parts = [p.strip() for p in parts if p.strip()]
    return parts


class BasicProgram:
    def __init__(self, source_text, console_print):
        self.console_print = console_print
        self.lines = {}
        for raw in source_text.splitlines():
            s = raw.strip()
            if not s:
                continue
            m = re.match(r'^(\d+)\s+(.*)$', s)
            if m:
                ln = int(m.group(1))
                code = m.group(2).strip()
                self.lines[ln] = code
            else:
                ln = max(self.lines.keys(), default=0) + 10
                self.lines[ln] = s
        self.ordered = sorted(self.lines.items())
        self.line_numbers = [ln for ln, _ in self.ordered]

    def run(self):
        env = {}
        ip_index = 0

        def eval_expr(tokens):
            out_q = []
            op_s = []
            prec = {'+':1, '-':1, '*':2, '/':2, '%':2}
            def apply_op():
                op = op_s.pop()
                if op == '(':
                    return
                b = out_q.pop()
                a = out_q.pop()
                if isinstance(a, str) or isinstance(b, str):
                    if op == '+':
                        out_q.append(str(a) + str(b))
                    else:
                        raise ValueError("Invalid string operation")
                else:
                    if op == '+': out_q.append(a + b)
                    elif op == '-': out_q.append(a - b)
                    elif op == '*': out_q.append(a * b)
                    elif op == '/': out_q.append(a // b if b != 0 else 0)
                    elif op == '%': out_q.append(a % b)
            i = 0
            while i < len(tokens):
                t = tokens[i]
                if t.startswith('"') and t.endswith('"'):
                    out_q.append(bytes(t[1:-1], "utf-8").decode("unicode_escape"))
                elif re.fullmatch(r'\d+', t):
                    out_q.append(int(t))
                elif re.fullmatch(r'[A-Za-z_]\w*', t):
                    out_q.append(env.get(t, 0))
                elif t == '(':
                    op_s.append('(')
                elif t == ')':
                    while op_s and op_s[-1] != '(':
                        apply_op()
                    if op_s and op_s[-1] == '(':
                        op_s.pop()
                elif t in prec:
                    while op_s and op_s[-1] != '(' and prec.get(op_s[-1],0) >= prec[t]:
                        apply_op()
                    op_s.append(t)
                i += 1
            while op_s:
                apply_op()
            if not out_q:
                return 0
            return out_q[-1]

        def find_line_index_for(lineno):
            if lineno in self.line_numbers:
                return self.line_numbers.index(lineno)
            return None

        while 0 <= ip_index < len(self.line_numbers):
            lineno = self.line_numbers[ip_index]
            stmt = self.lines[lineno].strip()
            if stmt.upper().startswith("REM"):
                ip_index += 1
                continue
            toks = tokenize(stmt)
            if not toks:
                ip_index += 1; continue
            head = toks[0].upper()
            try:
                if head == "PRINT":
                    rest = stmt[len("PRINT"):].strip()
                    parts = []
                    cur = ''
                    inq = False
                    for ch in rest:
                        if ch == '"' and not (cur and cur[-1] == '\\'):
                            inq = not inq
                            cur += ch
                        elif ch == ',' and not inq:
                            parts.append(cur.strip()); cur = ''
                        else:
                            cur += ch
                    if cur.strip():
                        parts.append(cur.strip())
                    out = []
                    for p in parts:
                        p_toks = tokenize(p)
                        val = eval_expr(p_toks)
                        out.append(str(val))
                    self.console_print(" ".join(out))
                    ip_index += 1
                elif head == "LET":
                    m = re.match(r'LET\s+([A-Za-z_]\w*)\s*=\s*(.*)$', stmt, re.I)
                    if not m:
                        raise ValueError("Bad LET syntax")
                    var = m.group(1)
                    expr = m.group(2)
                    val = eval_expr(tokenize(expr))
                    env[var] = val
                    ip_index += 1
                elif head == "INPUT":
                    if len(toks) < 2:
                        raise ValueError("Bad INPUT")
                    var = toks[1]
                    
                    v = simpledialog.askstring("INPUT", f"? ", parent=None)
                    try:
                        vv = int(v)
                    except Exception:
                        vv = v
                    env[var] = vv
                    ip_index += 1
                elif head == "GOTO":
                    if len(toks) < 2 or not re.fullmatch(r'\d+', toks[1]):
                        raise ValueError("Bad GOTO")
                    target = int(toks[1])
                    idx = find_line_index_for(target)
                    if idx is None:
                        raise ValueError(f"Line {target} not found")
                    ip_index = idx
                elif head == "IF":
                    try:
                        then_pos = [i for i,t in enumerate(toks) if t.upper() == "THEN"][0]
                    except IndexError:
                        raise ValueError("Missing THEN")
                    cmp_ops = ['=', '<>', '<=', '>=', '<', '>']
                    cmp_pos = None
                    for i,t in enumerate(toks[1:], start=1):
                        if t in cmp_ops:
                            cmp_pos = i
                            break
                    if cmp_pos is None:
                        raise ValueError("Missing comparison")
                    left_t = toks[1:cmp_pos]
                    op = toks[cmp_pos]
                    right_t = toks[cmp_pos+1:then_pos]
                    target = int(toks[then_pos+1]) if then_pos+1 < len(toks) else None
                    if target is None:
                        raise ValueError("Missing target line")
                    lv = eval_expr(left_t)
                    rv = eval_expr(right_t)
                    cond = False
                    if op == '=': cond = (lv == rv)
                    elif op == '<>': cond = (lv != rv)
                    elif op == '<': cond = (lv < rv)
                    elif op == '<=': cond = (lv <= rv)
                    elif op == '>': cond = (lv > rv)
                    elif op == '>=': cond = (lv >= rv)
                    if cond:
                        idx = find_line_index_for(target)
                        if idx is None:
                            raise ValueError(f"Line {target} not found")
                        ip_index = idx
                    else:
                        ip_index += 1
                elif head == "END":
                    break
                else:
                    m = re.match(r'([A-Za-z_]\w*)\s*=\s*(.*)', stmt)
                    if m:
                        var = m.group(1)
                        val = eval_expr(tokenize(m.group(2)))
                        env[var] = val
                        ip_index += 1
                    else:
                        self.console_print(f"(?) Unknown statement at {lineno}: {stmt}")
                        ip_index += 1
            except Exception as e:
                self.console_print("Runtime error: " + str(e))
                break



ORACLE_LINES = [
    "THE PALACE OF THE KINGDOM IS CREATED.",
    "THE KNIGHTS ARE DANCING IN THE BATTLEFIELD.",
    "THE KINGS MESSANGER SPEAKS IN LOOPS.",
    "YOU HAVE FOUND THE SIMPLE TRUTH: KEEP IT SMALL.",
    "REMEMBER: SAVE EARLY, SAVE OFTEN.",
]



def launch_tiny_doom():
    win = tk.Toplevel()
    win.title("Tiny DOOM (Tkinter Edition)")
    WIDTH, HEIGHT = 640, 480
    win.geometry(f"{WIDTH}x{HEIGHT}")
    canvas = tk.Canvas(win, width=WIDTH, height=HEIGHT, bg="black")
    canvas.pack()
    game_map = [
        [1,1,1,1,1,1,1,1],
        [1,0,0,0,0,0,0,1],
        [1,0,1,0,1,0,0,1],
        [1,0,0,0,0,1,0,1],
        [1,0,1,0,0,0,0,1],
        [1,0,0,0,1,0,0,1],
        [1,1,1,1,1,1,1,1]
    ]
    MAP_W = len(game_map[0])
    MAP_H = len(game_map)
    TILE = 64
    px, py = 3.5 * TILE, 3.5 * TILE
    angle = 0
    fov = math.radians(60)
    depth = 8 * TILE

    def draw_frame():
        nonlocal angle
        canvas.delete("all")
        for x in range(0, WIDTH, 2):
            ray_angle = angle - fov/2 + (x / WIDTH) * fov
            dist = 0
            hit = False
            eye_x = math.cos(ray_angle)
            eye_y = math.sin(ray_angle)
            while not hit and dist < depth:
                dist += 2
                test_x = int((px + eye_x * dist) / TILE)
                test_y = int((py + eye_y * dist) / TILE)
                if test_x < 0 or test_x >= MAP_W or test_y < 0 or test_y >= MAP_H:
                    hit = True
                    dist = depth
                else:
                    if game_map[test_y][test_x] == 1:
                        hit = True
            if dist > 0:
                wall_h = int(HEIGHT / (dist / 100))
                shade = max(0, min(255, int(255 - dist / 5)))
                color = f"#{shade:02x}{0:02x}{0:02x}"
                canvas.create_line(
                    x, (HEIGHT - wall_h)//2,
                    x, (HEIGHT + wall_h)//2,
                    fill=color
                )
        win.after(30, draw_frame)

    def move_forward(event=None):
        nonlocal px, py
        nx = px + math.cos(angle) * 10
        ny = py + math.sin(angle) * 10
        if game_map[int(ny/TILE)][int(nx/TILE)] == 0:
            px, py = nx, ny

    def move_backward(event=None):
        nonlocal px, py
        nx = px - math.cos(angle) * 10
        ny = py - math.sin(angle) * 10
        if game_map[int(ny/TILE)][int(nx/TILE)] == 0:
            px, py = nx, ny

    def turn_left(event=None):
        nonlocal angle
        angle -= 0.1

    def turn_right(event=None):
        nonlocal angle
        angle += 0.1

    win.bind("<w>", move_forward)
    win.bind("<s>", move_backward)
    win.bind("<a>", turn_left)
    win.bind("<d>", turn_right)
    win.bind("<Up>", move_forward)
    win.bind("<Down>", move_backward)
    win.bind("<Left>", turn_left)
    win.bind("<Right>", turn_right)
    draw_frame()




class SimplePaint:
    def __init__(self, root):
        self.root = root
        root.title("Simple Paint (Tkinter)")
        root.geometry("900x650")
        root.minsize(600, 400)
        self.bg_color = "white"
        self.brush_color = "#000000"
        self.brush_size = 5
        self.eraser_on = False
        self.strokes = []
        self.current_stroke = []
        self._make_toolbar()
        self._make_canvas()
        self._bind_events()

    def _make_toolbar(self):
        toolbar = tk.Frame(self.root, padx=5, pady=5)
        toolbar.pack(side="left", fill="y")
        self.color_btn = tk.Button(toolbar, text="Color", command=self.choose_color, width=12)
        self.color_btn.pack(pady=(0, 6))
        self.color_display = tk.Canvas(toolbar, width=36, height=24, bg=self.brush_color, bd=1, relief="sunken")
        self.color_display.pack(pady=(0, 10))
        tk.Label(toolbar, text="Brush size:").pack(anchor="w")
        self.size_slider = tk.Scale(toolbar, from_=1, to=50, orient="horizontal", command=self._update_size)
        self.size_slider.set(self.brush_size)
        self.size_slider.pack(fill="x", pady=(0,10))
        self.eraser_btn = tk.Button(toolbar, text="Eraser", command=self.toggle_eraser, width=12)
        self.eraser_btn.pack(pady=(0,6))
        self.undo_btn = tk.Button(toolbar, text="Undo", command=self.undo, width=12)
        self.undo_btn.pack(pady=(0,6))
        self.clear_btn = tk.Button(toolbar, text="Clear", command=self.clear_canvas, width=12)
        self.clear_btn.pack(pady=(0,10))
        self.save_btn = tk.Button(toolbar, text="Save (.ps)", command=self.save_canvas, width=12)
        self.save_btn.pack(pady=(0,6))
        tk.Label(toolbar, text="\nTip:\n- Draw with mouse\n- Eraser uses background color\n- Undo removes last stroke").pack(pady=(10,0))

    def _make_canvas(self):
        canvas_frame = tk.Frame(self.root, bg="gray")
        canvas_frame.pack(side="right", fill="both", expand=True)
        self.canvas = tk.Canvas(canvas_frame, bg=self.bg_color, cursor="cross")
        self.canvas.pack(fill="both", expand=True, padx=8, pady=8)

    def _bind_events(self):
        self.canvas.bind("<ButtonPress-1>", self.on_button_press)
        self.canvas.bind("<B1-Motion>", self.on_paint)
        self.canvas.bind("<ButtonRelease-1>", self.on_button_release)
        self.root.bind("<Control-z>", lambda e: self.undo())
        self.root.bind("<Control-s>", lambda e: self.save_canvas())

    def choose_color(self):
        color = colorchooser.askcolor(initialcolor=self.brush_color, title="Choose brush color")
        if color and color[1]:
            self.brush_color = color[1]
            self.color_display.configure(bg=self.brush_color)
            self.eraser_on = False
            self.eraser_btn.config(relief='raised')

    def _update_size(self, val):
        self.brush_size = int(val)

    def toggle_eraser(self):
        self.eraser_on = not self.eraser_on
        self.eraser_btn.config(relief='sunken' if self.eraser_on else 'raised')

    def on_button_press(self, event):
        self.current_stroke = []
        self.lastx, self.lasty = event.x, event.y

    def on_paint(self, event):
        x, y = event.x, event.y
        color = self.bg_color if self.eraser_on else self.brush_color
        line_id = self.canvas.create_line(
            self.lastx, self.lasty, x, y,
            width=self.brush_size, capstyle="round", smooth=True,
            fill=color
        )
        self.current_stroke.append(line_id)
        self.lastx, self.lasty = x, y

    def on_button_release(self, event):
        if self.current_stroke:
            self.strokes.append(self.current_stroke)

    def undo(self):
        if not self.strokes:
            messagebox.showinfo("Undo", "Nothing to undo.")
            return
        for item in self.strokes.pop():
            self.canvas.delete(item)

    def clear_canvas(self):
        if messagebox.askyesno("Clear", "Clear the entire canvas?"):
            self.canvas.delete("all")
            self.strokes.clear()

    def save_canvas(self):
        filename = filedialog.asksaveasfilename(defaultextension=".ps", filetypes=[("PostScript file", "*.ps")])
        if not filename:
            return
        try:
            self.root.update()
            ps = self.canvas.postscript(colormode='color')
            with open(filename, "w", encoding="utf-8") as f:
                f.write(ps)
            messagebox.showinfo("Saved", "Canvas saved successfully.")
        except Exception as e:
            messagebox.showerror("Save error", str(e))



class PalaceGUI(tk.Tk):
    def __init__(self):
        super().__init__()

        # Safe golden palette (works cross-platform)
        try:
            self.tk.call(
                'tk_setPalette',
                background='goldenrod2',
                foreground='black',
                activeBackground='goldenrod3',
                activeForeground='black',
                highlightColor='black'
            )
        except Exception:
            pass

        # Additionally set some explicit widget defaults so theme is obviously golden
        # without changing any functionality.
        self._gold_bg = 'goldenrod2'
        self._gold_btn_bg = 'goldenrod3'
        self._gold_active = 'goldenrod4'
        self._gold_fg = 'black'

        self.title("PALACE-OS (GUI)")
        self.geometry("1000x600")
        self.fs = load_fs()
        self._make_widgets()
        self.boot_sequence()

    def _make_widgets(self):

        # left frame (give golden background)
        left = tk.Frame(self, bg=self._gold_bg)
        left.pack(side="left", fill="both", expand=True)

        # console should remain dark for readability
        self.console = tk.Text(left, bg='black', fg='white', insertbackground='white')
        self.console.pack(fill='both', expand=True)
        self.console.configure(state='disabled')

        entry_frame = tk.Frame(left, bg=self._gold_bg)
        entry_frame.pack(fill='x')

        # entry with golden background
        self.cmd_entry = tk.Entry(entry_frame, bg='goldenrod1', fg=self._gold_fg, insertbackground=self._gold_fg)
        self.cmd_entry.pack(side='left', fill='x', expand=True)
        self.cmd_entry.bind('<Return>', lambda e: self._on_command())

        tk.Button(entry_frame, text='Run', command=self._on_command,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(side='left')

        # right frame
        right = tk.Frame(self, width=320, bg=self._gold_bg)
        right.pack(side='right', fill='y')

        tk.Label(right, text='Disk Files', bg=self._gold_bg, fg=self._gold_fg).pack()

        # file list with golden background
        self.file_list = tk.Listbox(right, bg='goldenrod1', fg=self._gold_fg)
        self.file_list.pack(fill='both', expand=True)
        self.file_list.bind('<Double-1>', lambda e: self.open_editor_selected())

        btn_frame = tk.Frame(right, bg=self._gold_bg)
        btn_frame.pack(fill='x')
        tk.Button(btn_frame, text='New', command=self.mk_file_gui,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(side='left', padx=2, pady=4)
        tk.Button(btn_frame, text='Edit', command=self.open_editor_selected,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(side='left', padx=2)
        tk.Button(btn_frame, text='Cat', command=self.cat_selected,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(side='left', padx=2)
        tk.Button(btn_frame, text='Run', command=self.run_selected,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(side='left', padx=2)
        tk.Button(btn_frame, text='Delete', command=self.rm_selected,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(side='left', padx=2)

        misc = tk.Frame(right, bg=self._gold_bg)
        misc.pack(fill='x', pady=6)
        tk.Button(misc, text='Save FS', command=self.save_fs_gui,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(fill='x')
        tk.Button(misc, text='Format FS', command=self.format_fs_gui,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(fill='x')
        tk.Button(misc, text='Oracle', command=self.oracle_gui,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(fill='x')
        tk.Button(misc, text='Doom', command=launch_tiny_doom,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(fill='x')
        tk.Button(misc, text='Art', command=self.launch_art,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(fill='x')

        # Terminal button (opens an external system terminal)
        tk.Button(misc, text='Terminal', command=self.open_terminal,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(fill='x')

        tk.Button(misc, text='Exit', command=self.destroy,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(fill='x')
        tk.Button(misc, text='Version', command=lambda: self.console_print("This is version 1.1.1 of Palace OS"),
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(fill='x')

        self.refresh_file_list()

    def console_print(self, *args, sep=' ', end='\n'):
        s = sep.join(str(a) for a in args) + end
        self.console.configure(state='normal')
        self.console.insert('end', s)
        self.console.see('end')
        self.console.configure(state='disabled')

    def boot_sequence(self):
        self.console.configure(state='normal')
        self.console.delete('1.0', 'end')
        self.console.configure(state='disabled')
        for line in BOOT_MSG:
            self.console_print(line)
            self.update()
            time.sleep(0.12)
        self.console_print('\nBooting...')
        time.sleep(0.2)
        self.console_print('\nSuccesfully booted')

    def refresh_file_list(self):
        self.file_list.delete(0, 'end')
        for name in sorted(self.fs['files'].keys()):
            self.file_list.insert('end', name)

    def mk_file_gui(self):
        name = simpledialog.askstring('New file', 'Filename:')
        if not name:
            return
        if name in self.fs['files']:
            messagebox.showinfo('Info', 'File exists.')
            return
        self.fs['files'][name] = ''
        save_fs(self.fs)
        self.refresh_file_list()

    def open_editor_selected(self):
        sel = self.file_list.curselection()
        if not sel:
            messagebox.showinfo('Info', 'Select a file to edit.')
            return
        name = self.file_list.get(sel[0])
        self.open_editor(name)

    def open_editor(self, filename):
        content = self.fs['files'].get(filename, '')
        ed = tk.Toplevel(self)
        ed.title(f"Editor - {filename}")
        txt = tk.Text(ed)
        txt.pack(fill='both', expand=True)
        txt.insert('1.0', content)
        btns = tk.Frame(ed)
        btns.pack(fill='x')
        def do_save():
            self.fs['files'][filename] = txt.get('1.0', 'end').rstrip('\n')
            save_fs(self.fs)
            self.refresh_file_list()
            self.console_print(f"Saved '{filename}'.")
        def do_close():
            do_save()
            ed.destroy()
        tk.Button(btns, text='Save', command=do_save,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(side='left')
        tk.Button(btns, text='Close', command=do_close,
                  bg=self._gold_btn_bg, activebackground=self._gold_active, fg=self._gold_fg).pack(side='left')

    def cat_selected(self):
        sel = self.file_list.curselection()
        if not sel:
            messagebox.showinfo('Info', 'Select a file to view.')
            return
        name = self.file_list.get(sel[0])
        txt = self.fs['files'].get(name, '')
        viewer = tk.Toplevel(self)
        viewer.title(f"{name}")
        t = tk.Text(viewer)
        t.pack(fill='both', expand=True)
        t.insert('1.0', txt)
        t.configure(state='disabled')

    def rm_selected(self):
        sel = self.file_list.curselection()
        if not sel:
            messagebox.showinfo('Info', 'Select a file to delete.')
            return
        name = self.file_list.get(sel[0])
        if messagebox.askyesno('Confirm', f'Delete {name}?'):
            del self.fs['files'][name]
            save_fs(self.fs)
            self.refresh_file_list()
            self.console_print(f"Removed '{name}'.")

    def save_fs_gui(self):
        save_fs(self.fs)
        self.console_print('Saved.')

    def format_fs_gui(self):
        if messagebox.askyesno('Format', "Format disk? This will erase all files."):
            if os.path.exists(FS_FILENAME):
                os.remove(FS_FILENAME)
            self.fs = load_fs()
            save_fs(self.fs)
            self.refresh_file_list()
            self.console_print('Formatted disk (FS reset).')

    def oracle_gui(self):
        self.console_print(random.choice(ORACLE_LINES))

    def run_selected(self):
        sel = self.file_list.curselection()
        if not sel:
            messagebox.showinfo('Info', 'Select a file to run.')
            return
        name = self.file_list.get(sel[0])
        content = self.fs['files'].get(name)
        if content is None:
            messagebox.showinfo('Info', 'No such file.')
            return
        prog = BasicProgram(content, self.console_print)
        prog.run()

    def launch_art(self):
        win = tk.Toplevel(self)
        SimplePaint(win)

    def open_terminal(self):
        system = platform.system()
        try:
            if system == "Windows":
                try:
                    os.startfile("cmd.exe")
                except Exception:
                    subprocess.Popen(["cmd.exe"])
            elif system == "Darwin":  # macOS
                subprocess.Popen(["open", "-a", "Terminal"])
            else:  # Linux / others
                for term in ["x-terminal-emulator", "gnome-terminal", "konsole", "xfce4-terminal", "xterm"]:
                    try:
                        subprocess.Popen([term])
                        return
                    except FileNotFoundError:
                        pass
                messagebox.showerror("Terminal Error", "No terminal emulator found.")
        except Exception as e:
            messagebox.showerror("Terminal Error", str(e))

    def _on_command(self):
        line = self.cmd_entry.get().strip()
        self.cmd_entry.delete(0, 'end')
        if not line:
            return
        self.console_print(PROMPT + line)
        try:
            parts = shlex.split(line)
        except Exception as e:
            self.console_print('Parse error:', e)
            return
        if not parts:
            return
        cmd = parts[0].lower()
        args = parts[1:]
        if cmd in ('exit', 'quit'):
            self.console_print('Goodbye.')
            self.destroy()
        elif cmd == 'ls':
            for name in sorted(self.fs['files'].keys()):
                size = len(self.fs['files'][name].splitlines())
                self.console_print(f"{name:20} {size:6} lines")
        elif cmd == 'cat':
            if not args: self.console_print('Usage: cat <file>')
            else:
                txt = self.fs['files'].get(args[0])
                if txt is None: self.console_print('No such file.')
                else: self.console_print(txt)
        elif cmd == 'edit':
            if not args: self.console_print('Usage: edit <file>')
            else: self.open_editor(args[0])
        elif cmd == 'mk':
            if not args: self.console_print('Usage: mk <file>')
            else:
                name = args[0]
                if name in self.fs['files']:
                    self.console_print('File exists.')
                else:
                    self.fs['files'][name] = ''
                    save_fs(self.fs)
                    self.refresh_file_list()
                    self.console_print('Created.')
        elif cmd == 'rm':
            if not args: self.console_print('Usage: rm <file>')
            else:
                name = args[0]
                if name in self.fs['files']:
                    del self.fs['files'][name]
                    save_fs(self.fs)
                    self.refresh_file_list()
                    self.console_print('Removed.')
                else:
                    self.console_print('No such file.')
        elif cmd == 'save':
            save_fs(self.fs)
            self.console_print('Saved.')
        elif cmd == 'format':
            confirm = simpledialog.askstring('Confirm', "Type 'YES' to confirm format:")
            if confirm == 'YES':
                if os.path.exists(FS_FILENAME):
                    os.remove(FS_FILENAME)
                self.fs = load_fs()
                save_fs(self.fs)
                self.refresh_file_list()
                self.console_print('Formatted disk (FS reset).')
            else:
                self.console_print('Canceled.')
        elif cmd == 'oracle':
            self.oracle_gui()
        elif cmd == 'run':
            if not args: self.console_print('Usage: run <file>')
            else:
                name = args[0]
                content = self.fs['files'].get(name)
                if content is None:
                    self.console_print('No such file.')
                else:
                    prog = BasicProgram(content, self.console_print)
                    prog.run()
        elif cmd == 'reboot':
            self.console_print('Rebooting...')
            time.sleep(0.2)
            self.boot_sequence()
        elif cmd == 'doom':
            launch_tiny_doom()
        elif cmd == 'help':
            self.console_print("Available commands: ls, cat <file>, edit <file>, mk <file>, rm <file>, run <file>, save, format, oracle, reboot, doom, help, exit")
        elif cmd == 'art':
            self.launch_art()
        else:
            self.console_print('Unknown command. Type help.')



def main():
    app = PalaceGUI()
    app.mainloop()

if __name__ == '__main__':
    main()

    
    
#PALACE OS COPYRIGHT© 2025 - OWNERSHIP RAUL BUTA

