# halimj, 2026. GPL-3.0-or-later.
"""Packages tools/builder_app.py as a standalone program (PyInstaller, bundled
Python and Tk), tests the packaged program (--self-test, --gui-smoke) and
zips it: builder-dist/gbawiki-builder-<windows|linux|macos-apple-silicon|macos-intel>.zip."""
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

R = Path(__file__).resolve().parents[1]


def main():
    out = R / 'builder-dist'
    out.mkdir(exist_ok=True)
    win = sys.platform == 'win32'
    mac = sys.platform == 'darwin'
    sep = os.pathsep
    extra = []
    if sys.platform.startswith('linux'):     # (a standalone Python keeps Tcl/Tk outside the loader's search path)
        for lib in list((Path(sys.base_prefix) / 'lib').glob('libtcl*.so')) + list((Path(sys.base_prefix) / 'lib').glob('libtk*.so')):
            extra += ['--add-binary', f'{lib}{sep}.']
    if mac:
        extra += ['--osx-bundle-identifier', 'io.itch.halimj.gbawiki-builder']
    subprocess.run([sys.executable, '-m', 'PyInstaller', *extra, '--noconfirm', '--clean', '--windowed', '--onedir',
                    '--name', 'gbawiki-builder', '--distpath', str(out), '--workpath', str(out / 'work'),
                    '--specpath', str(out), '--paths', str(R / 'tools'), '--hidden-import', 'read_wiki', '--hidden-import', 'certifi',
                    '--add-data', f'{R / "tools" / "sample-pages.xml.bz2"}{sep}.',
                    str(R / 'tools' / 'builder_app.py')], check=True)
    if mac:                                  # the app bundle, with the licence and instructions beside it
        folder = out / 'gbawiki-builder-macos'
        if folder.exists():
            shutil.rmtree(folder)
        folder.mkdir()
        shutil.move(str(out / 'gbawiki-builder.app'), str(folder / 'gbawiki-builder.app'))
        exe = folder / 'gbawiki-builder.app' / 'Contents' / 'MacOS' / 'gbawiki-builder'
    else:
        folder = out / 'gbawiki-builder'
        exe = folder / ('gbawiki-builder.exe' if win else 'gbawiki-builder')
    assert exe.is_file(), exe
    shutil.copy2(R / 'LICENSE', folder / 'LICENSE.txt')
    shutil.copy2(R / 'NOTICES.md', folder / 'NOTICES.md')
    (folder / 'README.txt').write_text(
        'gbawiki builder\n\n' +
        ('Open gbawiki-builder.app (the first time: right-click it, Open, then Open again; macOS asks\n'
         'because the app is not from the App Store). ' if mac else f'Start {exe.name}. ') + 'Tick the Wikipedias you want, choose "Full articles" or "Summary and Facts only",\n'
        'choose where to save, and press Build. The builder downloads each Wikipedia from dumps.wikimedia.org\n'
        '(over two connections) and builds its fact file while it downloads; a stopped download goes on\n'
        'where it stopped when you press Build again. Copy the files it makes (NAME.inf, .idx, .art, .blk, NAME-000.dat ...)\n'
        'into the folder /gbawiki on your SD card. gbawiki: START+B > Settings > Fact file chooses one.\n\n'
        'Simple English takes a few minutes; big Wikipedias (English, German ...) take hours and need\n'
        'free space for the download and the files.\n\n'
        'Wikipedia text: CC BY-SA 4.0. Fact files you share fall under it too.\n', encoding='utf-8')
    qa = out / 'verification'
    subprocess.run([str(exe), '--self-test', str(qa)], check=True, timeout=600)
    rep = json.loads((qa / 'self-test.json').read_text())
    assert rep['packaged'] and rep['articles'] > 100 and rep['readable'] == rep['articles'] and rep['find_april'], rep
    assert rep['tls_certificates'] > 50, rep          # (HTTPS to dumps.wikimedia.org will be trusted)
    assert rep['multistream_same'] and rep['piped_same'] and rep['download_same'] and rep['connections'] == 2, rep
    subprocess.run([str(exe), '--gui-smoke', str(qa)], check=True, timeout=120)
    smoke = json.loads((qa / 'gui-smoke.json').read_text())
    assert smoke['window_created'] and smoke['packaged'], smoke
    if mac:                                  # ditto keeps the bundle's symlinks, permissions and signature
        name = f'gbawiki-builder-macos-{"apple-silicon" if platform.machine() == "arm64" else "intel"}'
        subprocess.run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', str(folder), str(out / (name + '.zip'))], check=True)
    else:
        name = f'gbawiki-builder-{"windows" if win else "linux"}'
        shutil.make_archive(str(out / name), 'zip', out, 'gbawiki-builder')
    print('packaged', out / (name + '.zip'))


if __name__ == '__main__':
    main()
