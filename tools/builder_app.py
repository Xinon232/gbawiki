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

VERSION = '1.1.2'
# The multistream dump (the same articles, in small independent bz2 streams) and its index: the workers
# unpack the streams in parallel, and the build reads the dump while it downloads.
DUMP = 'https://dumps.wikimedia.org/{c}wiki/latest/{c}wiki-latest-pages-articles-multistream.xml.bz2'
INDEX = 'https://dumps.wikimedia.org/{c}wiki/latest/{c}wiki-latest-pages-articles-multistream-index.txt.bz2'
CONNECTIONS = 2   # (dumps.wikimedia.org slows each connection down; two at once roughly double the speed)
# (code, name): Wikipedias in scripts gbawiki's font has (Latin, Greek, Cyrillic, Devanagari)
WIKIS = [
    ('simple', 'Simple English'), ('en', 'English'), ('de', 'German'), ('fr', 'French'), ('es', 'Spanish'),
    ('it', 'Italian'), ('pt', 'Portuguese'), ('nl', 'Dutch'), ('pl', 'Polish'), ('sv', 'Swedish'),
    ('da', 'Danish'), ('no', 'Norwegian'), ('fi', 'Finnish'), ('cs', 'Czech'), ('hu', 'Hungarian'),
    ('ro', 'Romanian'), ('tr', 'Turkish'), ('ca', 'Catalan'), ('id', 'Indonesian'), ('vi', 'Vietnamese'),
    ('el', 'Greek'), ('ru', 'Russian'), ('uk', 'Ukrainian'), ('bg', 'Bulgarian'), ('sr', 'Serbian'),
    ('hi', 'Hindi'), ('mr', 'Marathi'),
]
CARD = 0.47      # card size / dump size (Simple English: 392 MB multistream dump -> 184 MB)
CARD_BY = {'en': 0.44}   # measured: English 27.1 GB dump -> 11.85 GB (more markup in the dump)


def card_ratio(code):
    return CARD_BY.get(code, CARD)
CARD_INTRO = 0.11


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


class Download:
    """URL into DEST over CONNECTIONS connections at once, each fetching its own part of the file. The file
    is DEST.part until done; DEST.part.json remembers each part's progress, so a stopped download goes on
    where it stopped. wait(a, b, stop) lets the build read bytes a..b as soon as they are there."""

    def __init__(self, url, dest, conns=CONNECTIONS):
        self.url, self.dest, self.conns = url, Path(dest), conns
        self.part = self.dest.with_name(self.dest.name + '.part')
        self.meta = self.dest.with_name(self.dest.name + '.part.json')
        self.cv = threading.Condition()
        self.error = None
        self.threads = []
        self.segs = []
        self.total = 0

    def start(self, stop):
        r = urllib.request.urlopen(urllib.request.Request(self.url, method='HEAD', headers={'User-Agent': 'gbawiki-builder'}),
                                   timeout=60, context=TLS)
        self.total = int(r.headers.get('Content-Length', 0))
        ranges = r.headers.get('Accept-Ranges', '') == 'bytes' and self.total > 0
        try:
            m = json.loads(self.meta.read_text())
            if m['url'] != self.url or m['total'] != self.total or not ranges or self.part.stat().st_size != self.total:
                raise ValueError
            self.segs = m['segs']
        except Exception:
            n = self.conns if ranges else 1
            with open(self.part, 'wb') as f:
                if self.total:
                    f.truncate(self.total)
            step = -(-self.total // n) if self.total else 0
            self.segs = [[i * step, min(self.total, (i + 1) * step) if self.total else 0, 0] for i in range(n)]
            self.save()
        for i, (lo, hi, done) in enumerate(self.segs):
            if not hi or lo + done < hi:
                t = threading.Thread(target=self.fetch, args=(i, stop, ranges), daemon=True)
                t.start()
                self.threads.append(t)

    def save(self):
        self.meta.write_text(json.dumps({'url': self.url, 'total': self.total, 'segs': self.segs}))

    def fetch(self, i, stop, ranges):
        tries = 0
        while True:
            lo, hi, done = self.segs[i]
            if hi and lo + done >= hi:
                return
            try:
                h = {'User-Agent': 'gbawiki-builder'}
                if ranges:
                    h['Range'] = f'bytes={lo + done}-{hi - 1}'
                with urllib.request.urlopen(urllib.request.Request(self.url, headers=h), timeout=60, context=TLS) as r, \
                        open(self.part, 'r+b') as f:
                    if ranges and r.status != 206:
                        raise RuntimeError('the server sent the whole file instead of a part')
                    f.seek(lo + done)
                    last = time.time()
                    while True:
                        if stop():
                            raise KeyboardInterrupt('cancelled')
                        b = r.read(1 << 18)
                        if not b:
                            break
                        f.write(b)
                        f.flush()
                        with self.cv:
                            self.segs[i][2] += len(b)
                            if not self.total:
                                self.segs[i][1] = self.segs[i][2]
                            self.cv.notify_all()
                        if time.time() - last > 2:
                            with self.cv:
                                self.save()
                            last = time.time()
                with self.cv:
                    self.save()
                if not ranges or self.segs[i][0] + self.segs[i][2] >= hi:
                    return
                raise RuntimeError('the connection ended early')
            except KeyboardInterrupt as ex:
                with self.cv:
                    self.error = self.error or ex
                    self.save()
                    self.cv.notify_all()
                return
            except Exception as ex:
                tries += 1
                if tries > 5:
                    with self.cv:
                        self.error = self.error or ex
                        self.save()
                        self.cv.notify_all()
                    return
                time.sleep(2 * tries)

    def have(self):
        with self.cv:
            return sum(s[2] for s in self.segs)

    def complete(self):
        with self.cv:
            return all(s[1] and s[2] >= s[1] - s[0] for s in self.segs) if self.total else \
                all(not t.is_alive() for t in self.threads) and self.error is None

    def upto(self, a):
        """How far the bytes from a on are there without a gap."""
        pos = a
        for lo, hi, done in self.segs:
            if lo <= pos < (hi or lo + done):
                if pos >= lo + done:
                    return pos
                pos = lo + done
                if lo + done < hi:
                    return pos
        return pos

    def wait(self, a, b, stop):
        with self.cv:
            while self.upto(a) < b:
                if self.error:
                    raise self.error if isinstance(self.error, KeyboardInterrupt) else RuntimeError(f'The download stopped ({self.error}). Press Build again: it goes on where it stopped.')
                if stop():
                    raise KeyboardInterrupt('cancelled')
                if self.total == 0 and all(not t.is_alive() for t in self.threads):
                    return
                self.cv.wait(0.5)

    def join(self, stop):
        for t in self.threads:
            while t.is_alive():
                if stop():
                    raise KeyboardInterrupt('cancelled')
                t.join(0.5)
        if self.error:
            raise self.error if isinstance(self.error, KeyboardInterrupt) else RuntimeError(f'The download stopped ({self.error}). Press Build again: it goes on where it stopped.')

    def finish(self, keep):
        """Done: the file becomes DEST (keep) or is deleted."""
        self.meta.unlink(missing_ok=True)
        if keep:
            self.part.replace(self.dest)
        else:
            remove(self.part)


def remove(path, say=None):
    for _ in range(10):        # (Windows: a virus scanner may still hold the file a moment)
        try:
            Path(path).unlink(missing_ok=True)
            return True
        except OSError:
            time.sleep(1)
    if say:
        say(f'Could not delete {Path(path).name}; you can delete it yourself.')
    return False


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


def build_one(dump, out, fname, label, intro, log, stop, jobs=None, index=None, ready=None, size=0):
    a = types.SimpleNamespace(dump=str(dump), out=str(out), name=fname, intro=intro, limit=0,
                              jobs=jobs or max(1, os.cpu_count() or 2), no_dict=False, label=label,
                              index=str(index) if index else None, ready=ready, size=size)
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
                sizes[code]['text'] = (f'download {gb(n)}, about {gb(n * card_ratio(code))} on the SD card ({gb(n * CARD_INTRO)} summaries only)'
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
        card = sum(info.get(c, (0,))[0] * (CARD_INTRO if intro.get() else card_ratio(c)) for c in chosen)
        total['text'] = (f'{len(chosen)} chosen: download {gb(n)}, about {gb(card)} on the SD card' if chosen else 'Nothing chosen.')

    def sizes_thread():
        for code, _ in WIKIS:
            n, when = head(code)
            q.append(('size', (code, n, when)))

    def run(jobs):
        """jobs: [(code, name, dump path or None)]"""
        out = Path(folder.get())
        made, copy, names = [], [], []
        try:
            out.mkdir(parents=True, exist_ok=True)
            for k, (code, name, own_dump) in enumerate(jobs):
                when = info.get(code, (0, None))[1]
                fname, label = edition(code, name, intro.get(), when)
                tag = f'{name} ({k + 1} of {len(jobs)})'
                index = None
                dl = None
                if own_dump:
                    dump = Path(own_dump)
                    idx = dump.with_name(dump.name.replace('.xml.bz2', '-index.txt.bz2'))
                    index = idx if 'multistream' in dump.name and idx.exists() else None
                else:
                    dump = out / f'{code}wiki-latest-pages-articles-multistream.xml.bz2'
                    index = out / f'{code}wiki-latest-pages-articles-multistream-index.txt.bz2'
                    if not index.exists():
                        say(f'Downloading the index of {name} Wikipedia...')
                        download(INDEX.format(c=code), index, lambda d, t: None, lambda: state['stop'])
                    if not dump.exists():
                        need = info.get(code, (0,))[0] * (1 + card_ratio(code))
                        free = shutil.disk_usage(out).free
                        if need and free < need:
                            raise RuntimeError(f'Not enough space for {name}: it needs about {gb(need)}, {gb(free)} are free in {out}.')
                        dl = Download(DUMP.format(c=code), dump)
                        dl.start(lambda: state['stop'])
                        say(f'Downloading and building {label} at the same time...')
                if dl is None:
                    say(f'Building {label}...')
                t1 = time.time()
                stopper = threading.Event()

                def watch(tag=tag, t1=t1, dl=dl):
                    while not stopper.is_set():
                        f = build_wiki.read_fraction()
                        el = time.time() - t1
                        left = f'{(el / f - el) / 60:.0f} min left' if f > 0.02 else ''
                        if dl is not None and not dl.complete():
                            got = dl.have()
                            text = (f'{tag}: downloading {gb(got)} of {gb(dl.total)} ({gb(got / max(1, el))}/s), '
                                    f'built {f * 100:.0f} %')
                        elif build_wiki.FINISHING:
                            text = f'{tag}: every article read; making the search index (this takes a while)...'
                        else:
                            text = f'{tag}: building, {f * 100:.0f} % {left}'
                        q.append(('bar', (f, text)))
                        time.sleep(1)
                threading.Thread(target=watch, daemon=True).start()
                try:
                    if dl is not None:
                        files = build_one(dl.part, out, fname, label, intro.get(), say, lambda: state['stop'],
                                          index=index, ready=dl.wait, size=dl.total)
                        dl.join(lambda: state['stop'])
                    else:
                        files = build_one(dump, out, fname, label, intro.get(), say, lambda: state['stop'], index=index)
                finally:
                    stopper.set()
                made.append(label)
                dats = sorted(f.name for f in files if f.suffix == '.dat')
                names.append(fname)
                copy.append(f'{fname}.inf, {fname}.idx, {fname}.art, {fname}.blk and '
                            + (dats[0] if len(dats) == 1 else f'{dats[0]} to {dats[-1]} ({len(dats)} files)'))
                if dl is not None:
                    dl.finish(keep=not delete.get())
                elif delete.get() and not own_dump:
                    remove(dump, say)
                if delete.get() and not own_dump and index is not None:
                    remove(index, say)
                q.append(('bar', (1, f'{tag}: done')))
            q.append(('done', f'Done: {", ".join(made)}.\n\nCopy these files from\n{out}\ninto the folder /gbawiki on your SD card '
                              '(make it if it is not there):\n\n' + '\n'.join(copy)
                              + '\n\nWindows hides the .inf ending: '
                              + ', '.join(f'{n}.inf shows as {n}' for n in names) + ' with a gear icon. Copy it too.'))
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


def same_files(a, b):
    fa, fb = sorted(p.name for p in Path(a).iterdir()), sorted(p.name for p in Path(b).iterdir())
    return fa == fb and all((Path(a) / n).read_bytes() == (Path(b) / n).read_bytes() for n in fa)


def serve(path, delay=0.0):
    """A local HTTP server for PATH with Range support (each 64 KiB sent after DELAY s): (url, server)."""
    import http.server
    data = Path(path).read_bytes()

    class H(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def head(self):
            rng = self.headers.get('Range')
            lo, hi = 0, len(data) - 1
            if rng:
                a, b = rng.split('=')[1].split('-')
                lo, hi = int(a), int(b) if b else len(data) - 1
            self.send_response(206 if rng else 200)
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(hi - lo + 1))
            self.end_headers()
            return lo, hi

        def do_HEAD(self):
            self.head()

        def do_GET(self):
            lo, hi = self.head()
            try:
                for i in range(lo, hi + 1, 65536):
                    time.sleep(delay)
                    self.wfile.write(data[i:min(hi + 1, i + 65536)])
            except (BrokenPipeError, ConnectionResetError):
                pass

    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{srv.server_address[1]}/dump', srv


def self_test(d):
    import read_wiki
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    out = d / 'edition'
    files = build_one(HERE / 'sample-pages.xml.bz2', out, 'testwiki', 'Test Wikipedia', False, lambda s: None, lambda: False, jobs=2)
    # the multistream path: the same files, read straight from the file and while it downloads
    ms, idx = d / 'sample-ms.xml.bz2', d / 'sample-ms-index.txt.bz2'
    build_wiki.make_multistream(HERE / 'sample-pages.xml.bz2', ms, idx, per=20)
    build_one(ms, d / 'ms', 'testwiki', 'Test Wikipedia', False, lambda s: None, lambda: False, jobs=2, index=idx)
    url, srv = serve(ms, delay=0.1)
    got = d / 'dl' / 'sample-ms.xml.bz2'
    got.parent.mkdir(exist_ok=True)
    first = Download(url, got)                     # stopped part way, then started again: goes on
    t_stop = time.time() + 0.4
    first.start(lambda: time.time() > t_stop)
    try:
        first.join(lambda: False)
    except KeyboardInterrupt:
        pass
    part_before = sum(s[2] for s in json.loads(first.meta.read_text())['segs'])
    dl = Download(url, got)
    dl.start(lambda: False)
    t0 = time.time()
    build_one(dl.part, d / 'piped', 'testwiki', 'Test Wikipedia', False, lambda s: None, lambda: False, jobs=2, index=idx,
              ready=dl.wait, size=dl.total)
    dl.join(lambda: False)
    dl.finish(keep=True)
    srv.shutdown()
    w = read_wiki.Wiki(out, 'testwiki')
    ok = 0
    for aid in range(w.articles):
        title, links, secs = w.record(aid)
        if secs and any(w.text(s) for s in secs):
            ok += 1
    hit = w.find(build_wiki.fold('April'), 1)
    rep = {'files': [f.name for f in files], 'articles': w.articles, 'readable': ok, 'label': w.label, 'fold': w.fold,
           'find_april': bool(hit and hit[0][1] == 'April'), 'packaged': bool(getattr(sys, 'frozen', False)),
           'tls_certificates': TLS.cert_store_stats().get('x509_ca', 0),
           'multistream_same': same_files(out, d / 'ms'), 'piped_same': same_files(out, d / 'piped'),
           'download_same': got.read_bytes() == ms.read_bytes(), 'connections': len(dl.segs),
           'resumed_from': part_before, 'download_size': dl.total}
    (d / 'self-test.json').write_text(json.dumps(rep, indent=1))
    print(json.dumps(rep))
    if not (w.articles > 100 and ok == w.articles and rep['find_april'] and w.fold == 2 and rep['multistream_same']
            and rep['piped_same'] and rep['download_same'] and 0 < part_before < dl.total and len(dl.segs) == CONNECTIONS):
        sys.exit(1)


if __name__ == '__main__':
    mp.freeze_support()
    if len(sys.argv) > 2 and sys.argv[1] == '--self-test':
        self_test(sys.argv[2])
    elif len(sys.argv) > 2 and sys.argv[1] == '--gui-smoke':
        app(smoke=sys.argv[2])
    else:
        app()
