// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
package vwcs;

import java.util.ArrayList;
import java.util.HashMap;

/**
 * Turn a DsiAllVoProbe JSON result into the canonical cloud Snapshot JSON.
 * Read-only fields only; unknown / invalid values stay null.
 *
 * First-pass mapping from Dash.java callbacks + the Mock-DSI probe sample.
 * Run the real-car probe before treating any candidate field as validated.
 */
final class CloudSenseSnapshot {
    private CloudSenseSnapshot() {}

    static String build(String probeJson) {
        HashMap root = asMap(JsonLite.parse(probeJson));
        HashMap services = asMap(root.get("services"));

        Double speed = null, fuel = null, range = null, odo = null;
        Double cabin = null, outside = null, oil = null;
        Double[] tires = new Double[4];
        Boolean parked = null, locked = null;
        Boolean doorsOpen = null, windowsOpen = null, roofOpen = null, trunkOpen = null;
        Boolean gearP = null;
        Integer gearMode = null;
        Double batteryVoltage = null;
        Boolean ignition = null;
        Double gpsLat = null, gpsLon = null;

        HashMap hf = asMap(callbackValue(services, "DSICarVehicleStates", "updateDynamicVehicleInfoHighFrequent"));
        if (hf != null) {
            Double dv = readSpeedValue(hf.get("vehicleSpeed"));
            Double rv = readSpeedValue(hf.get("realVehicleSpeed"));
            speed = (dv != null) ? dv : rv;
        }
        HashMap mid = asMap(callbackValue(services, "DSICarVehicleStates", "updateDynamicVehicleInfoMidFrequent"));
        if (mid != null) {
            Number gm = num(mid.get("automaticGearShiftTransMode"));
            if (gm != null) {
                gearMode = new Integer(gm.intValue());
                gearP = new Boolean(gm.intValue() == 1);
            }
            Number bv = num(mid.get("batteryVoltage"));
            if (bv != null && bv.doubleValue() >= 5.0 && bv.doubleValue() <= 30.0)
                batteryVoltage = new Double(bv.doubleValue());
            Double ct = numd(mid.get("acInteriorTemperature"));
            if (ct != null && ct.doubleValue() >= -40.0 && ct.doubleValue() <= 85.0) cabin = ct;
            Boolean d0 = bool(mid.get("doorStateDriver"));
            Boolean d1 = bool(mid.get("doorStateCoDriver"));
            Boolean d2 = bool(mid.get("doorStateRearDriver"));
            Boolean d3 = bool(mid.get("doorStateRearCoDriver"));
            if (d0 != null && d1 != null && d2 != null && d3 != null)
                doorsOpen = new Boolean(d0.booleanValue() || d1.booleanValue() || d2.booleanValue() || d3.booleanValue());
        }
        // updateVehicleStandstill=true is a read-only proof of 0 km/h. Use that only when
        // the high-frequency vehicleSpeed callback is absent (this probe path did not
        // subscribe it before CloudSense). A false value does NOT prove a moving speed.
        Boolean standstill = bool(callbackValue(services, "DSIGeneralVehicleStates", "updateVehicleStandstill"));
        if (speed == null && standstill != null && standstill.booleanValue()) speed = new Double(0.0);
        HashMap soPos = asMap(callbackValue(services, "DSIPositionInformation", "updateSoPosPosition"));
        if (soPos != null) {
            Number st = num(soPos.get("state"));
            Number sats = num(soPos.get("usedSatellites"));
            Double plat = coord(soPos, true);
            Double plon = coord(soPos, false);
            if ((st == null || st.intValue() == 2)
                    && (sats == null || sats.intValue() >= 4)
                    && plat != null && plon != null) {
                gpsLat = plat;
                gpsLon = plon;
            }
        }
        if (speed != null && gearP != null)
            parked = new Boolean(speed.doubleValue() < 0.05 && gearP.booleanValue());
        Boolean lowPower = null;
        if (speed != null && gearMode != null)
            lowPower = new Boolean(
                speed.doubleValue() < 0.05
                    && (gearMode.intValue() == 1 || gearMode.intValue() == 3)
            );
        HashMap clamp = asMap(callbackValue(services, "DSIPowerManagement", "updateClampSignal"));
        if (clamp != null) {
            Object c15 = clamp.get("clamp15");
            if (c15 instanceof Boolean) ignition = (Boolean) c15;
            else {
                Number n = num(c15);
                if (n != null) ignition = new Boolean(n.intValue() != 0);
            }
        }

        HashMap tank = asMap(callbackValue(services, "DSICarKombi", "updateBCTankLevel1"));
        if (tank != null && stateOk(tank, "state")) {
            Double v = numd(tank.get("tankLevelValue"));
            if (v != null && v.doubleValue() >= 0.0 && v.doubleValue() <= 100.0) fuel = v;
        }
        HashMap cr = asMap(callbackValue(services, "DSICarKombi", "updateBCTotalCurrentRange"));
        if (cr != null && stateOk(cr, "distanceValueState")) {
            Double v = numd(cr.get("distanceValue"));
            if (v != null && v.doubleValue() >= 0.0 && v.doubleValue() < 65532.0) range = v;
        }
        HashMap odoObj = asMap(callbackValue(services, "DSICarKombi", "updateBCTotalDistance"));
        if (odoObj != null && stateOk(odoObj, "distanceValueState")) {
            Double v = numd(odoObj.get("distanceValue"));
            if (v != null && v.doubleValue() > 0.0 && v.doubleValue() < 429000000.0) odo = v;
        }
        Double ot = readTemp(callbackValue(services, "DSICarKombi", "updateBCOilTemperatureValue"));
        if (ot != null) oil = ot;
        Double co = readTemp(callbackValue(services, "DSICarKombi", "updateBCCoolantTemperature"));
        // Snapshot model has no coolant field; keep it out of the wire object.
        Double out = readTemp(callbackValue(services, "DSICarKombi", "updateBCOutsideTemperature"));
        if (out != null) outside = out;

        HashMap rdk = asMap(callbackValue(services, "DSICarComfort", "updateRDKTireDisplay"));
        if (rdk != null) {
            HashMap wp = asMap(rdk.get("wheelPressures"));
            if (wp != null) {
                Number unit = num(wp.get("pressureUnit"));
                if (unit != null && unit.intValue() == 0) {
                    tires[0] = tire(wp, "frontLeft");
                    tires[1] = tire(wp, "frontRight");
                    tires[2] = tire(wp, "rearLeft");
                    tires[3] = tire(wp, "rearRight");
                }
            }
        }

        // VoiceClimate uses AirconPureAirMessages for the 3-valued opening block.
        ArrayList pa = asList(callbackValue(services, "DSICarAirCondition", "updateAirconPureAirExtended"));
        if (pa != null && pa.size() >= 3) {
            HashMap pm = asMap(pa.get(2));
            if (pm != null) {
                Boolean w = bool(pm.get("windowsOpen"));
                Boolean d = bool(pm.get("doorsOpen"));
                Boolean r = bool(pm.get("roofOpen"));
                if (w != null) windowsOpen = w;
                if (d != null) doorsOpen = d;
                if (r != null) roofOpen = r;
            }
        }
        HashMap wstat = asMap(callbackValue(services, "DSICarComfort", "updateDoorLockingWindowStatus"));
        if (wstat != null) {
            Number w0 = num(wstat.get("windowDriver"));
            Number w1 = num(wstat.get("windowCodriver"));
            Number w2 = num(wstat.get("windowFondLeft"));
            Number w3 = num(wstat.get("windowFondRight"));
            if (w0 != null && w1 != null && w2 != null && w3 != null) {
                int a = w0.intValue(), b = w1.intValue(), c = w2.intValue(), d = w3.intValue();
                if ((a == 0 || a == 1) && (b == 0 || b == 1) && (c == 0 || c == 1) && (d == 0 || d == 1))
                    windowsOpen = new Boolean(a != 0 || b != 0 || c != 0 || d != 0);
            }
            Number sr = num(wstat.get("sunRoof"));
            if (sr != null && (sr.intValue() == 0 || sr.intValue() == 1))
                roofOpen = new Boolean(sr.intValue() != 0);
        }
        if (roofOpen == null) {
            HashMap srState = asMap(callbackValue(services, "DSICarComfort", "updateSunroofFrontSunroofState"));
            if (srState != null) {
                Boolean slide = bool(srState.get("sunroofInSlide"));
                Number pos = num(srState.get("position"));
                if (slide != null || pos != null)
                    roofOpen = new Boolean((slide != null && slide.booleanValue()) || (pos != null && pos.intValue() > 0));
            }
        }

        Boolean vps = bool(callbackValue(services, "DSICarParkingSystem", "updateVPSVideoInfo.trunkOpen"));
        Boolean pdc = bool(callbackValue(services, "DSICarParkingSystem", "updatePDCInfo.trunkOpen"));
        if (vps != null) trunkOpen = vps;
        if (pdc != null) trunkOpen = (trunkOpen != null && trunkOpen.booleanValue()) ? trunkOpen : pdc;

        Boolean lk = bool(callbackValue(services, "DSIPowerManagement", "updateCarLocked"));
        if (lk != null) locked = lk;

        boolean airOpeningsKnown = doorsOpen != null && windowsOpen != null && roofOpen != null;
        boolean trunkKnown = trunkOpen != null;
        boolean lockKnown = locked != null;
        boolean dashValid = speed != null || fuel != null || range != null || odo != null
            || cabin != null || outside != null || oil != null || hasTire(tires)
            || parked != null;

        StringBuffer b = new StringBuffer(1024);
        b.append("{\"ts\":").append(System.currentTimeMillis());
        b.append(",\"source\":\"cloudsense\"");
        b.append(",\"dashValid\":").append(dashValid);
        b.append(",\"airOpeningsKnown\":").append(airOpeningsKnown);
        b.append(",\"trunkKnown\":").append(trunkKnown);
        b.append(",\"lockKnown\":").append(lockKnown);
        b.append(",\"doorsOpen\":").append(boolOrNull(doorsOpen));
        b.append(",\"windowsOpen\":").append(boolOrNull(windowsOpen));
        b.append(",\"roofOpen\":").append(boolOrNull(roofOpen));
        b.append(",\"trunkOpen\":").append(boolOrNull(trunkOpen));
        b.append(",\"locked\":").append(boolOrNull(locked));
        b.append(",\"parked\":").append(boolOrNull(parked));
        b.append(",\"fuelPct\":").append(numOrNull(fuel));
        b.append(",\"rangeKm\":").append(numOrNull(range));
        b.append(",\"odoKm\":").append(numOrNull(odo));
        b.append(",\"speedKmh\":").append(numOrNull(speed));
        b.append(",\"cabinTempC\":").append(numOrNull(cabin));
        b.append(",\"outsideTempC\":").append(numOrNull(outside));
        b.append(",\"oilTempC\":").append(numOrNull(oil));
        b.append(",\"tires\":{\"fl\":").append(numOrNull(tires[0]));
        b.append(",\"fr\":").append(numOrNull(tires[1]));
        b.append(",\"rl\":").append(numOrNull(tires[2]));
        b.append(",\"rr\":").append(numOrNull(tires[3])).append("}");
        if (gearMode != null) b.append(",\"gearTransMode\":").append(gearMode.intValue());
        if (lowPower != null) b.append(",\"lowPower\":").append(lowPower.booleanValue());
        if (batteryVoltage != null) b.append(",\"batteryVoltageV\":").append(batteryVoltage.toString());
        if (ignition != null) b.append(",\"ignition\":").append(ignition.booleanValue());
        // Position accompanies driving and parked snapshots; invalid/stale fixes stay null.
        if (gpsLat != null && gpsLon != null) {
            b.append(",\"position\":{\"lat\":").append(gpsLat.toString());
            b.append(",\"lon\":").append(gpsLon.toString());
            b.append(",\"label\":\"\"}");
        }
        b.append("}");
        return b.toString();
    }

    /**
     * Diagnostic snapshot for one-off DSI field discovery. Adds the reflected
     * attribute/method catalog and raw callbacks for PowerManagement, CarEco
     * and any callback whose name mentions battery/voltage/charge/energy/BEM.
     */
    static String buildWithDiagnostics(String probeJson, String catalogJson) {
        String base = build(probeJson);
        HashMap root = asMap(JsonLite.parse(probeJson));
        HashMap services = asMap(root.get("services"));
        HashMap picked = new HashMap();
        if (services != null) {
            java.util.Iterator it = services.keySet().iterator();
            while (it.hasNext()) {
                String svc = String.valueOf(it.next());
                HashMap svcMap = asMap(services.get(svc));
                HashMap cbs = svcMap == null ? null : asMap(svcMap.get("callbacks"));
                if (cbs == null) continue;
                boolean all = "DSIPowerManagement".equals(svc) || "DSICarEco".equals(svc);
                HashMap keep = new HashMap();
                java.util.Iterator ci = cbs.keySet().iterator();
                while (ci.hasNext()) {
                    String method = String.valueOf(ci.next());
                    String up = method.toUpperCase();
                    boolean related = up.indexOf("BATTER") >= 0 || up.indexOf("VOLT") >= 0
                        || up.indexOf("CHARG") >= 0 || up.indexOf("ENERG") >= 0
                        || up.indexOf("POWER") >= 0 || up.indexOf("BEM") >= 0
                        || up.indexOf("CLAMP") >= 0 || up.indexOf("STARTSTOP") >= 0;
                    if (all || related) keep.put(method, cbs.get(method));
                }
                if (!keep.isEmpty()) {
                    HashMap part = new HashMap();
                    part.put("callbacks", keep);
                    picked.put(svc, part);
                }
            }
        }
        StringBuffer out = new StringBuffer(base.length() + 512);
        out.append(base.substring(0, base.length() - 1));
        out.append(",\"diagnostics\":{\"catalog\":").append(catalogJson == null ? "null" : catalogJson);
        out.append(",\"callbacks\":");
        appendJson(out, picked);
        out.append("}}");
        return out.toString();
    }

    private static void appendJson(StringBuffer b, Object v) {
        if (v == null) { b.append("null"); return; }
        if (v instanceof Boolean) { b.append(((Boolean) v).booleanValue() ? "true" : "false"); return; }
        if (v instanceof Number) {
            double d = ((Number) v).doubleValue();
            if (Double.isNaN(d) || Double.isInfinite(d)) b.append("null");
            else b.append(String.valueOf(v));
            return;
        }
        if (v instanceof String) {
            b.append("\"").append(DsiAllVoProbe.escapeJson((String) v)).append("\"");
            return;
        }
        if (v instanceof HashMap) {
            b.append("{");
            HashMap m = (HashMap) v;
            java.util.Iterator it = m.keySet().iterator();
            boolean first = true;
            while (it.hasNext()) {
                String k = String.valueOf(it.next());
                if (!first) b.append(",");
                first = false;
                b.append("\"").append(DsiAllVoProbe.escapeJson(k)).append("\":");
                appendJson(b, m.get(k));
            }
            b.append("}");
            return;
        }
        if (v instanceof ArrayList) {
            b.append("[");
            ArrayList a = (ArrayList) v;
            for (int i = 0; i < a.size(); i++) {
                if (i > 0) b.append(",");
                appendJson(b, a.get(i));
            }
            b.append("]");
            return;
        }
        b.append("\"").append(DsiAllVoProbe.escapeJson(String.valueOf(v))).append("\"");
    }

    private static Double unwrapCoordinate(Object v) {
        if (v instanceof Number) return new Double(((Number) v).doubleValue());
        if (v instanceof HashMap) {
            Object trueValue = ((HashMap) v).get("trueValue");
            if (trueValue instanceof Number) return new Double(((Number) trueValue).doubleValue());
        }
        return null;
    }

    private static boolean inRange(double d, boolean lat) {
        double max = lat ? 90.0 : 180.0;
        return d > -max && d < max && Math.abs(d) > 0.00001;
    }

    /** Find lat/lon by conventional field names and normalize integer fixed-point. */
    static Double coord(HashMap pos, boolean lat) {
        String name = lat ? "latitude" : "longitude";
        String shortName = lat ? "lat" : "lon";
        Object wrapped = pos.get(name);
        if (wrapped == null) wrapped = pos.get(shortName);
        HashMap wm = asMap(wrapped);
        if (wm != null) {
            Number tv = num(wm.get("trueValue"));
            if (tv != null) {
                // MH2p PosPosition angles are Q31 fixed-point: int32 covers -180..180 deg.
                double d = tv.doubleValue() * 180.0 / 2147483648.0;
                if (inRange(d, lat)) return new Double(d);
            }
            return null;
        }
        Double a = unwrapCoordinate(wrapped);
        if (a == null) a = unwrapCoordinate(pos.get(lat ? "lat" : "lng"));
        if (a == null) return null;
        double[] scales = new double[] {1.0, 1000000.0, 10000000.0, 100000.0, 10000.0, 1000.0, 100.0, 10.0};
        for (int i = 0; i < scales.length; i++) {
            double d = a.doubleValue() / scales[i];
            if (inRange(d, lat)) return new Double(d);
        }
        return null;
    }

    private static boolean hasTire(Double[] t) {
        for (int i = 0; i < t.length; i++) if (t[i] != null) return true;
        return false;
    }

    private static HashMap asMap(Object o) { return o instanceof HashMap ? (HashMap) o : null; }
    private static ArrayList asList(Object o) { return o instanceof ArrayList ? (ArrayList) o : null; }
    private static Boolean bool(Object o) { return o instanceof Boolean ? (Boolean) o : null; }
    private static Number num(Object o) { return o instanceof Number ? (Number) o : null; }
    private static Double numd(Object o) { return o instanceof Number ? new Double(((Number) o).doubleValue()) : null; }

    private static HashMap callbackRow(HashMap services, String svc, String method) {
        if (services == null) return null;
        HashMap s = asMap(services.get(svc));
        if (s == null) return null;
        HashMap cbs = asMap(s.get("callbacks"));
        if (cbs == null) return null;
        HashMap row = asMap(cbs.get(method));
        if (row == null) return null;
        Number valid = num(row.get("valid"));
        if (valid == null) return null;
        int f = valid.intValue();
        if (f != 1 && f != -1) return null;
        return row;
    }

    private static Object callbackValue(HashMap services, String svc, String methodDot) {
        String method = methodDot;
        String field = null;
        int dot = methodDot.indexOf('.');
        if (dot > 0) { method = methodDot.substring(0, dot); field = methodDot.substring(dot + 1); }
        HashMap row = callbackRow(services, svc, method);
        if (row == null) return null;
        Object v = row.get("value");
        if (field != null) return asMap(v) == null ? null : asMap(v).get(field);
        return v;
    }

    private static boolean stateOk(HashMap v, String primary) {
        Number n = num(v.get(primary));
        if (n == null && !"state".equals(primary)) n = num(v.get("state"));
        return n == null || n.intValue() == 1;
    }

    private static Double readTemp(Object o) {
        HashMap v = asMap(o);
        if (v == null || !stateOk(v, "state")) return null;
        Double t = numd(v.get("temperatureValue"));
        if (t == null || t.doubleValue() < -100.0 || t.doubleValue() > 300.0) return null;
        return t;
    }

    private static Double readSpeedValue(Object o) {
        if (o instanceof Number) {
            double d = ((Number) o).doubleValue();
            return (d >= 0.0 && d <= 400.0) ? new Double(d) : null;
        }
        if (o instanceof HashMap) {
            HashMap v = (HashMap) o;
            Number st = num(v.get("speedValueState"));
            if (st != null && st.intValue() != 1) return null;
            return readSpeedValue(v.get("speedValue"));
        }
        return null;
    }

    private static Double tire(HashMap wp, String k) {
        Double v = numd(wp.get(k));
        if (v == null || v.doubleValue() < 5.0 || v.doubleValue() > 55.0) return null;
        return new Double(v.doubleValue() / 10.0);
    }

    private static String numOrNull(Double d) { return d == null ? "null" : d.toString(); }
    private static String boolOrNull(Boolean b) { return b == null ? "null" : b.toString(); }
}
