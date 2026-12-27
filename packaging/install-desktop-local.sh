#!/usr/bin/env bash
# Install CADENCE (DAP-01) into the current user's Linux application launcher
# (~/.local/share/applications and ~/.local/share/icons/hicolor).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICONS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor"

mkdir -p "${APPS_DIR}" \
  "${ICONS_DIR}/256x256/apps" \
  "${ICONS_DIR}/512x512/apps" \
  "${ICONS_DIR}/scalable/apps"

cp -f "${REPO_ROOT}/cadence/assets/cadence_256.png" "${ICONS_DIR}/256x256/apps/cadence.png"
cp -f "${REPO_ROOT}/cadence/assets/cadence.png" "${ICONS_DIR}/512x512/apps/cadence.png"
cp -f "${REPO_ROOT}/cadence/assets/cadence.svg" "${ICONS_DIR}/scalable/apps/cadence.svg"

if command -v cadence >/dev/null 2>&1; then
  EXEC_CMD="cadence %U"
else
  PYTHON_BIN="$(command -v python3)"
  EXEC_CMD="env PYTHONPATH=${REPO_ROOT} ${PYTHON_BIN} -m cadence %U"
fi

sed "s|^Exec=.*|Exec=${EXEC_CMD}|" \
  "${REPO_ROOT}/packaging/cadence.desktop" > "${APPS_DIR}/cadence.desktop"
chmod 0644 "${APPS_DIR}/cadence.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "${ICONS_DIR}" >/dev/null 2>&1 || true
fi

echo "Installed CADENCE launcher at ${APPS_DIR}/cadence.desktop"
echo "Exec: ${EXEC_CMD}"
