#!/usr/bin/env bash
set -e
git rm -rf --cached .github/workflows/eam-apk.yml 2>/dev/null || true
git add .
git commit --amend -m "Update EAM audio-only PWA with endless feed and auto-sync" || true
git remote remove origin 2>/dev/null || true
git remote add origin https://github.com/ezrawanyama74-commits/East-Africa-Music-.git
git push -u origin main --force
