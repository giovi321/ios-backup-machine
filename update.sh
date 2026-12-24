#!/bin/bash
# update.sh - One-command updater for iOS Backup Machine
#
# Pulls the latest code from GitHub and runs the installer.
# Must be run as root.
#
# Usage:
#   bash /root/ios-backup-machine/update.sh

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
BLUE='\033[0;34m'
NC='\033[0m'

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"

# Bring the checkout to origin/main.
#
# A plain pull refuses when the history on GitHub was replaced, because the two
# then share no commit, and the device could never update again. In that case the
# current commit is kept on a backup branch and main moves to the new history. The
# checkout stops, changing nothing, if a local edit would be overwritten.
pull_latest() {
    if git rev-parse --quiet --verify origin/main >/dev/null \
            && ! git merge-base HEAD origin/main >/dev/null 2>&1; then
        local backup
        backup="before-update-$(date +%Y%m%d-%H%M%S)"
        echo "  The history on GitHub was replaced. The old one is kept as ${backup}."
        git branch "${backup}" HEAD || return 1
        git checkout --quiet -B main origin/main || return 1
    fi
    git pull --quiet origin main
}

# Set by the web UI, which has no tty: the prompts below would read EOF and take
# the "no" branch, silently turning a requested update into a no-op.
NONINTERACTIVE="${IOSBACKUP_NONINTERACTIVE:-0}"

echo ""
echo -e "${BLUE}╔══════════════════════════════════════════════════════════════╗${NC}"
echo -e "${BLUE}║      iOS Backup Machine - Updater                          ║${NC}"
echo -e "${BLUE}╚══════════════════════════════════════════════════════════════╝${NC}"
echo ""

if [ "$(id -u)" -ne 0 ]; then
    echo -e "${RED}  ✗ This script must be run as root. Try: sudo bash $0${NC}"
    exit 1
fi

if [ ! -d "${REPO_DIR}/.git" ]; then
    echo -e "${RED}  ✗ Not a git repository: ${REPO_DIR}${NC}"
    exit 1
fi

# Show current and available versions
CURRENT_VERSION=$(sed -n 's/^VERSION *= *"\([^"]*\)".*/\1/p' "${REPO_DIR}/app/webui.py" 2>/dev/null || echo "unknown")
echo -e "  Current version: ${CURRENT_VERSION}"

# Pull latest code
echo -e "  ${BLUE}Pulling latest code from GitHub...${NC}"
cd "${REPO_DIR}"
git fetch --quiet origin 2>/dev/null || true

# Check if there are updates
LOCAL=$(git rev-parse HEAD 2>/dev/null)
REMOTE=$(git rev-parse origin/main 2>/dev/null || echo "")

if [ -n "${REMOTE}" ] && [ "${LOCAL}" = "${REMOTE}" ]; then
    echo -e "  ${GREEN}✓ Already up to date (${CURRENT_VERSION}).${NC}"
    echo ""
    if [ "${NONINTERACTIVE}" = "1" ]; then
        echo "  Re-installing anyway (non-interactive)."
    else
        read -rp "  Re-install anyway? [y/N] " answer
        if [[ ! "${answer}" =~ ^[Yy]$ ]]; then
            echo "  Done."
            exit 0
        fi
    fi
fi

pull_latest || {
    echo -e "${RED}  ✗ git pull failed. Check network and repository access.${NC}"
    exit 1
}

NEW_VERSION=$(sed -n 's/^VERSION *= *"\([^"]*\)".*/\1/p' "${REPO_DIR}/app/webui.py" 2>/dev/null || echo "unknown")
echo -e "  ${GREEN}✓ Updated to ${NEW_VERSION}${NC}"

# Show changelog (commits since last installed version)
INSTALLED_VERSION_FILE="/root/iosbackupmachine/.installed_version"
if [ -f "${INSTALLED_VERSION_FILE}" ]; then
    echo ""
    echo -e "  ${BLUE}Recent changes:${NC}"
    git log --oneline -10 "${LOCAL}..HEAD" 2>/dev/null | while IFS= read -r line; do
        echo -e "    ${line}"
    done
    echo ""
fi

# Run installer with skip-version-check flag (we already confirmed above)
echo -e "  ${BLUE}Running installer...${NC}"
echo ""
export IOSBACKUP_SKIP_VERSION_CHECK=1
export IOSBACKUP_NONINTERACTIVE="${NONINTERACTIVE}"
export IOSBACKUP_AUTO_REBOOT="${IOSBACKUP_AUTO_REBOOT:-0}"
exec bash "${REPO_DIR}/install.sh"
