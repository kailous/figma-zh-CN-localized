import {existsSync,readFileSync,writeFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
export function entry(data) {
  const text = (v, n, chinese = false) => typeof v === 'string' && v.trim() === v && v.length > 0 &&
    v.length <= n && !/[\p{Cc}\u202a-\u202e\u2066-\u2069]/u.test(v) && (!chinese || /\p{Script=Han}/u.test(v));
  const {name, zh, creator, tagline, shortZh, keywords} = data || {};
  if (!text(name,200) || !text(zh,60,true) || !text(creator,200) || !text(tagline,800) ||
      !text(shortZh,240,true) || !Array.isArray(keywords) || !keywords.length ||
      keywords.length>12 || !keywords.every(k=>text(k,32,true))) return null;
  return {name, zh, creator, tagline, shortZh, keywords:[...new Set(keywords)]};
}


import {pathToFileURL} from 'node:url';

export function merge(release,archive,rules,queue){
  assert.equal(queue.schema,1);
  const latest=new Map(archive.history.map(row=>[row.id,row.revision]));
  const plugins=release.plugins;
  for(const row of queue.history){
    const {id,revision,state,record}=row;
    assert.match(id,/^[1-9]\d{14,21}$/);
    assert(Number.isSafeInteger(revision)&&revision>0);
    if(revision<=(latest.get(id)??0))continue;
    if(state==='published'){
      assert.deepEqual(entry(record),record);
      plugins[id]={...record,revision};
    }else{
      assert.equal(state,'withdrawn');
      assert.equal(record,null);
      delete plugins[id];
    }
    archive.history.push({id,revision,state,record});
    latest.set(id,revision);
  }
  release.version=createHash('sha256').update(JSON.stringify(plugins)).digest('hex');
  const {aliases,pinyin}=rules.fonts;
  const known=new Set(Object.keys(aliases).map(n=>n.toLowerCase()));
  for(const {en,zh,py} of queue.fonts){
    if(known.has(en.toLowerCase()))continue;
    assert(!Object.hasOwn(Object.prototype,en)&&/^[A-Za-z0-9][A-Za-z0-9 ._()+&'-]{0,99}$/.test(en));
    assert(typeof zh==='string' && zh.length<=100 && /\p{Script=Han}/u.test(zh) && typeof py==='string');
    aliases[en]=zh;
    pinyin[en]=py;
    known.add(en.toLowerCase());
  }
}
export function writeRelease(data){
  const files=['plugins.json','plugin-history.json','fonts.json','injection.json'];
  const injection=data[3];
  const rule=injection?.rules?.relative_time;
  assert(injection?.schema===1 && typeof rule?.enabled==='boolean' &&
    Array.isArray(rule.styles) && rule.styles.every(s=>['long','short','narrow'].includes(s)) &&
    injection.dictionary?.relative_time_locales?.en==='zh-CN', 'Invalid injection dictionary');
  const path='lang/manifest.json';
  const prior=existsSync(path)?JSON.parse(readFileSync(path)):null;
  const dictionaries={};
  for(const [i,f] of files.entries()){
    const text=JSON.stringify(data[i],null,2)+'\n';
    const digest=createHash('sha256').update(text).digest('hex');
    const old=prior?.dictionaries[f];
    dictionaries[f]=old?.sha256===digest ? old : {version:(old?.version??0)+1,updated_at:new Date().toISOString(),sha256:digest};
    writeFileSync('lang/'+f,text);
  }
  if(JSON.stringify(prior?.dictionaries)!==JSON.stringify(dictionaries)){
    writeFileSync(path,JSON.stringify({schema:1,version:(prior?.version??0)+1,updated_at:new Date().toISOString(),dictionaries},null,2)+'\n');
  }
}
if(import.meta.url===pathToFileURL(process.argv[1]).href){
  const data=['plugins','plugin-history','fonts','injection'].map(f=>JSON.parse(readFileSync('lang/'+f+'.json')));
  if(!process.argv.includes('--manifest-only')){
    const key=process.env.FIGCN_QUEUE_READER;
    assert(key);
    const response=await fetch('https://figcn.rainforest.org.cn/api/publication',{
      headers:{'x-queue-key':key},redirect:'error',signal:AbortSignal.timeout(45000)
    });
    assert(response.ok,'Queue HTTP '+response.status);
    merge(data[0],data[1],{fonts:data[2]},await response.json());
  }
  writeRelease(data);
  console.log(Object.keys(data[0].plugins).length,'plugins,',data[1].history.length,'revisions,',Object.keys(data[2].aliases).length,'fonts');
}
