// Node regression tests for the actual app.js event handlers, with a minimal
// DOM/storage/fetch adapter. No browser, live DB or OpenAI credentials needed.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {test}=require('node:test');
const code=fs.readFileSync(require('node:path').join(__dirname,'../static/js/app.js'),'utf8');

function boot(storage=new Map(), path='/new', request){
 const elements={},alerts=[],requests=[];
 class Element{
  constructor(id){this.id=id;this.value='';this.textContent=id;this.checked=true;this.disabled=false;this.dataset={};this.events={};this.classList={add(){},remove(){},toggle(){}};}
  addEventListener(name,fn){(this.events[name]??=[]).push(fn)}
  fire(name){for(const fn of this.events[name]||[])fn()}
  setAttribute(){} replaceChildren(){} scrollIntoView(){}
  async click(){if(this.disabled)return;const q=this.onclick?.();this.fire('click');await q}
 }
 const ids=path==='/new'?'brand model product_name info packetText importText importBtn promptPreview importStatus packetStatus selectedTypeNote configs configList useWeb addConfig withBrand noBrand copyPromptBtn openChatBtn oneClickBtn apiGenerateBtn output analysis savePacketBtn loadPacketBtn copyPacketBtn chatPanel':path==='/optimize'?'meta oldTitle oldDesc oldTags notes withBrand noBrand importText importBtn promptPreview importStatus oneClickBtn copyPromptBtn openChatBtn chatPanel':'partNumber partNotes importText importBtn promptPreview importStatus lookupBtn copyPromptBtn openChatBtn chatPanel';
 for(const id of ids.split(' '))elements[id]=new Element(id);
 const types=path==='/new'?['part','machine','other'].map(t=>{const e=new Element(t);e.dataset.type=t;return e}):[];
 const doc={getElementById:id=>elements[id]||null,querySelectorAll:s=>s==='[data-type]'?types:s==='[data-type],#withBrand,#noBrand'?[...types,...['withBrand','noBrand'].map(x=>elements[x]).filter(Boolean)]:[],querySelector:()=>null};
 const ok=data=>({ok:true,json:async()=>data});
 const fetch=async(url,opts)=>{
  const data=opts?.body?JSON.parse(opts.body):null;requests.push({url,data});
  if(request){const r=await request(url,data);if(r)return r;}
  if(url.startsWith('/api/data-packet'))return ok({found:false});
  if(url==='/api/chatgpt-prompt')return ok({prompt:JSON.stringify(data)});
  if(url==='/api/import-listing'){
   if(data.output.includes('WRONG'))return {ok:false,json:async()=>({error:'零件号不一致'})};
   return ok({listing_id:1,message:'已保存到文案库',draft:false});
  }
  return ok({});
 };
 const sandbox={document:doc,location:{pathname:path,search:''},localStorage:{getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)},window:{},navigator:{clipboard:{writeText:async()=>{}}},fetch,alert:x=>alerts.push(x),confirm:()=>true,URLSearchParams,encodeURIComponent,setTimeout};
 vm.runInNewContext(code,sandbox,{filename:'app.js'});
 function fill(id,value){elements[id].value=value;elements[id].fire('input')}
 function product(model,brand='Makita'){fill('brand',brand);fill('model',model);fill('product_name','开关')}
 return {elements,alerts,requests,storage,types,fill,product,sandbox};
}

test('ignore old page cache; clear successful draft and isolate new product',async()=>{
 const storage=new Map([['ozon_listing_import_draft_v160_/new','OLD']]);
 let v=boot(storage);assert.equal(v.elements.importText.value,'');
 v.product('127324-0');v.fill('importText','OLD_JSON');v.fill('packetText','OLD_PACKET');
 await v.elements.oneClickBtn.click();
 assert.ok(v.elements.promptPreview.value.includes('127324-0'));
 v.fill('model','650699-7');
 assert.equal(v.elements.importText.value,'');assert.equal(v.elements.packetText.value,'');assert.equal(v.elements.promptPreview.value,'');
 await v.elements.oneClickBtn.click();
 assert.ok(v.elements.promptPreview.value.includes('650699-7'));
 assert.ok(!v.elements.promptPreview.value.includes('OLD_PACKET'));
 v.fill('importText','CORRECT_JSON');await v.elements.importBtn.click();
 assert.equal(v.elements.importText.value,'');assert.ok(v.elements.importStatus.textContent.includes('已保存'));
 v=boot(storage);assert.equal(v.elements.importText.value,'');v.product('650699-7');assert.equal(v.elements.importText.value,'');
 v.fill('model','127324-0');assert.equal(v.elements.importText.value,'OLD_JSON');
});

test('failed save retains JSON for same item, not fresh or different item',async()=>{
 const storage=new Map();let v=boot(storage);
 v.product('650699-7');v.fill('importText','WRONG');await v.elements.importBtn.click();
 assert.equal(v.elements.importText.value,'WRONG');assert.ok(v.alerts.includes('零件号不一致'));
 v=boot(storage);assert.equal(v.elements.importText.value,'');
 v.product('127324-0');assert.equal(v.elements.importText.value,'');
 v.product('650699-7');assert.equal(v.elements.importText.value,'WRONG');
 v.fill('brand','Bosch');assert.equal(v.elements.importText.value,'');
});

test('a delayed Data Packet cannot be applied after changing product',async()=>{
 let finish;const v=boot(new Map(),'/new',(url)=>{
  if(url.startsWith('/api/data-packet'))return new Promise(resolve=>finish=resolve);
 });
 v.product('127324-0');const pending=v.sandbox.preparePlusPrompt();
 v.fill('model','650699-7');finish({ok:true,json:async()=>({found:true,output:'OLD_PACKET'})});
 await assert.rejects(pending,/商品资料已切换/);
 assert.equal(v.elements.packetText.value,'');assert.equal(v.elements.promptPreview.value,'');
});

test('optional Data Packet failure does not block fresh prompt',async()=>{
 const v=boot(new Map(),'/new',url=>{
  if(url.startsWith('/api/data-packet'))throw Error('temporary read failure');
 });
 v.product('650699-7');await v.elements.oneClickBtn.click();
 assert.ok(v.elements.promptPreview.value.includes('650699-7'));
 assert.ok(v.elements.packetStatus.textContent.includes('暂时无法读取'));
});

test('old title and separate product type retain original flow',async()=>{
 const v=boot();v.product('650699-7');v.fill('importText','OLD');
 await v.types[1].click();assert.equal(v.elements.importText.value,'');assert.equal(v.elements.model.value,'');
 const o=boot(new Map(),'/optimize');o.fill('oldTitle','Ротор 513704-0');await o.elements.oneClickBtn.click();
 assert.equal(JSON.parse(o.elements.promptPreview.value).mode,'optimize');
 o.fill('importText','OLD');o.fill('oldTitle','Статор 627080-7');assert.equal(o.elements.importText.value,'');
});

test('double-click import cannot submit duplicate while request pending',async()=>{
 let finish;const v=boot(new Map(),'/new',(url)=>{
  if(url==='/api/import-listing')return new Promise(resolve=>finish=resolve);
 });
 v.product('650699-7');v.fill('importText','CORRECT');
 const pending=v.elements.importBtn.click();await v.elements.importBtn.click();
 assert.equal(v.requests.filter(x=>x.url==='/api/import-listing').length,1);
 finish({ok:true,json:async()=>({listing_id:1,message:'已保存到文案库',draft:false})});
 await pending;assert.equal(v.elements.importText.value,'');
});
