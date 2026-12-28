import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {setTimeout as sleep} from 'node:timers/promises';
import assert from 'node:assert/strict';
const expected=JSON.parse(readFileSync('lang/manifest.json','utf8'));
const site='https://figcn.rainforest.org.cn';
const files=['plugins.json','plugin-history.json','fonts.json','injection.json'];
async function get(path,headers={}){
  const r=await fetch(site+path,{headers,redirect:'error',signal:AbortSignal.timeout(13000)});
  if(!r.ok)throw Error(path+' returned '+r.status);
  return r;
}
async function check(){
  const current=await (await get('/data/manifest.json')).json();
  assert.equal(current.version,expected.version,'Manifest version mismatch');
  await Promise.all(files.map(async name=>{
    const hash=expected.dictionaries[name].sha256;
    assert.equal(current.dictionaries[name].sha256,hash,name+' manifest mismatch');
    const bytes=await (await get('/data/'+name)).arrayBuffer();
    assert.equal(createHash('sha256').update(Buffer.from(bytes)).digest('hex'),hash,name+' content mismatch');
  }));
}
async function sync(){
  const key=process.env.FIGCN_QUEUE_READER;
  assert(key,'Missing queue reader');
  const response=await get('/api/publication?verify='+expected.version,{'x-queue-key':key});
  const manifest=await response.json();
  assert.equal(manifest.version,expected.version);
  console.log('Website verified GitHub revision',manifest.version);
}
if(process.env.GITHUB_EVENT_NAME==='workflow_dispatch'){
  try{await sync()}catch(error){console.warn('Refresh:',error.message)}
}
for(let attempt=0;attempt<6;attempt++){
  try{
    await check();
    console.log('Verified public dictionary revision',expected.version,files.join(', '));
    break;
  }catch(error){
    if(attempt===5)throw error;
    console.warn('Website check:',error.message);
    if(attempt===0 || attempt===3){
      try{await sync()}catch(e){console.warn('Refresh:',e.message)}
    }
    await sleep(12000);
  }
}
