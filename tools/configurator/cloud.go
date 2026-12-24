// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
// Copyright (c) 2026 a78c7 (https://github.com/a78c7/touareg-cn-carplay-mods)
// Licensed under PolyForm Noncommercial 1.0.0 + LICENSE.ADDITIONAL-TERMS.md

package main

// 云·途锐 endpoint configuration for VW_CloudProbe. The configurator writes
// the per-device URL and DEVICE_KEY straight into probe.conf on the USB drive;
// the key is never embedded in this repository or printed to the console.

import (
	"errors"
	"fmt"
	"net"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

type cloudReq struct {
	URL       string `json:"url"`
	DeviceKey string `json:"deviceKey"`
}

type cloudState struct {
	URL        string `json:"url"`
	DeviceKey  string `json:"deviceKey"`
	Configured bool   `json:"configured"`
}

func (p pkg) cloudConfPath() string {
	return filepath.Join(p.modPath("VW_CloudProbe"), "Update", "probe.conf")
}

// normalizeCloudURL turns the operator-entered address into the host/port
// fields understood by cloudprobe.c. Only an HTTPS origin is accepted: the
// device key travels in the Authorization header, and cloudprobe's TLS path
// is the verified deployment path.
func normalizeCloudURL(raw string) (host string, port int, err error) {
	s := strings.TrimSpace(raw)
	if s == "" {
		return "", 0, errors.New("请填写云·途锐的云端地址（例如 https://garage.example.com）")
	}
	if strings.ContainsAny(s, "\r\n\t") || strings.ContainsAny(s, " \u3000") {
		return "", 0, errors.New("云端地址不能包含空格或换行")
	}
	if !strings.Contains(s, "://") {
		s = "https://" + s
	}
	u, perr := url.Parse(s)
	if perr != nil || !strings.EqualFold(u.Scheme, "https") {
		return "", 0, errors.New("云端地址需为 https:// 开头的 HTTPS 源站")
	}
	if u.User != nil {
		return "", 0, errors.New("云端地址不要包含账号或密码")
	}
	if u.RawQuery != "" || u.Fragment != "" {
		return "", 0, errors.New("云端地址只填 HTTPS 源站，不要带查询参数或 # 片段")
	}
	if u.Path != "" && u.Path != "/" {
		return "", 0, errors.New("云端地址只填 HTTPS 源站（可带端口），不要带路径")
	}
	host = strings.ToLower(u.Hostname())
	if host == "" || len(host) > 120 {
		return "", 0, errors.New("云端地址的主机名无效")
	}
	if ip := net.ParseIP(host); ip != nil && ip.To4() == nil {
		return "", 0, errors.New("云·途锐上传端目前只支持 IPv4 地址或域名")
	}
	port = 443
	if ps := u.Port(); ps != "" {
		n, e := strconv.Atoi(ps)
		if e != nil || n < 1 || n > 65535 {
			return "", 0, errors.New("云端地址的端口需在 1～65535 之间")
		}
		port = n
	}
	return host, port, nil
}

func normalizeDeviceKey(raw string) (string, error) {
	key := strings.TrimSpace(raw)
	if key == "" {
		return "", errors.New("请填写云·途锐的 DEVICE_KEY（云端 .env 中的设备写入密钥）")
	}
	if len(key) < 32 || len(key) > 256 {
		return "", errors.New("DEVICE_KEY 长度需为 32～256 位（通常为 64 位十六进制）")
	}
	for i := 0; i < len(key); i++ {
		if key[i] < 33 || key[i] > 126 {
			return "", errors.New("DEVICE_KEY 只能包含可见 ASCII 字符，不能含空格或换行")
		}
	}
	return key, nil
}

func validateCloudConfig(c cloudReq) error {
	if _, _, err := normalizeCloudURL(c.URL); err != nil {
		return err
	}
	if _, err := normalizeDeviceKey(c.DeviceKey); err != nil {
		return err
	}
	return nil
}

func readProbeConf(path string) map[string]string {
	out := map[string]string{}
	b, err := os.ReadFile(path)
	if err != nil {
		return out
	}
	for _, line := range strings.Split(string(b), "\n") {
		line = strings.TrimSpace(line)
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		k, v, ok := strings.Cut(line, "=")
		if !ok {
			continue
		}
		out[strings.TrimSpace(k)] = strings.TrimSpace(v)
	}
	return out
}

// readCloud reconstructs the visible URL/key from the probe.conf on the USB.
// It is also used by verifyContents to detect a selected module with no
// usable endpoint configuration.
func (p pkg) readCloud() cloudState {
	kv := readProbeConf(p.cloudConfPath())
	host := strings.TrimSpace(kv["cloud_host"])
	token := strings.TrimSpace(kv["token"])
	if host == "" {
		return cloudState{DeviceKey: token}
	}
	scheme := "http"
	defaultPort := 80
	if kv["use_tls"] == "1" {
		scheme = "https"
		defaultPort = 443
	}
	port := defaultPort
	if v, err := strconv.Atoi(kv["cloud_port"]); err == nil && v > 0 && v <= 65535 {
		port = v
	}
	u := scheme + "://" + host
	if port != defaultPort {
		u += ":" + strconv.Itoa(port)
	}
	cs := cloudState{URL: u, DeviceKey: token}
	if token != "" {
		_, _, uerr := normalizeCloudURL(u)
		_, kerr := normalizeDeviceKey(token)
		cs.Configured = uerr == nil && kerr == nil
	}
	return cs
}

func (p pkg) writeCloud(c cloudReq) error {
	host, port, err := normalizeCloudURL(c.URL)
	if err != nil {
		return err
	}
	key, err := normalizeDeviceKey(c.DeviceKey)
	if err != nil {
		return err
	}
	dir := filepath.Dir(p.cloudConfPath())
	if !isDir(dir) {
		return errors.New("U 盘里找不到 VW_CloudProbe/Update 文件夹，请重新完整解压")
	}
	body := fmt.Sprintf(`# VW_CloudProbe endpoint configuration (written by 途锐改装设置).
# Contains the per-device DEVICE_KEY: do not share this file or the whole USB drive.
cloud_host=%s
cloud_port=%d
use_tls=1
run_uid=1065
token=%s
interval=5
local_host=127.0.0.1
local_port=6001
local_snapshot_file=/tmp/cloudsense_snapshot.json
bind_interface=ecm1
`, host, port, key)
	if err := writeFileSync(p.cloudConfPath(), []byte(body), 0o600); err != nil {
		return err
	}
	_ = os.Chmod(p.cloudConfPath(), 0o600)
	return nil
}
