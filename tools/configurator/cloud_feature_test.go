package main

import "testing"

func cloudReq() applyReq {
	f := map[string]string{}
	for _, ft := range features {
		f[ft.ID] = "skip"
	}
	return applyReq{Features: f}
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
	r := cloudReq()
	r.Features["cloudtouareg"] = "install"
	if err := validate(r); err == nil {
		t.Fatal("standalone cloud without cloudsense must fail")
	}
	r.Features["cloudsense"] = "install"
	if err := validate(r); err != nil {
		t.Fatalf("standalone cloud with cloudsense: %v", err)
	}

	// with cluster: stock telemetry, cloudsense must not be installed
	r = cloudReq()
	r.Features["hud"] = "install"
	r.Features["cluster"] = "install"
	r.Features["cloudtouareg"] = "install"
	if err := validate(r); err != nil {
		t.Fatalf("cloud with cluster: %v", err)
	}
	r.Features["cloudsense"] = "install"
	if err := validate(r); err == nil {
		t.Fatal("cloud with cluster + cloudsense must fail")
	}

	// cloudsense alone is not allowed
	r = cloudReq()
	r.Features["cloudsense"] = "install"
	if err := validate(r); err == nil {
		t.Fatal("cloudsense alone must fail")
	}
}
