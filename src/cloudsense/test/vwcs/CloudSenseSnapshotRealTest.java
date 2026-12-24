// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
package vwcs;

import java.io.*;

/** Regression against the trimmed real-car probe capture (no VIN or unrelated fields). */
public final class CloudSenseSnapshotRealTest {
    public static void main(String[] args) throws Exception {
        if (args.length != 1) throw new IllegalArgumentException("usage: CloudSenseSnapshotRealTest <probe_all_vo_real_redacted.json>");
        File f = new File(args[0]);
        byte[] buf = new byte[(int) f.length()];
        DataInputStream in = new DataInputStream(new FileInputStream(f));
        try { in.readFully(buf); } finally { in.close(); }
        String out = CloudSenseSnapshot.build(new String(buf, "UTF-8"));
        String[] must = {
            "\"dashValid\":true", "\"airOpeningsKnown\":true", "\"trunkKnown\":true",
            "\"lockKnown\":false", "\"windowsOpen\":true", "\"doorsOpen\":false",
            "\"roofOpen\":false", "\"parked\":true", "\"speedKmh\":0.0",
            "\"fuelPct\":25.0", "\"rangeKm\":160.0", "\"odoKm\":108087.0",
            "\"cabinTempC\":22.0", "\"outsideTempC\":3.0", "\"oilTempC\":71.0",
            "\"tires\":{\"fl\":2.1,\"fr\":2.3,\"rl\":2.4,\"rr\":2.4}"
        };
        for (int i = 0; i < must.length; i++)
            if (out.indexOf(must[i]) < 0) throw new AssertionError("missing " + must[i] + " in " + out);
        System.out.println("CloudSenseSnapshotRealTest PASS: " + out);
    }
}
