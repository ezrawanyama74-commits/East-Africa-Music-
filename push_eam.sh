#!/usr/bin/env bash
set -e
git init -b main 2>/dev/null || git checkout -B main
git add .
git commit -m "Update EAM audio-only PWA with endless feed and auto-sync" || true
git remote remove origin 2>/dev/null || true
git remote add origin [https://github.com/ezrawanyama74-commits/East-Africa-Music-.git](https://github.com/ezrawanyama74-commits/East-Africa-Music-.git)
git push -u origin main
