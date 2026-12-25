// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
package vwcs;

import java.util.HashMap;

/** Real MH2p PosPosition coordinates are {trueValue,censoredValue} objects. */
public final class CloudSensePositionShapeTest {
    private static void put(HashMap pos, String name, int v) {
        HashMap value = new HashMap();
        value.put("trueValue", new Integer(v));
        value.put("censoredValue", new Integer(-3541));
        pos.put(name, value);
    }
    public static void main(String[] args) {
        HashMap pos = new HashMap();
        put(pos, "longitude", 1447895788);
        put(pos, "latitude", 447451791);
        Double lon = CloudSenseSnapshot.coord(pos, false);
        Double lat = CloudSenseSnapshot.coord(pos, true);
        if (lon == null || Math.abs(lon.doubleValue() - 121.361223) > 0.00001)
            throw new AssertionError("lon=" + lon);
        if (lat == null || Math.abs(lat.doubleValue() - 37.504976) > 0.00001)
            throw new AssertionError("lat=" + lat);
        String json = "{\"services\":{"
            + "\"DSICarVehicleStates\":{\"callbacks\":{"
            + "\"updateDynamicVehicleInfoHighFrequent\":{\"valid\":1,\"value\":{\"vehicleSpeed\":0.0}},"
            + "\"updateDynamicVehicleInfoMidFrequent\":{\"valid\":1,\"value\":{\"automaticGearShiftTransMode\":1,\"batteryVoltage\":12.6}}}},"
            + "\"DSIPowerManagement\":{\"callbacks\":{\"updateClampSignal\":{\"valid\":1,\"value\":{\"clamp15\":true,\"clamp50\":false}}}},"
            + "\"DSIPositionInformation\":{\"callbacks\":{\"updateSoPosPosition\":{\"valid\":1,\"value\":{"
            + "\"state\":2,\"usedSatellites\":21,"
            + "\"latitude\":{\"trueValue\":447451791,\"censoredValue\":-3541},"
            + "\"longitude\":{\"trueValue\":1447895788,\"censoredValue\":-3542}}}}}}}";
        String out = CloudSenseSnapshot.build(json);
        Object parsed = JsonLite.parse(out); // must be one valid JSON object
        if (!out.contains("\"position\":{\"lat\":37.50497586093843,\"lon\":121.36122297495604,\"label\":\"\"}"))
            throw new AssertionError("missing position in " + out);
        if (!out.contains("\"batteryVoltageV\":12.6"))
            throw new AssertionError("missing battery voltage in " + out);
        if (!out.contains("\"ignition\":true"))
            throw new AssertionError("missing ignition in " + out);
        if (parsed == null) throw new AssertionError("parse failed");
        String withDiag = CloudSenseSnapshot.buildWithDiagnostics(
            json, "{\"services\":{\"DSIPowerManagement\":{\"attrs\":[\"ATTR_BEMSTATE\"]}}}");
        if (withDiag.indexOf("\"diagnostics\":{\"catalog\":") < 0)
            throw new AssertionError("missing diagnostics field");
        if (JsonLite.parse(withDiag) == null) throw new AssertionError("diagnostics JSON invalid");
        System.out.println("CloudSensePositionShapeTest PASS lon=" + lon + " lat=" + lat);
    }
}
