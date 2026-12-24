/* Host test of the actual QNX card layout, config parser and software blitter. */
#include <assert.h>
#include "../../src/cl_render/dash.c"

int main(void) {
    assert(dash_font_style == 0);
    dash_vals_t v = { .pok=1, .tqok=1, .incok=1, .tq=268, .rpm=1850, .oil=96, .gbt=82,
                      .tpfl=2.4f, .tpfr=2.4f, .tprl=2.3f, .tprr=2.3f, .cv=12.3f };
    dash_read_conf_line("r_items=tires,pitch,roll,alt,cons");
    dash_read_conf_line("r_show=1");
    for (int style=0; style<4; ++style) {
        char line[32];
        snprintf(line, sizeof line, "font_style = %d\r\n", style);
        dash_read_conf_line(line);
        assert(dash_font_style == style);
        dash_layout_all();
        dash_render_all(&v);
        for (int side=0; side<2; ++side) {
            dash_use(side);
            assert(L_val == dash_values[style][L_fidx]);
            assert(g_dash_w == 295 && g_dash_h <= 308);
            assert(g_dash_px[0] == 0);
            for (int i=0; i<IT_N; ++i) {
                assert(dash_find(L_lab,L_nlab,g_items[i].label));
                if (g_items[i].unit) assert(dash_find(L_unit,L_nunit,g_items[i].unit));
            }
            if (getenv("DASH_DUMP")) fwrite(g_dash_px, sizeof(uint32_t), g_dash_w*g_dash_h, stdout);
        }
        dash_use(0);
        for (int sz=0; sz<4; ++sz) {
            dash_fonts(sz);
            for (int d=1; d<10; ++d) assert(L_val[d].adv == L_val[0].adv);
        }
    }
    dash_read_conf_line("font_style=33");
    assert(dash_font_style == 0);
    return 0;
}
