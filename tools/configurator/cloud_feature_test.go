package main

import (
	"strings"
	"testing"
)

func baseCloudApplyReq() applyReq {
	f := map[string]string{}
	for _, ft := range features {
		f[ft.ID] = "skip"
	}
	return applyReq{Features: f}
}

func validCloudReq() cloudReq {
	return cloudReq{URL: "https://garage.example.com", DeviceKey: strings.Repeat("ab", 32)}
}

func TestCloudFeaturesRegistered(t *testing.T) {
	for _, id := range []string{"cloudtouareg", "cloudsense"} {
		if _, ok := featureByID(id); !ok {
			t.Fatalf("missing cloud feature %s", id)
		}
	}
	if f, _ := featureByID("cloudtouareg"); f.Name != "云·途锐" {
		t.Fatalf("display name = %q", f.Name)
	}
}

func TestCloudChoiceModes(t *testing.T) {
	// standalone cloud: light collector auto-required
	r := baseCloudApplyReq()
	r.Features["cloudtouareg"] = "install"
	r.Cloud = validCloudReq()
	if err := validate(r); err == nil {
		t.Fatal("standalone cloud without cloudsense must fail")
	}
	r.Features["cloudsense"] = "install"
	if err := validate(r); err != nil {
		t.Fatalf("standalone cloud with cloudsense: %v", err)
	}

	// with cluster: stock telemetry, cloudsense must not be installed
	r = baseCloudApplyReq()
	r.Features["hud"] = "install"
	r.Features["cluster"] = "install"
	r.Features["cloudtouareg"] = "install"
	r.Cloud = validCloudReq()
	if err := validate(r); err != nil {
		t.Fatalf("cloud with cluster: %v", err)
	}
	r.Features["cloudsense"] = "install"
	if err := validate(r); err == nil {
		t.Fatal("cloud with cluster + cloudsense must fail")
	}

	// cloudsense alone is not allowed
	r = baseCloudApplyReq()
	r.Features["cloudsense"] = "install"
	if err := validate(r); err == nil {
		t.Fatal("cloudsense alone must fail")
	}
}
