#!/bin/bash
# Проверка раздела «Генерация изображений»: служба запущена и отвечает напрямую (без студии).
set -e
systemctl is-active video-factory-images
curl -fsS --max-time 10 http://127.0.0.1:8895/api/images/health
echo
