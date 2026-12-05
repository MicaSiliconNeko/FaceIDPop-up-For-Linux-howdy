#!/bin/sh
# Face ID 扫脸悬浮窗 —— 安装 / 卸载 / 接 PAM
#
#   sudo ./install.sh              只装文件（不动 PAM）
#   sudo ./install.sh --pam        装文件 + 接进 /etc/pam.d/sudo
#   sudo ./install.sh --uninstall  还原
#   ./install.sh --dry-run         只打印会做什么，不写入
set -eu

PREFIX_BIN=/usr/local/bin
PREFIX_SHARE=/usr/local/share/faceid
PAM_FILE=/etc/pam.d/sudo
PAM_BAK=/root/sudo.pam.bak.faceid
HOOK_CMD="$PREFIX_BIN/faceid-hook"
SRC="$(cd "$(dirname "$0")" && pwd)"

DRY=0
DO_PAM=0
UNINSTALL=0
for a in "$@"; do
    case "$a" in
        --dry-run) DRY=1 ;;
        --pam) DO_PAM=1 ;;
        --uninstall) UNINSTALL=1 ;;
        -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
        *) echo "未知参数: $a" >&2; exit 2 ;;
    esac
done

run() {
    if [ "$DRY" = 1 ]; then
        echo "  [dry-run] $*"
    else
        "$@"
    fi
}

need_root() {
    if [ "$DRY" = 0 ] && [ "$(id -u)" != 0 ]; then
        echo "需要 root：请用 sudo 运行，或先加 --dry-run 预览。" >&2
        exit 1
    fi
}

# ---------------- 卸载 ----------------
if [ "$UNINSTALL" = 1 ]; then
    need_root
    echo "== 还原 PAM =="
    if [ -f "$PAM_BAK" ]; then
        run cp -a "$PAM_BAK" "$PAM_FILE"
        echo "  已从 $PAM_BAK 恢复 $PAM_FILE"
    else
        echo "  没有找到备份，跳过"
    fi
    echo "== 删除文件 =="
    run rm -f "$PREFIX_BIN/faceid_overlay.py" "$PREFIX_BIN/faceid-hook"
    run rm -rf "$PREFIX_SHARE"
    echo "完成。重新登录后生效。"
    exit 0
fi

# ---------------- 安装 ----------------
need_root

echo "== 检查源文件 =="
for f in faceid_overlay.py faceid-hook.sh assets/unlock.wav; do
    [ -e "$SRC/$f" ] || { echo "缺少 $f" >&2; exit 1; }
done
FRAMES=""
for d in frames_combo frames; do
    [ -d "$SRC/assets/$d" ] && FRAMES="$d" && break
done
[ -n "$FRAMES" ] || { echo "缺少 assets/frames 或 assets/frames_combo" >&2; exit 1; }
echo "  使用帧序列: $FRAMES ($(ls "$SRC/assets/$FRAMES" | wc -l) 帧)"

echo "== 复制程序 =="
run install -m 755 "$SRC/faceid_overlay.py" "$PREFIX_BIN/faceid_overlay.py"
run install -m 755 "$SRC/faceid-hook.sh" "$PREFIX_BIN/faceid-hook"

echo "== 复制资源 =="
run mkdir -p "$PREFIX_SHARE"
run rm -rf "$PREFIX_SHARE/$FRAMES"
run cp -r "$SRC/assets/$FRAMES" "$PREFIX_SHARE/"
run cp "$SRC/assets/unlock.wav" "$PREFIX_SHARE/unlock.wav"
# meta.json 里是音效对齐点（check_start_ms），必须一起装
if [ -f "$SRC/assets/meta.json" ]; then
    run cp "$SRC/assets/meta.json" "$PREFIX_SHARE/meta.json"
fi

if [ "$DO_PAM" = 0 ]; then
    echo
    echo "文件已就位，PAM 未改动。验证弹窗："
    echo "  python3 $PREFIX_BIN/faceid_overlay.py --demo"
    echo "确认效果后再接 PAM： sudo $0 --pam"
    exit 0
fi

# ---------------- 接 PAM ----------------
echo "== 接线 PAM =="
[ -f "$PAM_BAK" ] || run cp -a "$PAM_FILE" "$PAM_BAK"

if grep -q "faceid-hook start" "$PAM_FILE"; then
    echo "  已经接过，跳过"
else
    if [ "$DRY" = 1 ]; then
        echo "  [dry-run] 在 @include common-auth 前后各插入一行 pam_exec"
    else
        sed -i "/^@include common-auth/i auth    optional   pam_exec.so quiet $HOOK_CMD start" "$PAM_FILE"
        sed -i "/^@include common-auth/a auth    optional   pam_exec.so quiet $HOOK_CMD stop" "$PAM_FILE"
    fi
fi

echo
echo "== 结果 =="
if [ "$DRY" = 1 ]; then
    echo "  [dry-run] 未实际修改"
else
    grep -n "faceid-hook\|@include common-auth" "$PAM_FILE" | sed 's/^/  /'
    echo
    echo "现在测试： sudo -k && sudo true"
    echo "如果 sudo 卡住或认证失败，用另一个 root 终端执行："
    echo "  cp -a $PAM_BAK $PAM_FILE"
fi
