#!/bin/sh
# faceid-hook —— 由 pam_exec 调用，负责在 PAM 认证前后开关悬浮窗
# 用法: faceid-hook start|stop
#
# 注意三点：
#  1. pam_exec 默认以调用者的「真实 uid」运行本脚本，对 sudo 而言就是普通人，
#     正好够访问 /run/user/$UID 下的会话资源。
#  2. Wayland socket 是 **socket** 不是普通文件，判断要用 -S，用 -f 永远为假。
#  3. 本脚本只负责"开关窗"，不判断认证成败 —— pam_exec 也拿不到结果。
#     想要区分成功/失败，得从 journal 里读 pam_howdy 的日志（见 README 的"结果驱动"节，
#     该功能目前已移除，代码留在 git 历史的 memory 记录里）。

set -u

OVERLAY="${OVERLAY:-/usr/local/bin/faceid_overlay.py}"
PYTHON="${PYTHON:-/usr/bin/python3}"

UID_NOW="$(id -u)"
RUNTIME="/run/user/${UID_NOW}"
PIDFILE="${RUNTIME}/faceid-overlay.pid"
LOGFILE="${RUNTIME}/faceid-overlay.log"

log() {
    printf '%s %s\n' "$(date '+%H:%M:%S')" "$*" >>"$LOGFILE" 2>/dev/null || true
}

discover_env() {
    wl="$(ls "$RUNTIME" 2>/dev/null | grep -m1 '^wayland-[0-9]\+$' || true)"
    if [ -n "$wl" ]; then
        XDG_RUNTIME_DIR="$RUNTIME"
        WAYLAND_DISPLAY="$wl"
        QT_QPA_PLATFORM="wayland"
        export XDG_RUNTIME_DIR WAYLAND_DISPLAY QT_QPA_PLATFORM
    elif [ -S "/tmp/.X11-unix/X0" ]; then
        DISPLAY=":0"
        QT_QPA_PLATFORM="xcb"
        export DISPLAY QT_QPA_PLATFORM
    else
        return 1
    fi
    if [ -S "${RUNTIME}/bus" ]; then
        DBUS_SESSION_BUS_ADDRESS="unix:path=${RUNTIME}/bus"
        export DBUS_SESSION_BUS_ADDRESS
    fi
    return 0
}

is_running() {
    [ -f "$PIDFILE" ] || return 1
    pid="$(cat "$PIDFILE" 2>/dev/null || true)"
    [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null
}

case "${1:-}" in
start)
    discover_env || { log "没有图形会话，跳过"; exit 0; }
    is_running && exit 0                       # 已经在显示，不重复开

    # setsid：脱离 pam_exec 的会话/进程组，否则 PAM 收尾时会把它带走
    # FACEID_PIDFILE：交给 overlay 自己退出时清理（它要等音效播完才飞出去）
    FACEID_PIDFILE="$PIDFILE" setsid "$PYTHON" "$OVERLAY" </dev/null >>"$LOGFILE" 2>&1 &
    echo $! >"$PIDFILE"

    sleep 0.25
    if kill -0 "$(cat "$PIDFILE" 2>/dev/null)" 2>/dev/null; then
        log "已启动 pid=$(cat "$PIDFILE") platform=${QT_QPA_PLATFORM:-?} display=${WAYLAND_DISPLAY:-${DISPLAY:-?}}"
    else
        log "启动后立刻退出，见上方 stderr"
        rm -f "$PIDFILE" 2>/dev/null || true
    fi
    ;;
stop)
    # 只发 SIGTERM，不等待、不 SIGKILL、也不删 pidfile：
    # overlay 收到后会把音效放完、整块飞出屏幕，退出时自己清 pidfile。
    # 老写法等 1 秒就 KILL，那声"叮"必然被切断。
    if [ -f "$PIDFILE" ]; then
        pid="$(cat "$PIDFILE" 2>/dev/null || true)"
        [ -n "$pid" ] && kill -TERM "$pid" 2>/dev/null || true
    fi
    ;;
*)
    exit 0
    ;;
esac

exit 0
