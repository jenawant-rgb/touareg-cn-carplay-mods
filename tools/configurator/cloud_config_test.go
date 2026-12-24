package main

import (
	"os"
	"strings"
	"testing"
)

func TestNormalizeCloudURL(t *testing.T) {
	cases := []struct {
		raw  string
		host string
		port int
	}{
		{"https://garage.example.com", "garage.example.com", 443},
		{"https://garage.example.com/", "garage.example.com", 443},
		{"garage.example.com", "garage.example.com", 443},
		{"  https://Garage.Example.com:8443/  ", "garage.example.com", 8443},
		{"https://192.0.2.10", "192.0.2.10", 443},
	}
	for _, c := range cases {
		host, port, err := normalizeCloudURL(c.raw)
		if err != nil || host != c.host || port != c.port {
			t.Fatalf("normalizeCloudURL(%q) = %q, %d, %v; want %q, %d", c.raw, host, port, err, c.host, c.port)
		}
	}
	for _, raw := range []string{
		"", "http://garage.example.com", "https://garage.example.com/api",
		"https://garage.example.com?x=1", "https://user@garage.example.com",
		"https://garage.example.com:99999", "https://[::1]", "https://",
		"https://garage.example.com/a b",
	} {
		if _, _, err := normalizeCloudURL(raw); err == nil {
			t.Fatalf("normalizeCloudURL(%q) should fail", raw)
		}
	}
}

func TestNormalizeDeviceKey(t *testing.T) {
	good := strings.Repeat("ab", 32)
	if got, err := normalizeDeviceKey("  " + good + "  "); err != nil || got != good {
		t.Fatalf("valid key rejected: %q %v", got, err)
	}
	for _, key := range []string{"", "short", strings.Repeat("a", 31), strings.Repeat("a", 257), "abc " + good, "中文" + good} {
		if _, err := normalizeDeviceKey(key); err == nil {
			t.Fatalf("normalizeDeviceKey(%q) should fail", key)
		}
	}
}

func TestCloudConfigRequiredForInstall(t *testing.T) {
	r := baseCloudApplyReq()
	r.Features["cloudtouareg"] = "install"
	r.Features["cloudsense"] = "install"
	if err := validate(r); err == nil {
		t.Fatal("cloud install without endpoint config must fail")
	}
	r.Cloud = validCloudReq()
	if err := validate(r); err != nil {
		t.Fatalf("cloud install with valid config: %v", err)
	}
	r.Features["cloudtouareg"] = "uninstall"
	r.Features["cloudsense"] = "skip"
	r.Cloud = cloudReq{}
	if err := validate(r); err != nil {
		t.Fatalf("cloud uninstall must not require endpoint config: %v", err)
	}
}

func TestCloudConfigWrittenToProbeConf(t *testing.T) {
	root := makeFakeUSB(t)
	p := pkg{Root: root}
	req := applyReq{Features: allSkipFeatures(), Dash: defaultDash(), Cloud: validCloudReq()}
	req.Features["cloudtouareg"] = "install"
	req.Features["cloudsense"] = "install"
	logs, _, err := p.apply(req)
	if err != nil {
		t.Fatalf("apply: %v", err)
	}
	if p.usbMode() != "flash" {
		t.Fatalf("usbMode = %q, want flash", p.usbMode())
	}
	conf, err := os.ReadFile(p.cloudConfPath())
	if err != nil {
		t.Fatalf("probe.conf not written: %v", err)
	}
	text := string(conf)
	for _, want := range []string{
		"cloud_host=garage.example.com\n", "cloud_port=443\n", "use_tls=1\n",
		"run_uid=1065\n", "token=" + validCloudReq().DeviceKey + "\n",
		"interval=5\n", "local_snapshot_file=/tmp/cloudsense_snapshot.json\n",
		"bind_interface=ecm1\n",
	} {
		if !strings.Contains(text, want) {
			t.Fatalf("probe.conf missing %q", want)
		}
	}
	if strings.Contains(strings.Join(logs, " "), validCloudReq().DeviceKey) {
		t.Fatal("apply log must not print DEVICE_KEY")
	}
	cs := p.readCloud()
	if !cs.Configured || cs.URL != "https://garage.example.com" || cs.DeviceKey != validCloudReq().DeviceKey {
		t.Fatalf("readCloud = %+v", cs)
	}
	if !p.verify().OK {
		t.Fatalf("verify after cloud save: %v", p.verify().Errors)
	}

	// A missing or truncated probe.conf must block flashing, not silently upload nowhere.
	if err := os.Remove(p.cloudConfPath()); err != nil {
		t.Fatal(err)
	}
	if p.verify().OK {
		t.Fatal("verify must fail when Cloud Touareg is installed without probe.conf")
	}
}
