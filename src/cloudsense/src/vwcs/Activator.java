// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
package vwcs;

import org.osgi.framework.BundleActivator;
import org.osgi.framework.BundleContext;

/**
 * VW_CloudSense scaffold (light mode of 云·途锐).
 *
 * This iteration only starts the read-only DSI probe and mirrors its raw JSON
 * to /tmp/cloudsense_probe.json for field validation. It does NOT yet write the
 * page snapshot or install any HMI service/changes. Not deployment-ready.
 */
public final class Activator implements BundleActivator {
    private volatile boolean running;
    private Thread worker;

    public void start(BundleContext context) {
        if (running) return;
        running = true;
        worker = new Thread(new Runnable() {
            public void run() {
                while (running) {
                    try {
                        DsiAllVoProbe.probeOutputPath = "/tmp/cloudsense_probe.json";
                        if (!DsiAllVoProbe.startPersistentProbe(1500)) {
                            Thread.sleep(5000L);
                            continue;
                        }
                        while (running) {
                            long gearEpoch = DsiAllVoProbe.activeGearEpoch();
                            String raw = DsiAllVoProbe.snapshotPersistentProbe(true);
                            if (raw == null) break;
                            String snap = CloudSenseSnapshot.build(raw);
                            writeText("/tmp/cloudsense_snapshot.json", snap);
                            if (snap.indexOf("\"position\"") < 0) {
                                DsiAllVoProbe.rebindPositionSubscription();
                            }
                            if (snap.indexOf("\"lowPower\":true") >= 0) {
                                // P or N at standstill: wait 15s, but a gear
                                // callback leaving P/N wakes immediately; a fresh D/R->P/N shift keeps 5s for 3 minutes.
                                DsiAllVoProbe.waitForActiveGear(gearEpoch, DsiAllVoProbe.lowPowerWaitMs(15000L));
                            } else {
                                Thread.sleep(5000L);
                            }
                        }
                    } catch (InterruptedException ie) { return; }
                      catch (Throwable ignored) { try { Thread.sleep(2000L); } catch (InterruptedException ie) { return; } }
                }
            }
        }, "vwcs-probe");
        worker.setDaemon(true);
        worker.start();
    }

    public void stop(BundleContext context) {
        running = false;
        DsiAllVoProbe.stopPersistentProbe();
        if (worker != null) worker.interrupt();
        worker = null;
    }

    private static void writeText(String path, String text) throws java.io.IOException {
        java.io.FileOutputStream out = new java.io.FileOutputStream(path);
        try {
            out.write(text.getBytes("UTF-8"));
        } finally {
            out.close();
        }
    }
}
