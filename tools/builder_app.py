# halimj, 2026. GPL-3.0-or-later.
"""gbawiki builder: makes fact files (editions) for gbawiki from Wikipedia.

Tick the Wikipedias you want, choose full articles or Summary and Facts only
and a folder; it downloads each Wikipedia's latest articles dump from
dumps.wikimedia.org and builds the files to copy into /gbawiki on the SD
card (tools/build_wiki.py does the work).

    gbawiki-builder                     the window
    gbawiki-builder --self-test DIR     builds the bundled sample, reads it back, DIR/self-test.json
    gbawiki-builder --gui-smoke DIR     opens the window and closes it, DIR/gui-smoke.json
"""
import json
import multiprocessing as mp
import os
import shutil
import ssl
import sys
import threading
import time
import types
import urllib.request
from email.utils import parsedate_to_datetime
from pathlib import Path

HERE = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent))
sys.path.insert(0, str(HERE))
import build_wiki  # noqa: E402

VERSION = '1.0.1'
DUMP = 'https://dumps.wikimedia.org/{c}wiki/latest/{c}wiki-latest-pages-articles.xml.bz2'
# (code, name): Wikipedias in scripts gbawiki's font has (Latin, Greek, Cyrillic)
WIKIS = [
    ('simple', 'Simple English'), ('en', 'English'), ('de', 'German'), ('fr', 'French'), ('es', 'Spanish'),
    ('it', 'Italian'), ('pt', 'Portuguese'), ('nl', 'Dutch'), ('pl', 'Polish'), ('sv', 'Swedish'),
    ('da', 'Danish'), ('no', 'Norwegian'), ('fi', 'Finnish'), ('cs', 'Czech'), ('hu', 'Hungarian'),
    ('ro', 'Romanian'), ('tr', 'Turkish'), ('ca', 'Catalan'), ('id', 'Indonesian'), ('vi', 'Vietnamese'),
    ('el', 'Greek'), ('ru', 'Russian'), ('uk', 'Ukrainian'), ('bg', 'Bulgarian'), ('sr', 'Serbian'),
]
CARD = 0.52      # card size / dump size (Simple English: 360 MB -> 183 MB)
CARD_INTRO = 0.12


def gb(n):
    return f'{n / 1e9:.1f} GB' if n >= 1e9 else f'{n / 1e6:.0f} MB'


def edition(code, name, intro, when=None):
    """(file name, label gbawiki shows)."""
    fname = f'{code}wiki' + ('-intro' if intro else '')
    label = f'{name} Wikipedia' + (' (summaries)' if intro else '') + (f', {when:%b %Y}' if when else '')
    return fname, label[:47]


def _tls():
    """HTTPS trust: certifi's certificates when bundled (macOS Pythons do not use the system's), else the default."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


TLS = _tls()


def head(code):
    """(size in bytes, date) of a Wikipedia's latest dump, or (0, None)."""
    try:
        r = urllib.request.urlopen(urllib.request.Request(DUMP.format(c=code), method='HEAD',
                                                          headers={'User-Agent': 'gbawiki-builder'}), timeout=20, context=TLS)
        when = r.headers.get('Last-Modified')
        return int(r.headers.get('Content-Length', 0)), parsedate_to_datetime(when) if when else None
    except Exception:
        return 0, None


def download(url, dest, progress, stop):
    """Downloads url to dest (continues a .part left by an earlier try); progress(done, total)."""
    part = dest.with_name(dest.name + '.part')
    have = part.stat().st_size if part.exists() else 0
    req = urllib.request.Request(url, headers={'User-Agent': 'gbawiki-builder', **({'Range': f'bytes={have}-'} if have else {})})
    with urllib.request.urlopen(req, timeout=60, context=TLS) as r:
        if have and r.status != 206:
            have = 0
        total = have + int(r.headers.get('Content-Length', 0))
        with open(part, 'ab' if have else 'wb') as f:
            done = have
            while True:
                if stop():
                    raise KeyboardInterrupt('cancelled')
                b = r.read(1 << 20)
                if not b:
                    break
                f.write(b)
                done += len(b)
                progress(done, total)
    part.replace(dest)


def build_one(dump, out, fname, label, intro, log, stop, jobs=None):
    a = types.SimpleNamespace(dump=str(dump), out=str(out), name=fname, intro=intro, limit=0,
                              jobs=jobs or max(1, (os.cpu_count() or 2) - 1), no_dict=False, label=label)
    try:
        return build_wiki.build(a, log=log, stop=stop)
    except BaseException:
        if build_wiki._POOL:
            build_wiki._POOL.terminate()
        raise


# ---------------------------------------------------------------- the window

def app(smoke=None):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    root = tk.Tk()
    root.title(f'gbawiki builder {VERSION}')
    root.minsize(640, 560)
    pad = dict(padx=8, pady=4)
    ttk.Label(root, text='Make fact files for gbawiki', font=('TkDefaultFont', 13, 'bold')).pack(anchor='w', **pad)
    ttk.Label(root, text='Tick the Wikipedias you want. The builder downloads each one from Wikipedia and makes the '
                         'files to copy into the folder /gbawiki on your SD card.', wraplength=620).pack(anchor='w', **pad)

    box = ttk.LabelFrame(root, text='1. Wikipedias')
    box.pack(fill='both', expand=True, **pad)
    canvas = tk.Canvas(box, highlightthickness=0, height=230)
    scroll = ttk.Scrollbar(box, orient='vertical', command=canvas.yview)
    inner = ttk.Frame(canvas)
    inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
    canvas.create_window((0, 0), window=inner, anchor='nw')
    canvas.configure(yscrollcommand=scroll.set)
    canvas.pack(side='left', fill='both', expand=True)
    scroll.pack(side='right', fill='y')
    picks, sizes, info = {}, {}, {}
    for i, (code, name) in enumerate(WIKIS):
        picks[code] = tk.BooleanVar(value=code == 'simple')
        ttk.Checkbutton(inner, text=name, variable=picks[code], command=lambda: update()).grid(row=i, column=0, sticky='w', padx=4)
        sizes[code] = ttk.Label(inner, text='checking size...', foreground='grey')
        sizes[code].grid(row=i, column=1, sticky='w', padx=12)

    opts = ttk.LabelFrame(root, text='2. Articles')
    opts.pack(fill='x', **pad)
    intro = tk.BooleanVar(value=False)
    ttk.Radiobutton(opts, text='Full articles (all sections)', variable=intro, value=False, command=lambda: update()).pack(anchor='w', padx=4)
    ttk.Radiobutton(opts, text='Summary and Facts only (much smaller, for small SD cards)', variable=intro, value=True,
                    command=lambda: update()).pack(anchor='w', padx=4)

    where = ttk.LabelFrame(root, text='3. Save to')
    where.pack(fill='x', **pad)
    folder = tk.StringVar(value=str(Path.home() / 'gbawiki-fact-files'))
    row = ttk.Frame(where)
    row.pack(fill='x', padx=4, pady=2)
    ttk.Entry(row, textvariable=folder).pack(side='left', fill='x', expand=True)
    ttk.Button(row, text='Browse...', command=lambda: folder.set(filedialog.askdirectory(initialdir=folder.get()) or folder.get())).pack(side='left', padx=4)
    delete = tk.BooleanVar(value=True)
    ttk.Checkbutton(where, text='Delete the downloaded Wikipedia files when done', variable=delete).pack(anchor='w', padx=4)

    total = ttk.Label(root, text='')
    total.pack(anchor='w', **pad)
    bar = ttk.Progressbar(root, maximum=1000)
    bar.pack(fill='x', **pad)
    status = ttk.Label(root, text='')
    status.pack(anchor='w', padx=8)
    log = tk.Text(root, height=7, state='disabled')
    log.pack(fill='both', expand=True, **pad)
    buttons = ttk.Frame(root)
    buttons.pack(fill='x', **pad)
    go = ttk.Button(buttons, text='Build')
    go.pack(side='right')
    cancel = ttk.Button(buttons, text='Cancel', state='disabled')
    cancel.pack(side='right', padx=6)
    own = ttk.Button(buttons, text='Use a Wikipedia file I have...')
    own.pack(side='left')
    state = {'stop': False, 'busy': False}
    q = []

    def say(text):
        q.append(('log', text))

    def poll():
        while q:
            kind, v = q.pop(0)
            if kind == 'log':
                log.configure(state='normal')
                log.insert('end', v + '\n')
                log.see('end')
                log.configure(state='disabled')
            elif kind == 'bar':
                bar['value'] = v[0] * 1000
                status['text'] = v[1]
            elif kind == 'size':
                code, n, when = v
                info[code] = (n, when)
                sizes[code]['text'] = (f'download {gb(n)}, about {gb(n * CARD)} on the SD card ({gb(n * CARD_INTRO)} summaries only)'
                                       if n else 'size unknown (no connection?)')
                update()
            elif kind == 'done':
                state['busy'] = False
                go['state'] = own['state'] = 'normal'
                cancel['state'] = 'disabled'
                if v:
                    messagebox.showinfo('gbawiki builder', v)
        root.after(100, poll)

    def update():
        chosen = [c for c in picks if picks[c].get()]
        n = sum(info.get(c, (0,))[0] for c in chosen)
        card = n * (CARD_INTRO if intro.get() else CARD)
        total['text'] = (f'{len(chosen)} chosen: download {gb(n)}, about {gb(card)} on the SD card' if chosen else 'Nothing chosen.')

    def sizes_thread():
        for code, _ in WIKIS:
            n, when = head(code)
            q.append(('size', (code, n, when)))

    def run(jobs):
        """jobs: [(code, name, dump path or None)]"""
        out = Path(folder.get())
        made = []
        try:
            out.mkdir(parents=True, exist_ok=True)
            for k, (code, name, own_dump) in enumerate(jobs):
                when = info.get(code, (0, None))[1]
                fname, label = edition(code, name, intro.get(), when)
                tag = f'{name} ({k + 1} of {len(jobs)})'
                dump = Path(own_dump) if own_dump else out / f'{code}wiki-latest-pages-articles.xml.bz2'
                if not own_dump and not dump.exists():
                    need = info.get(code, (0,))[0] * (1 + CARD)
                    free = shutil.disk_usage(out).free
                    if need and free < need:
                        raise RuntimeError(f'Not enough space for {name}: it needs about {gb(need)}, {gb(free)} are free in {out}.')
                    say(f'Downloading {name} Wikipedia...')
                    t0 = time.time()

                    def prog(done, tot, t0=t0, tag=tag):
                        speed = done / max(1, time.time() - t0)
                        q.append(('bar', (done / max(1, tot), f'{tag}: downloading {gb(done)} of {gb(tot)} ({gb(speed)}/s)')))
                    download(DUMP.format(c=code), dump, prog, lambda: state['stop'])
                say(f'Building {label}...')
                t1 = time.time()
                stopper = threading.Event()

                def watch(tag=tag, t1=t1):
                    while not stopper.is_set():
                        f = build_wiki.read_fraction()
                        el = time.time() - t1
                        left = f'{(el / f - el) / 60:.0f} min left' if f > 0.02 else ''
                        q.append(('bar', (f, f'{tag}: building, {f * 100:.0f} % {left}')))
                        time.sleep(1)
                threading.Thread(target=watch, daemon=True).start()
                try:
                    build_one(dump, out, fname, label, intro.get(), say, lambda: state['stop'])
                finally:
                    stopper.set()
                made.append(label)
                if delete.get() and not own_dump:
                    for _ in range(10):        # (Windows: a virus scanner may still hold the file a moment)
                        try:
                            dump.unlink(missing_ok=True)
                            break
                        except OSError:
                            time.sleep(1)
                    else:
                        say(f'Could not delete {dump.name}; you can delete it yourself.')
                q.append(('bar', (1, f'{tag}: done')))
            q.append(('done', f'Done: {", ".join(made)}.\n\nCopy the files from\n{out}\ninto the folder /gbawiki on your SD card '
                              '(make it if it is not there).'))
        except KeyboardInterrupt:
            say('Cancelled.')
            q.append(('done', None))
        except Exception as ex:
            say(f'Error: {ex}')
            q.append(('done', f'Something went wrong:\n{ex}'))

    def start(jobs):
        if not jobs or state['busy']:
            return
        state.update(stop=False, busy=True)
        go['state'] = own['state'] = 'disabled'
        cancel['state'] = 'normal'
        threading.Thread(target=run, args=(jobs,), daemon=True).start()

    go['command'] = lambda: start([(c, n, None) for c, n in WIKIS if picks[c].get()]) if any(v.get() for v in picks.values()) \
        else messagebox.showinfo('gbawiki builder', 'Tick at least one Wikipedia.')
    cancel['command'] = lambda: state.update(stop=True) or say('Stopping...')

    def own_file():
        p = filedialog.askopenfilename(title='A Wikipedia articles dump (...-pages-articles.xml.bz2)',
                                       filetypes=[('Wikipedia dump', '*.xml.bz2 *.xml'), ('All files', '*')])
        if not p:
            return
        base = Path(p).name.split('-')[0]
        code = base[:-4] if base.endswith('wiki') else base
        name = dict(WIKIS).get(code, code)
        start([(code, name, p)])
    own['command'] = own_file

    threading.Thread(target=sizes_thread, daemon=True).start()
    update()
    root.after(100, poll)
    if smoke:
        def finish():
            root.update()
            out = Path(smoke)
            out.mkdir(parents=True, exist_ok=True)
            (out / 'gui-smoke.json').write_text(json.dumps({'window_created': True, 'wikis': len(WIKIS),
                                                            'packaged': bool(getattr(sys, 'frozen', False))}))
            root.destroy()
        root.after(int(os.environ.get('GBAWIKI_SMOKE_MS', '1500')), finish)
    root.mainloop()


def self_test(d):
    import read_wiki
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    out = d / 'edition'
    files = build_one(HERE / 'sample-pages.xml.bz2', out, 'testwiki', 'Test Wikipedia', False, lambda s: None, lambda: False, jobs=2)
    w = read_wiki.Wiki(out, 'testwiki')
    ok = 0
    for aid in range(w.articles):
        title, links, secs = w.record(aid)
        if secs and any(w.text(s) for s in secs):
            ok += 1
    hit = w.find(build_wiki.fold('April'), 1)
    rep = {'files': [f.name for f in files], 'articles': w.articles, 'readable': ok, 'label': w.label, 'fold': w.fold,
           'find_april': bool(hit and hit[0][1] == 'April'), 'packaged': bool(getattr(sys, 'frozen', False)),
           'tls_certificates': TLS.cert_store_stats().get('x509_ca', 0)}
    (d / 'self-test.json').write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep))
    if not (w.articles > 100 and ok == w.articles and rep['find_april'] and w.fold == 2):
        sys.exit(1)


if __name__ == '__main__':
    mp.freeze_support()
    if len(sys.argv) > 2 and sys.argv[1] == '--self-test':
        self_test(sys.argv[2])
    elif len(sys.argv) > 2 and sys.argv[1] == '--gui-smoke':
        app(smoke=sys.argv[2])
    else:
        app()
