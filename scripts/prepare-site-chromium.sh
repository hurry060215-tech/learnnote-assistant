#!/usr/bin/env bash
set -euo pipefail

# Use the Chromium revision selected by npm ci. Hosted runners often
# already have its shared libraries. Probe the actual executable first.
npx --no-install playwright install chromium
probe='const { chromium } = require("playwright"); chromium.launch().then(browser => browser.close()).catch(error => { console.error(error); process.exitCode = 1; });'
if ! node -e "$probe"; then
  npx --no-install playwright install-deps chromium
  node -e "$probe"
fi
