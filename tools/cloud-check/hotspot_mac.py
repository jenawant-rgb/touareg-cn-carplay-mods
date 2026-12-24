"""手动比对 Mac 经车载热点访问私有云的结果。不记录网络标识。"""
import re
import subprocess
from datetime import datetime


def run(*args):
    return subprocess.check_output(args, text=True, timeout=10,
                                   stderr=subprocess.DEVNULL).strip()


def gateway(interface):
    summary = run('/usr/sbin/ipconfig', 'getsummary', interface)
    if not re.search(r'LinkStatusActive\s*:\s*TRUE', summary):
        raise ValueError
    router = run('/usr/sbin/ipconfig', 'getoption', interface, 'router')
    local = run('/usr/sbin/ipconfig', 'getifaddr', interface)
    if not router or not local:
        raise ValueError
    return router, local


def probe(interface, baseline):
    if gateway(interface) != baseline:
        return '网关变化，停止测试'
    try:
        body = run('/usr/bin/curl', '-q', '--noproxy', '*', '--interface',
                   'if!' + interface, '--max-time', '7', '-fsS',
                   'https://mytouareg.ishere.cn/api/ready')
    except subprocess.CalledProcessError as error:
        return f'访问失败，curl 错误码 {error.returncode}'
    if gateway(interface) != baseline:
        return '检测中网关变化，结果无效'
    if body != '{"ok":true}':
        return '响应异常'
    return '网关一致，云端可达'


def main():
    ports = run('/usr/sbin/networksetup', '-listallhardwareports')
    interface = re.search(r'Hardware Port: Wi-Fi\nDevice: (en\d+)', ports)
    if not interface:
        print('找不到 Wi-Fi 接口')
        return
    wifi = interface.group(1)
    baseline = gateway(wifi)
    for stage in ('当前基线', '复测', '再次复测'):
        if stage != '当前基线':
            input(stage + '确认仍连接车载热点再按回车，Ctrl+C 退出 ')
        result = probe(wifi, baseline)
        print(datetime.now().strftime('%H:%M:%S'), stage, result)
        if result != '网关一致，云端可达':
            break


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, subprocess.SubprocessError):
        print('无法确认 Wi-Fi 网关，停止检测。请检查车载热点是否仍连接。')
    except (EOFError, KeyboardInterrupt):
        print('检测结束')
