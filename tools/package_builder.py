# Halim Jarrar, 2026. GPL-3.0-or-later.
"""Packages tools/builder_app.py as a standalone program (PyInstaller, bundled
Python and Tk), tests the packaged program (--self-test, --gui-smoke) and
zips it: builder-dist/gbawiki-builder-<windows|linux>.zip."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]


def main():
    out = R / 'builder-dist'
    out.mkdir(exist_ok=True)
    win = sys.platform == 'win32'
    sep = os.pathsep
    extra = []
    if sys.platform.startswith('linux'):     # (a standalone Python keeps Tcl/Tk outside the loader's search path)
        for lib in list((Path(sys.base_prefix) / 'lib').glob('libtcl*.so')) + list((Path(sys.base_prefix) / 'lib').glob('libtk*.so')):
            extra += ['--add-binary', f'{lib}{sep}.']
    subprocess.run([sys.executable, '-m', 'PyInstaller', *extra, '--noconfirm', '--clean', '--windowed', '--onedir',
                    '--name', 'gbawiki-builder', '--distpath', str(out), '--workpath', str(out / 'work'),
                    '--specpath', str(out), '--paths', str(R / 'tools'), '--hidden-import', 'read_wiki',
                    '--add-data', f'{R / "tools" / "sample-pages.xml.bz2"}{sep}.',
                    str(R / 'tools' / 'builder_app.py')], check=True)
    folder = out / 'gbawiki-builder'
    exe = folder / ('gbawiki-builder.exe' if win else 'gbawiki-builder')
    assert exe.is_file(), exe
    shutil.copy2(R / 'LICENSE', folder / 'LICENSE.txt')
    shutil.copy2(R / 'NOTICES.md', folder / 'NOTICES.md')
    (folder / 'README.txt').write_text(
        'gbawiki builder\n\n'
        f'Start {exe.name}. Tick the Wikipedias you want, choose "Full articles" or "Summary and Facts only",\n'
        'choose where to save, and press Build. The builder downloads each Wikipedia from dumps.wikimedia.org\n'
        'and makes its fact file. Copy the files it makes (NAME.inf, .idx, .art, .blk, NAME-000.dat ...)\n'
        'into the folder /gbawiki on your SD card. gbawiki: START+B > Settings > Fact file chooses one.\n\n'
        'Simple English takes a few minutes; big Wikipedias (English, German ...) take hours and need\n'
        'free space for the download and the files.\n\n'
        'Wikipedia text: CC BY-SA 4.0. Fact files you share fall under it too.\n', encoding='utf-8')
    qa = out / 'verification'
    subprocess.run([str(exe), '--self-test', str(qa)], check=True, timeout=600)
    rep = json.loads((qa / 'self-test.json').read_text())
    assert rep['packaged'] and rep['articles'] > 100 and rep['readable'] == rep['articles'] and rep['find_april'], rep
    subprocess.run([str(exe), '--gui-smoke', str(qa)], check=True, timeout=120)
    smoke = json.loads((qa / 'gui-smoke.json').read_text())
    assert smoke['window_created'] and smoke['packaged'], smoke
    name = f'gbawiki-builder-{"windows" if win else "linux"}'
    shutil.make_archive(str(out / name), 'zip', out, 'gbawiki-builder')
    print('packaged', out / (name + '.zip'))


if __name__ == '__main__':
    main()
