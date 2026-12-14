# Install the new panel: dist → controlroom/web-next, api.py serves it at / and the classic panel at /classic.
# Run as root on the server: python3 deploy.py <dist_dir>
import pathlib, re, shutil, sys, time

ROOT = pathlib.Path('/opt/video-factory/app/controlroom')
dist = pathlib.Path(sys.argv[1])
stamp = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())

api = ROOT / 'api.py'
src = api.read_text()
if "'/panel/assets/{name}'" not in src:
    shutil.copy2(api, api.with_name(f'api.py.prev-{stamp}'))
    edits = [
        ('import logging\n', 'import logging\nimport re\n'),
        ("        response.headers['Cache-Control']='no-store'\n",
         "        # Hashed bundle files of the new panel never change; everything else stays uncached.\n"
         "        response.headers['Cache-Control']='public, max-age=31536000, immutable' if request.url.path.startswith('/panel/assets/') and response.status_code==200 else 'no-store'\n"),
        ("    @app.get('/')\n    def home():return FileResponse(static/'index.html',media_type='text/html')\n",
         "    # Studio 11 (owner 2026-10-17): the React panel is the main one, the classic panel stays at /classic.\n"
         "    panel=Path(__file__).parent/'web-next'\n"
         "    panel_types={'.js':'text/javascript','.css':'text/css','.woff2':'font/woff2','.woff':'font/woff','.svg':'image/svg+xml','.png':'image/png'}\n\n"
         "    @app.get('/panel/assets/{name}')\n"
         "    def panel_asset(name:str):\n"
         "        path=panel/'assets'/name\n"
         "        if not re.fullmatch(r'[A-Za-z0-9_-][A-Za-z0-9._-]{0,150}',name) or not path.is_file():raise HTTPException(404)\n"
         "        return FileResponse(path,media_type=panel_types.get(path.suffix,'application/octet-stream'))\n\n"
         "    @app.get('/classic')\n"
         "    def classic():return FileResponse(static/'index.html',media_type='text/html')\n\n"
         "    @app.get('/')\n"
         "    def home():\n"
         "        page=panel/'index.html'\n"
         "        return FileResponse(page if page.is_file() else static/'index.html',media_type='text/html')\n"),
    ]
    for old, new in edits:
        if src.count(old) != 1:
            sys.exit(f'api.py: fragment not found once: {old[:60]!r}')
        src = src.replace(old, new)
    api.write_text(src)
    print('api.py patched, backup', f'api.py.prev-{stamp}')
else:
    print('api.py already serves the new panel')

target = ROOT / 'web-next'
fresh = ROOT / f'web-next.new-{stamp}'
shutil.copytree(dist, fresh)
for p in [fresh, *fresh.rglob('*')]:
    p.chmod(0o755 if p.is_dir() else 0o644)
if target.exists():
    target.rename(ROOT / f'web-next.prev-{stamp}')
fresh.rename(target)
print('web-next installed:', sorted(x.name for x in (target / 'assets').iterdir())[:3], '...')
