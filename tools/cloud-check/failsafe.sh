#!/bin/ksh
# MH2p ModKit optional startup entry. No install, persist, remount or system configuration.
# Start only from the marked USB drive. Never hold up the normal startup sequence.
case "$0" in
    /fs/usb0_0/failsafe.sh|/fs/usb1_0/failsafe.sh|/fs/sda0/failsafe.sh|/fs/sdb0/failsafe.sh) ;;
    *) exit 0 ;;
esac
root=${0%/*}
[ -f "$root/GARAGE.CHK" ] || exit 0
[ -f "$root/garage_check" ] || exit 0
out="$root/REPORT"
# Exclusive mkdir also prevents rerunning the check after a second start or USB alias.
mkdir "$out" 2>/dev/null || exit 0
log="$out/RESULT.txt"
echo "途锐云车库 | MH2p 只读诊断 v1 · 启动入口已执行" > "$log" || exit 0
(
    trap '' HUP
    # Only write when this USB and its original output directory are still present.
    present() {
        [ -f "$root/GARAGE.CHK" ] && [ -f "$log" ]
    }
    record() {
        present || exit 0
        echo "$1" >> "$log" || exit 0
    }
    mark() {
        stamp=$(date -u '+%Y-%m-%d %H:%M:%S' 2>/dev/null)
        record "$1 车机 UTC：${stamp:-未知}"
    }
    inspect() {
        present || exit 0
        result=$("$root/garage_check" "$1" 2>/dev/null)
        rc=$?
        [ -z "$result" ] || record "$result"
        case "$rc" in
            0) ;;
            126|127) record "辅助程序未启动：检查 USB 执行权限、文件及运行库。" ;;
            *) record "辅助检测中断或超时，未完成项目为未知（状态 $rc）。" ;;
        esac
    }
    mark "开机检测开始"
    if [ -f "$root/ONLINE.ON" ]; then
        online=yes
        record "已选公共联网测试：仅 DNS 和一次 www.baidu.com:443 TCP 连接。"
    else
        online=no
        record "未选择联网测试，本次不主动访问外网。"
    fi
    # The ModKit entry runs before its own persistent modules and the Java services.
    sleep 45
    present || exit 0
    mark "首次检测"
    if [ -f /mnt/ota/modkit/modkit_persist.sh ]; then
        record "发现本项目兼容的 ModKit 启动文件（不能据此确认版本）。"
    fi
    if [ -f /mnt/app/eso/bin/apps/wifi_dev/touareg_netd ]; then
        record "无线控制台文件：存在"
    else
        record "无线控制台文件：未见于默认路径"
    fi
    if [ -f /mnt/app/eso/bin/apps/cluster/cl_render ]; then
        record "仪表增强文件：存在"
    else
        record "仪表增强文件：未见于默认路径"
    fi
    inspect local
    sleep 45
    mark "第二次检测"
    inspect local
    if [ "$online" = yes ]; then inspect online; fi
    record "通信模块型号、独立供电和电瓶静态电流：此接口无法确认。"
    record "车门关好不等于车辆已上锁。缺少数据不代表功能不存在。"
    mark "基础检测结束"
    if [ -f "$root/WATCH.ON" ]; then
        record "观察阶段：仅记录时间与仪表缓存修改时间，不再请求车况或网络。"
        n=0
        while [ "$n" -lt 20 ]; do
            sleep 30
            n=$((n + 1))
            present || exit 0
            mark "观察 $n/20"
            inspect clock
        done
        record "达到观察上限，无法确定之后的休眠时间。"
    fi
    mark "检测结束"
) </dev/null >/dev/null 2>&1 &
exit 0
