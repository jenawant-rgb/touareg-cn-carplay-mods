// Run with node tools/preview_console.cjs. Loopback-only UI demo, no vehicle proxy.
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const http = require('node:http');

function preview() {
  const html = readFileSync(join(__dirname, '../src/touareg_netd/web_ui.html'), 'utf8');
  const fonts = readFileSync(join(__dirname, 'preview/index.html'), 'utf8')
    .match(/@font-face\{font-family:Dash[^}]+\}/g).join('\n');
  const start = html.lastIndexOf('\nloadStatus();');
  if (start < 0) throw Error('Console initialization changed');
  const demo = `
const storageKey = 'touareg.preview.dash';
const mock = {ok:true, speed:0, version:"本地预览", has_cluster_mod:1,
  dash: JSON.parse(localStorage.getItem(storageKey)||'null') ||
    {items:'power,torque,g,rpm,oil,gearbox',show:1,tank_l:90,car_up:35,acc_up:55,font_style:0}};
window.fetch = async (url, options={}) => {
  if(url==='/api/status')return Response.json(mock);
  if(url==='/api/theme/status')return Response.json({ok:true,themes:[]});
  if(url==='/api/dash' && options.method==='POST'){
    mock.dash=Object.fromEntries(new URLSearchParams(options.body));
    localStorage.setItem(storageKey,JSON.stringify(mock.dash));
    return Response.json({ok:true,msg:'仪表设置已保存到本机，未连接车辆'});
  }
  return Response.json({ok:false,msg:'本地演示未连接车辆'},{status:403});
};
switchTab('dash');
loadStatus().then(()=>{
  const select=$('font_style');
  const sample=document.createElement('div');
  sample.style.cssText='display:flex;align-items:center;justify-content:space-between;background:#18202a;color:white;padding:10px 16px;border-radius:12px;font:700 24px DashLabels';
  sample.innerHTML='<span>扭矩</span><span style="font-size:40px">268 <small style="font-size:24px">Nm</small></span>';
  select.after(sample);
  select.onchange=()=>sample.lastElementChild.style.fontFamily=['DashLabels','DashStandard','DashSport','DashSimple'][select.value];
  select.onchange();
  $('btnSaveDash').textContent='保存到本机';
  $('liveDetails').open=true;
  $('btnLvDemo').click();
  function limitDemo(){
    $('spdBadge').textContent='本地模拟 · 未连接车辆';
    document.querySelectorAll('.write-act').forEach(el=>{
      if(el!==select&&el!==$('btnSaveDash'))el.disabled=true;
    });
  }
  limitDemo();
  $('btnSaveDash').addEventListener('click',()=>setTimeout(limitDemo,0));
  document.fonts.ready.then(()=>select.scrollIntoView({block:'center'}));
});
</script></body></html>`;
  return html.slice(0,start).replace('</head>', '<style>'+fonts+'</style></head>')
    .replace('__TOUAREG_VERSION__','本地预览') + demo;
}
http.createServer((req,res)=>{
  if(req.url.split('?')[0]!=='/'||req.method!=='GET')return res.writeHead(404).end();
  const body=preview();
  res.writeHead(200,{'Content-Type':'text/html;charset=utf-8','Cache-Control':'no-store',
    'Content-Security-Policy':"connect-src 'none'"});
  res.end(body);
}).listen(8766,'127.0.0.1');
