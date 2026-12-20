'use strict';
const Match = (() => {
  const modes = {all:[0,1,2,3,4,5], price:[0,1,2,3], volume:[0,1,2,3,4,5,6]};
  const names = ['上证 5 日涨跌','上证 20 日涨跌','距窗口内高点','日涨跌波动率','创指 − 上证 · 5 日','沪深300 − 中证1000 · 5 日','5 日 / 20 日均成交额'];
  const good = (row,keys) => row && keys.every(k=>Number.isFinite(row[k]));
  function find(data,t,mode='all',titled=false,count=8){
    const keys=modes[mode],target=data.features[t],end=t-41;
    if(!good(target,keys)) return {list:[],reason:mode==='volume'?'该日量价数据不完整，可切回综合模式':'该日观察期数据不足，请换一个交易日'};
    const history=[];
    for(let i=20;i<=end;i++){
      const row=data.features[i];
      if(good(row,keys)) history.push(i);
    }
    if(history.length<60)return {list:[],reason:'可用于标准化的历史样本不足 60 日'};
    const sd=keys.map(k=>{
      const mean=history.reduce((s,i)=>s+data.features[i][k],0)/history.length;
      const variance=history.reduce((s,i)=>s+(data.features[i][k]-mean)**2,0)/history.length;
      return Math.sqrt(variance)||1;
    });
    const candidates=[];
    for(const i of history){
      if(titled && !data.titles[data.dates[i]])continue;
      if(data.prices.slice(i+1,i+21).some(p=>p.some(x=>!Number.isFinite(x))))continue;
      const diff=keys.map((k,j)=>(target[k]-data.features[i][k])/sd[j]);
      candidates.push({i,dist:Math.sqrt(diff.reduce((s,v)=>s+v*v,0)/keys.length),diff});
    }
    candidates.sort((a,b)=>a.dist-b.dist||b.i-a.i);
    const list=[];
    for(const row of candidates){
      if(list.every(r=>Math.abs(row.i-r.i)>40))list.push(row);
      if(list.length===count)break;
    }
    return {keys,list,available:candidates.length,reason:list.length?'':'暂无符合条件的样本，请更换日期或取消标题筛选'};
  }
  function change(data,i,k,n){
    const v=data.prices[i]?.[k],w=data.prices[i+n]?.[k];
    return v>0&&w>0 ? (w/v-1)*100 : null;
  }
  return {find,change,names,modes};
})();
if(typeof module!=='undefined')module.exports=Match;
