'use strict';
const $ = id=>document.getElementById(id);
const data=JSON.parse($('payload').textContent), ds=data.dates, px=data.prices, last=ds.length-1;
let t=last,k=0,n=20,found,chosen,layout;
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const pct=(val,digits=2)=>val==null?'—':(val>0?'+':'')+val.toFixed(digits)+'%';
const cls=v=>v>0?'up':v<0?'down':'';
const rel=(i,j=0)=>Match.change(data,i,k,j);
const names=['指数共振','领涨板块带动','证券板块涨停','短线增量资金','上涨时基差收窄'];
const state=s=>'<span class="badge '+(s==='满足'?'yes':s==='不满足'?'no':'')+'">'+esc(s==='数据不足'?'待核':s)+'</span>';
const teal='#0a8264', violet='#7862ca';
const drawLine=(values,x,y)=>values.map((v,i)=>v==null?'':((i===0||values[i-1]==null)?'M':'L')+x(i).toFixed(2)+' '+y(v).toFixed(2)).join(' ');
function spark(i,index,color){
  const a=px.slice(Math.max(0,i-20),i+1).map(p=>p[index]),valid=a.filter(x=>x!==null);
  if(valid.length!==a.length||a.length<2)return '';
  const min=Math.min(...a),max=Math.max(...a);
  const d=drawLine(a,j=>2+96*j/(a.length-1),v=>35-31*(v-min)/(max-min||1));
  return '<svg aria-hidden="true" viewBox="0 0 100 40" preserveAspectRatio="none" class="spark"><path d="'+d+' L98 39H2Z" fill="'+color+'" opacity=".07"/><path d="'+d+'" stroke="'+color+'" stroke-width="1.7" vector-effect="non-scaling-stroke" stroke-linejoin="round" stroke-linecap="round" fill="none"/></svg>';
}
function cards(){
  $('cards').innerHTML=data.labels.map((label,j)=>{
    const val=px[t][j], ch=Match.change(data,t-1,j,1);
    return '<button class="card '+(j===k?'selected':'')+'" data-code="'+j+'" aria-pressed="'+(j===k)+'"><span class="cardline"><b>'+label+'</b><span class="code">'+data.codes[j].slice(2)+'</span></span><span class="cardline"><span><strong>'+(val===null?'—':val.toFixed(2))+'</strong><span class="val '+cls(ch)+'">'+pct(ch)+'</span></span>'+spark(t,j,ch>0?'#cc554e':teal)+'</span></button>';
  }).join('');
}
function signals(){
  const r=data.reviews[ds[t]];
  $('summary').innerHTML=r?'<span>满足 <b>'+r.confirmed+'</b></span><span>未满足 <b>'+(5-r.possible)+'</b></span><span>待核 <b>'+(r.possible-r.confirmed)+'</b></span>':'该日未保存收盘复盘';
  $('checks').innerHTML=names.map((label,j)=>'<div class="signal"><span><b class="num">0'+(j+1)+'</b>'+label+'</span>'+state(r?.signals[j].status||'无记录')+'</div>').join('');
  $('ice').innerHTML='<div class="sub"><svg width="18" height="18" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.45"><path d="M10 1v18M2 5l16 10M2 15 18 5M7 3l3 3 3-3M7 17l3-3 3 3M2 9l4-2-1-4M15 17l-1-4 4-2M5 17l1-4-4-2M18 9l-4-2 1-4"/></svg>单日情绪冰点</div>'+state(r?.ice||'无记录');
  $('detail').disabled=!r;
}
function draw(){
  const svg=$('trend'),w=$('plot').clientWidth,h=$('plot').clientHeight;
  const f=chosen?.i, past=Array.from({length:21},(_,j)=>rel(t,j-20));
  const analog=f==null?[]:Array.from({length:21+n},(_,j)=>rel(f,j-20));
  const values=[0,...past,...analog].filter(Number.isFinite);
  const scale=Math.max(.1,Math.max(...values)-Math.min(...values))/4;
  const factor=10**Math.floor(Math.log10(scale)),step=[1,1.5,2,2.5,3,4,5,6,8,10].find(q=>q*factor>=scale)*factor;
  const top=Math.max(step,Math.ceil((Math.max(...values)+.001)/step)*step);
  const bottom=Math.min(-step,Math.floor((Math.min(...values)-.001)/step)*step);
  const x=j=>46+(w-65)*j/(20+n), y=v=>17+(h-58)*(top-v)/(top-bottom);
  layout={x,y,past,analog,w,h};
  let marks='<rect x="'+x(20)+'" y="4" width="'+(w-6-x(20))+'" height="'+(h-40)+'" rx="5" fill="#f6f5fc"/>';
  for(let v=bottom;v<=top+step/10;v+=step){
    marks+='<path stroke="'+(Math.abs(v)<1e-6?'#b1c4bf':'#dde6e4')+'" stroke-dasharray="'+(Math.abs(v)<1e-6?'0':'3 4')+'" d="M46 '+y(v)+'H'+(w-10)+'"/><text x="37" y="'+(y(v)+4)+'" text-anchor="end">'+Number(v.toFixed(2))+'%</text>';
  }
  const ticks=w<500?[0,10,20,20+n]:[0,5,10,15,20,...[5,10,15,20].filter(a=>a<=n).map(a=>20+a)];
  for(const j of ticks)marks+='<text x="'+x(j)+'" y="'+(h-14)+'" text-anchor="middle" '+(j===20?'fill="#075f4e" font-weight="600"':'')+'>'+(j===20?'对齐日':(j>20?'+':'')+(j-20)+'日')+'</text>';
  marks+='<path d="M'+x(20)+' 4V'+(h-35)+'" stroke="#9faeae" stroke-dasharray="4 4"/>';
  const line=(a,c,width,offset=0,dash='')=>'<path fill="none" stroke="'+c+'" stroke-linecap="round" stroke-linejoin="round" stroke-width="'+width+'" stroke-dasharray="'+dash+'" d="'+drawLine(a,j=>x(j+offset),y)+'"/>';
  if(analog.length){
    marks+=line(analog.slice(0,21),violet,2.1)+line(analog.slice(20),violet,2.1,20,'5 4');
    marks+='<circle cx="'+x(20+n)+'" cy="'+y(analog[20+n])+'" r="3.5" fill="'+violet+'"/>';
  }
  if(past.every(Number.isFinite))marks+=line(past,teal,2.6)+'<circle cx="'+x(20)+'" cy="'+y(0)+'" r="4" fill="'+teal+'" stroke="white" stroke-width="1.5"/>';
  svg.setAttribute('viewBox','0 0 '+w+' '+h);
  svg.innerHTML='<g font-size="11" fill="#70827f">'+marks+'</g><g id="hover"></g>';
  $('legend').innerHTML='<span><em style="background:'+teal+'"></em>'+ds[t]+' · '+data.labels[k]+'</span>'+(chosen?'<span><em style="background:'+violet+'"></em>'+ds[f]+' · 历史样本</span>':'');
  $('seriesNote').textContent=!past.every(Number.isFinite)?'所选指数缺少完整的 20 日走势。':chosen?'两日收盘对齐到 0%。虚线为历史样本后续走势。':'左侧为所选日之前的走势，当前没有匹配样本。';
  $('tip').hidden=true;$('why').disabled=!chosen;
}
$('plot').onpointermove=e=>{
  const {x,y,past,analog,w,h}=layout;
  const j=Math.max(0,Math.min(20+n,Math.round((e.clientX-$('plot').getBoundingClientRect().left-46)*(20+n)/(w-65))));
  let text='',marks='<path d="M'+x(j)+' 6V'+(h-36)+'" stroke="#8fa5a2"/>';
  for(const [arr,base,color] of [[past,t,teal],[analog,chosen?.i,violet]])if(Number.isFinite(arr[j])){
    text+='<div>'+ds[base+j-20]+'　'+pct(arr[j])+'</div>';
    marks+='<circle cx="'+x(j)+'" cy="'+y(arr[j])+'" r="4" fill="'+color+'" stroke="white"/>';
  }
  $('hover').innerHTML=marks;$('tip').innerHTML=text;$('tip').hidden=!text;
  $('tip').style.left=Math.max(0,x(j)>w-182?x(j)-171:x(j)+9)+'px';
};
$('plot').onpointerleave=()=>{$('tip').hidden=true;$('hover').innerHTML=''};
function results(){
  $('coverage').textContent=found.reason||('从 '+found.available.toLocaleString('en-US')+' 个候选日选出 '+found.list.length+' 段不重叠样本 · 距离越小越相似 · 收益按'+data.labels[k]+'计算');
  $('export').disabled=!found.list.length;
  $('matches').innerHTML=found.list.map(({i,dist},a)=>{
    const title=data.titles[ds[i]]?.names.join(' / ')||'—';
    return '<tr data-rank="'+a+'" class="'+(chosen.i===i?'selected':'')+'"><td><button class="link" aria-label="对照 '+ds[i]+'">'+ds[i]+'</button></td><td><span class="meter"><u style="width:'+100/(1+dist)+'%"></u></span>'+dist.toFixed(3)+'</td><td>'+spark(i,k,'#7061bd')+'</td>'+[5,10,20].map(d=>'<td class="'+cls(rel(i,d))+'">'+pct(rel(i,d))+'</td>').join('')+'<td>'+esc(title)+'</td></tr>';
  }).join('');
  const a=found.list.map(x=>rel(x.i,n)).sort((a,b)=>a-b),m=a.length;
  $('stats').textContent=m?'上述 '+m+' 个样本后 '+n+' 日的中位变化为 '+pct((a[Math.floor(m/2)]+a[Math.floor((m-1)/2)])/2)+'，范围 '+pct(a[0])+' 至 '+pct(a[m-1])+'。选择一行可切换上方对照。':'请尝试更换检索条件。';
}
const reviewDays=Object.keys(data.reviews).sort().reverse();
for(const m of new Set(reviewDays.map(day=>day.slice(0,7)))){
  $('logMonth').add(new Option(m.replace('-', ' 年 ')+' 月',m));
}
$('logMonth').onchange=$('logKind').onchange=$('logQuery').oninput=logs;
function logs(){
  const month=$('logMonth').value, q=$('logQuery').value.trim().toLowerCase();
  const kind=$('logKind').value;
  const rows=reviewDays.filter(day=>{
    const s=data.reviews[day].market;
    if(kind==='gaps'&&!s.warnings.length)return false;
    if(kind==='broker'&&!(s.broker_limit_up>0))return false;
    return day.startsWith(month)&&(day.includes(q)||data.titles[day]?.names.some(name=>name.toLowerCase().includes(q)));
  });
  $('logCount').textContent=rows.length+' / '+reviewDays.length+' 天';
  $('log').innerHTML=rows.map(day=>{
    const s=data.reviews[day].market, a=data.titles[day];
    return '<div class="entry '+(day===ds[t]?'active':'')+'"><button class="link" data-day="'+day+'">'+day+'</button><span>'+esc(a?.names.join(' / ')||'暂无同日标题')+'</span><small>券商涨停 '+(s.broker_limit_up??'—')+' 家　涨停 '+(s.limit_up??'—')+' 家　跌停 '+(s.limit_down??'—')+' 家</small>'+(s.warnings.length?'<span class="gap-note" title="'+esc(s.warnings.join('；'))+'">待核</span>':'')+state(s.environment.label)+'</div>';
  }).join('')||(reviewDays.length?'<p>没有匹配的复盘，请调整筛选条件或关键词。</p>':'<p>没有保存的收盘复盘。</p>');
}
function search(){
  found=Match.find(data,t,$('mode').value,$('titled').checked);
  chosen=found.list[0];draw();results();
}
function move(i,msg=''){
  t=Math.max(20,Math.min(i,last));$('day').value=ds[t];
  $('prev').disabled=t===20;$('next').disabled=$('latest').disabled=t===last;
  $('notice').textContent=msg;
  const env=data.reviews[ds[t]]?.market.environment;
  $('asof').innerHTML=['截至 '+ds[last],ds.length.toLocaleString('en-US')+' 个交易日',env?'20 周分类 '+env.label:'仅有历史行情'].map(v=>'<span>'+esc(v)+'</span>').join('');
  cards();signals();logs();search();
}
$('cards').onclick=e=>{const b=e.target.closest('[data-code]');if(!b)return;k=+b.dataset.code;cards();draw();results()};
$('horizons').onclick=e=>{if(!e.target.dataset.n)return;n=+e.target.dataset.n;for(const b of $('horizons').children)b.classList.toggle('active',b===e.target);draw();results()};
$('matches').onclick=e=>{
  const el=e.target.closest('tr');if(!el)return;
  chosen=found.list[+el.dataset.rank];draw();results();
  $('compare').scrollIntoView({block:'nearest'});
};
$('log').onclick=e=>{if(e.target.dataset.day){move(ds.indexOf(e.target.dataset.day));window.scrollTo(0,0)}};
$('day').min=ds[20];$('day').max=ds[last];
$('day').onchange=e=>{
  const d=e.target.value,i=ds.indexOf(d);
  if(i<20){$('day').value=ds[t];$('notice').textContent='该日没有可用行情，仍显示 '+ds[t]+'。请选择其他交易日。';return}
  move(i);
};
$('prev').onclick=()=>move(t-1);$('next').onclick=()=>move(t+1);$('latest').onclick=()=>move(last);
$('mode').onchange=$('titled').onchange=search;
function openModal(title,content){
  $('modalTitle').textContent=title;$('content').innerHTML=content;$('modal').showModal();$('modal').scrollTop=0;
}
$('close').onclick=()=>$('modal').close();
$('modal').onclick=e=>{if(e.target===$('modal')&&e.clientX<$('modal').getBoundingClientRect().left)$('modal').close()};
$('detail').onclick=()=>{
  const r=data.reviews[ds[t]];
  const body=[...r.signals,...r.ice_conditions].map((s,i)=>'<tr><td>'+esc(s.name)+'</td><td>'+esc(s.reason??(s.value==null?'缺数据':s.id==='limit_down'?s.value+' 家':pct(s.value)))+'</td><td>'+state(s.status)+'</td></tr>').join('');
  openModal('规则核对 · '+ds[t],'<p>满足项数范围为 '+r.confirmed+' 至 '+r.possible+' 项。三项门槛为「'+r.thresholds[3]+'」，四项门槛为「'+r.thresholds[4]+'」。</p><table><tbody>'+body+'</tbody></table><p>冰点要求后三项全部满足。存在一项不满足即可排除，缺数据不填零。</p><h3>市场环境</h3><p>'+esc(r.market.environment.label)+' · 采用截至 '+esc(r.market.environment.end||'未知')+' 的完整交易周。收盘差距不能证明盘中共振。</p><p>'+esc(r.market.source)+' '+esc(r.market.retrieved_at||'')+(r.market.rechecked_at?' · 复核 '+esc(r.market.rechecked_at):'')+'<br>'+esc(r.observation_source||'')+esc(r.market.warnings.join('；'))+'</p>');
};
$('why').onclick=()=>{
  const i=chosen.i;
  const vals=found.keys.map((key,j)=>{
    const fmt=v=>key===6?v.toFixed(2)+' 倍':key>=4?v.toFixed(2)+' 点':v.toFixed(2)+'%';
    return '<tr><td>'+Match.names[key]+'</td><td>'+fmt(data.features[t][key])+'</td><td>'+fmt(data.features[i][key])+'</td></tr>';
  }).join('');
  const title=data.titles[ds[i]];
  openModal('匹配依据 · '+ds[i],'<p>标准化距离 '+chosen.dist.toFixed(3)+'。比较 '+ds[t]+' 和历史样本 '+ds[i]+' 前 20 日的市场特征。</p><table><thead><tr><th>指标</th><th>复盘日</th><th>相似日</th></tr></thead><tbody>'+vals+'</tbody></table><h3>当日文章</h3><p>'+esc(title?.names.join(' / ')||'本地未收录同日文章')+'</p><p>'+(title?(title.verified?'按本人来源标记匹配。':'公开对齐表收录，未独立确认署名。'):'')+'历史收益和标题内容不参与距离计算。差值单位为百分点。</p><button id="jump">以该日重新检索</button>');
  $('jump').onclick=()=>{$('modal').close();move(i);window.scrollTo(0,0)};
};
$('how').onclick=()=>openModal('计算说明','<h3>如何使用</h3><p>选择日期或切换指数，点击历史样本行查看走势。切换指数只改变展示的涨跌幅和曲线。历史检索始终比较整个市场。</p><h3>历史相似度</h3><p>趋势模式使用上证 5 日、20 日涨跌，距 21 个收盘价最高点的回撤，以及 20 个日收益的总体标准差。综合模式增加创业板与上证、沪深 300 与中证 1000 的 5 日涨幅差。量价模式再加入沪市 5 日与 20 日均成交额之比，排除缺值和零值。</p><p>每个特征的差值除以当时可选历史的总体标准差，再等权计算均方根距离。条形长度为 1 / (1 + 距离)，不代表胜率。没有使用样本的未来涨跌决定排名。</p><h3>样本独立性</h3><p>候选日最晚在复盘日前 41 个交易日。每段由前 20 日、对齐日和后 20 日组成，按距离从小到大去除重叠，最多保留 8 段。相邻片段仍可能处于同一行情，不能据此推断未来。</p><h3>数据范围</h3><p>'+ds[0]+' 至 '+ds[last]+' 四指数日线，按上证交易日对齐。五信号只显示已有收盘快照。文章来自同日标题索引或本人来源标记，未确认作者的标题只作线索。所有计算在此设备完成。</p>');
$('export').onclick=()=>{
  const lines=[['复盘日','展示指数','匹配模式','仅含文章','相似日','距离','后5日(%)','后10日(%)','后20日(%)','当日标题']];
  for(const a of found.list)lines.push([ds[t],data.labels[k],$('mode').selectedOptions[0].textContent,$('titled').checked?'是':'否',ds[a.i],a.dist.toFixed(6),...[5,10,20].map(v=>rel(a.i,v).toFixed(4)),data.titles[ds[a.i]]?.names.join(' / ')||'']);
  const csv=lines.map(row=>row.map((v,i)=>'"'+(i===9&&/^[\s]*[=+@-]/.test(v)?"'":'')+v.replaceAll('"','""')+'"').join(',')).join('\r\n');
  const a=document.createElement('a');
  a.href=URL.createObjectURL(new Blob(['\ufeff'+csv],{type:'text/csv;charset=utf-8'}));a.download='历史相似行情-'+ds[t]+'-'+data.labels[k]+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),5000);
};
function nav(){
  const current=window.scrollY<100?'#top':($('notes').getBoundingClientRect().top<window.innerHeight*.45||window.innerHeight+window.scrollY>=document.documentElement.scrollHeight-5)?'#notes':$('history').getBoundingClientRect().top<window.innerHeight*.45?'#history':'#top';
  document.querySelectorAll('nav a').forEach(a=>a.classList.toggle('active',a.hash===current));
}
window.addEventListener('scroll',nav,{passive:true});
move(t);new ResizeObserver(draw).observe($('plot'));
