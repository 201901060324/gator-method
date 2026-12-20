const assert=require('node:assert/strict');
const Match=require('./similarity.js');
const N=1200,t=950, seq=Array.from({length:N},(_,i)=>i);
const data={dates:seq,prices:seq.map(i=>[i+1,i+2,i+3,i+4]),
  features:seq.map(i=>Array.from({length:7},(_,j)=>Math.sin(i*(j+1)/10))),
  titles:Object.fromEntries(seq.filter(i=>i%3===0).map(i=>[i,true]))};
const a=Match.find(data,t);
assert.equal(a.list.length,8);
for(const {i} of a.list){
  assert.ok(i+20<t-20);
  for(const {i:j} of a.list)assert.ok(j===i||Math.abs(i-j)>40);
}
assert.ok(Match.find(data,t,'all',true).list.every(x=>x.i%3===0));
assert.equal(Match.find(data,45).list.length,0);
assert.ok(Math.abs(Match.change(data,99,0,5)-5)<1e-10);
for(let i=t+1;i<N;i++){data.features[i].fill(99999);data.prices[i].fill(42)}
assert.deepEqual(a,Match.find(data,t));
const best=a.list[0].i;
data.prices[best+5][0]*=3;
assert.deepEqual(a,Match.find(data,t));
data.features[t][6]=null;
assert.equal(Match.find(data,t,'volume').list.length,0);
assert.deepEqual(a,Match.find(data,t));
if(process.argv[2]){
  const body=require('node:fs').readFileSync(process.argv[2],'utf8');
  const sample=JSON.parse(body.split('<script id="payload" type="application/json">')[1].split('</script>')[0]);
  const asof=sample.dates.length-1;
  for(const mode of Object.keys(Match.modes)){
    const res=Match.find(sample,asof,mode);
    assert.ok(res.list.length>0);
    for(const x of res.list)assert.ok(x.i+20<asof-20&&Number.isFinite(x.dist));
    console.log(mode,res.available,res.list.map(x=>sample.dates[x.i]).join(' '));
  }
}
console.log('历史样本间距、前视偏差、缺失值与筛选测试通过');
