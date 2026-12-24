// SPDX-License-Identifier: LicenseRef-PolyForm-Noncommercial-1.0.0
package vwcs;

import java.util.ArrayList;
import java.util.HashMap;

/** Tiny JSON reader for the DsiAllVoProbe output (Java 1.4, no dependencies). */
final class JsonLite {
    private final String s;
    private int i;

    private JsonLite(String s) { this.s = s; }

    static Object parse(String text) {
        JsonLite p = new JsonLite(text);
        p.ws();
        Object v = p.value();
        p.ws();
        if (p.i != p.s.length()) throw new IllegalArgumentException("trailing JSON data at " + p.i);
        return v;
    }

    private void ws() {
        while (i < s.length() && Character.isWhitespace(s.charAt(i))) i++;
    }

    private Object value() {
        ws();
        if (i >= s.length()) throw err("eof");
        char c = s.charAt(i);
        if (c == '{') return object();
        if (c == '[') return array();
        if (c == '"') return string();
        if (s.startsWith("true", i)) { i += 4; return Boolean.TRUE; }
        if (s.startsWith("false", i)) { i += 5; return Boolean.FALSE; }
        if (s.startsWith("null", i)) { i += 4; return null; }
        return number();
    }

    private Object object() {
        i++;
        HashMap h = new HashMap();
        ws();
        if (i < s.length() && s.charAt(i) == '}') { i++; return h; }
        for (;;) {
            ws();
            String k = string();
            ws();
            if (i >= s.length() || s.charAt(i) != ':') throw err("':' expected");
            i++;
            h.put(k, value());
            ws();
            if (i >= s.length()) throw err("unterminated object");
            char c = s.charAt(i++);
            if (c == '}') return h;
            if (c != ',') throw err("',' expected");
        }
    }

    private Object array() {
        i++;
        ArrayList a = new ArrayList();
        ws();
        if (i < s.length() && s.charAt(i) == ']') { i++; return a; }
        for (;;) {
            a.add(value());
            ws();
            if (i >= s.length()) throw err("unterminated array");
            char c = s.charAt(i++);
            if (c == ']') return a;
            if (c != ',') throw err("',' expected");
        }
    }

    private String string() {
        if (i >= s.length() || s.charAt(i) != '"') throw err("string expected");
        i++;
        StringBuffer b = new StringBuffer();
        while (i < s.length()) {
            char c = s.charAt(i++);
            if (c == '"') return b.toString();
            if (c != '\\') { b.append(c); continue; }
            if (i >= s.length()) throw err("bad escape");
            char e = s.charAt(i++);
            if (e == '"' || e == '\\' || e == '/') b.append(e);
            else if (e == 'b') b.append('\b');
            else if (e == 'f') b.append('\f');
            else if (e == 'n') b.append('\n');
            else if (e == 'r') b.append('\r');
            else if (e == 't') b.append('\t');
            else if (e == 'u') {
                if (i + 4 > s.length()) throw err("bad unicode escape");
                int code = Integer.parseInt(s.substring(i, i + 4), 16);
                b.append((char) code);
                i += 4;
            } else throw err("bad escape");
        }
        throw err("unterminated string");
    }

    private Object number() {
        int start = i;
        while (i < s.length()) {
            char c = s.charAt(i);
            if ((c >= '0' && c <= '9') || c == '-' || c == '+' || c == '.' || c == 'e' || c == 'E') i++;
            else break;
        }
        if (start == i) throw err("bad number");
        String t = s.substring(start, i);
        if (t.indexOf('.') >= 0 || t.indexOf('e') >= 0 || t.indexOf('E') >= 0)
            return new Double(t);
        return new Long(t);
    }

    private IllegalArgumentException err(String m) {
        return new IllegalArgumentException(m + " at " + i);
    }
}
