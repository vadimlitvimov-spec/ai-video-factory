# Новая панель цеха (Studio 11, 17.10.2026)

React 19 + Vite 8 + Tailwind 4 + shadcn и компоненты 21st.dev. Отдаётся studio-сервисом:
`/` — эта панель (controlroom/web-next), `/classic` — старая, `/panel/assets/*` — сборка (immutable).

Сборка и выкладка (от factoryadmin):
  cp -a /opt/video-factory/panel-src /var/tmp/panel-build && cd /var/tmp/panel-build
  npm ci && npx vite build
  sudo python3 deploy.py dist        # копия старой сборки — controlroom/web-next.prev-<UTC>
  (перезапуск сервиса нужен только при правке api.py)

CSP студии строгая (style-src 'self', без внешних шрифтов): шрифт Inter вшит (@fontsource-variable/inter),
стили sonner подключены файлом; <style>, которые вставляют Radix/sonner, браузер блокирует — это безвредно.
