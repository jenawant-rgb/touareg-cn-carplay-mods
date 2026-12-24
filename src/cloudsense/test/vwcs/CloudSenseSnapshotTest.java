// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
package vwcs;

import java.io.*;

/** Offline regression for CloudSenseSnapshot against the VoiceClimate mock probe JSON. */
public final class CloudSenseSnapshotTest {
    public static void main(String[] args) throws Exception {
        if (args.length != 1) throw new IllegalArgumentException("usage: CloudSenseSnapshotTest <probe_all_vo_mock.json>");
        File f = new File(args[0]);
        byte[] buf = new byte[(int) f.length()];
        DataInputStream in = new DataInputStream(new FileInputStream(f));
        try { in.readFully(buf); } finally { in.close(); }
        String out = CloudSenseSnapshot.build(new String(buf, "UTF-8"));
        String[] must = {
            "\"source\":\"cloudsense\"", "\"airOpeningsKnown\":true",
            "\"trunkKnown\":true", "\"lockKnown\":true",
            "\"doorsOpen\":false", "\"windowsOpen\":false", "\"roofOpen\":true",
            "\"locked\":false", "\"tires\":{\"fl\":2.5,\"fr\":2.5,\"rl\":2.4,\"rr\":2.4}"
        };
        for (int i = 0; i < must.length; i++) {
            if (out.indexOf(must[i]) < 0) throw new AssertionError("missing " + must[i] + " in " + out);
        }
        System.out.println("CloudSenseSnapshotTest PASS: " + out);
    }
}
