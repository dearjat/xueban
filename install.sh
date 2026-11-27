#!/usr/bin/env sh
# 安装学伴 XueBan skill
# 用法：./install.sh [dsh|agents|claude|codex|<skills 根目录>] [--force]
#   dsh     → ${DSH_HOME:-~/.dsh}/skills/xueban              （DeepSeek Harness，默认）
#   agents  → ${DSH_AGENTS_HOME:-~/.agents}/skills/xueban
#   claude  → ~/.claude/skills/xueban                        （Claude Code）
#   codex   → ~/.codex/skills/xueban                         （Codex CLI）
# 学习档案保存在你的学习文件夹（.xueban/）里，不在 skill 目录中，重装不会影响档案。
set -eu

TARGET="dsh"
FORCE=0
for arg in "$@"; do
  case "$arg" in
    --force|-f) FORCE=1 ;;
    *) TARGET="$arg" ;;
  esac
done

SRC="$(cd "$(dirname "$0")" && pwd)"
case "$TARGET" in
  dsh)    ROOT="${DSH_HOME:-$HOME/.dsh}/skills" ;;
  agents) ROOT="${DSH_AGENTS_HOME:-$HOME/.agents}/skills" ;;
  claude) ROOT="$HOME/.claude/skills" ;;
  codex)  ROOT="$HOME/.codex/skills" ;;
  *)      ROOT="$TARGET" ;;
esac
DEST="$ROOT/xueban"

if [ -d "$DEST" ] && [ "$(cd "$DEST" && pwd)" = "$SRC" ]; then
  echo "当前目录就是安装位置：$DEST"
  exit 0
fi

if [ -e "$DEST" ]; then
  if [ "$FORCE" -ne 1 ]; then
    echo "目标已存在：$DEST"
    echo "加 --force 覆盖更新（你的学习档案不在这里，不受影响）。"
    exit 1
  fi
  rm -rf "$DEST"
fi

mkdir -p "$DEST"
for item in SKILL.md scripts references assets LICENSE; do
  if [ ! -e "$SRC/$item" ]; then
    echo "缺少 $item：请在仓库根目录运行本脚本。" >&2
    exit 1
  fi
  cp -R "$SRC/$item" "$DEST/"
done
chmod +x "$DEST/scripts/xueban.py" 2>/dev/null || true

echo "✅ 已安装到：$DEST"
echo "DeepSeek Harness 会自动发现新 skill：打开学习文件夹，输入 /xueban 或直接说「考考我」。"
