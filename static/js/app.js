const $=id=>document.getElementById(id);
function show(id,data){const el=$(id);el.classList.remove("hidden");el.innerHTML="<div class='json'>"+escapeHtml(typeof data==="string"?data:JSON.stringify(data,null,2))+"</div>";}
function escapeHtml(s){return String(s).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;");}
async function post(url,data){const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});const j=await r.json();if(!r.ok)throw new Error(j.error||"请求失败");return j;}

let productType="part",brandMode="with_brand";
const productTypeNames={part:"电动工具零件",machine:"电动工具整机",other:"其他商品"};
function hasUnsavedProductInput(){return ["brand","model","product_name","info","packetText","importText"].some(id=>$(id)&&$(id).value.trim())||configs.some(x=>String(x).trim());}
function resetProductForm(){["brand","model","product_name","info","packetText","importText","promptPreview"].forEach(id=>{if($(id))$(id).value="";});configs=[];renderConfigs();if($("importStatus"))$("importStatus").textContent="";if($("packetStatus"))$("packetStatus").textContent="";}
function setProductType(nextType,initial=false){
 if(nextType===productType&&!initial)return;
 if(!initial&&hasUnsavedProductInput()){
  const ok=confirm("当前商品表单已有填写内容。切换类型前请先复制或保存需要保留的资料。继续切换将清空当前表单，是否继续？");
  if(!ok)return;
  resetProductForm();
 }
 productType=nextType;
 document.querySelectorAll("[data-type]").forEach(x=>{const active=x.dataset.type===nextType;x.classList.toggle("active",active);x.setAttribute("aria-pressed",active?"true":"false");});
 if($("selectedTypeNote"))$("selectedTypeNote").textContent="当前创建："+productTypeNames[nextType];
 if($("configs"))$("configs").classList.toggle("hidden",nextType!=="machine");
 if($("model"))$("model").placeholder=nextType==="part"?"例如 629932-8 或 N149721":nextType==="machine"?"例如 JM-125A 或 RB-809S":"例如 商品型号或编号";
 if($("product_name"))$("product_name").placeholder=nextType==="part"?"例如 电机、转子、定子、开关":nextType==="machine"?"例如 无刷角磨机":"例如 商品名称";
}
document.querySelectorAll("[data-type]").forEach(b=>b.onclick=()=>setProductType(b.dataset.type));
setProductType("part",true);
if($("withBrand")) $("withBrand").onclick=()=>{brandMode="with_brand";$("withBrand").classList.add("active");$("noBrand").classList.remove("active")};
if($("noBrand")) $("noBrand").onclick=()=>{brandMode="no_brand";$("noBrand").classList.add("active");$("withBrand").classList.remove("active")};

let configs=[];
function renderConfigs(){if(!$("configList"))return;$("configList").innerHTML=configs.map((x,i)=>`<div class="config"><input value="${escapeHtml(x)}" data-i="${i}"><button onclick="removeConfig(${i})">删除</button></div>`).join("");document.querySelectorAll("#configList input").forEach(e=>e.oninput=()=>configs[e.dataset.i]=e.value);}
window.removeConfig=i=>{configs.splice(i,1);renderConfigs()};
if($("addConfig")) $("addConfig").onclick=()=>{configs.push("");renderConfigs()};

if(false && $("analyzeBtn")) $("analyzeBtn").onclick=async()=>{
 try{
  const data={product_type:productType,brand:$("brand").value,model:$("model").value,product_name:$("product_name").value,info:$("info").value,brand_mode:brandMode,configurations:configs.slice(),use_web:$("useWeb").checked};
  $("analyzeBtn").disabled=true;$("analyzeBtn").textContent="AI分析中…";
  const result=await post("/api/analyze",data);window.analysis=result;show("analysis",result);$("generateBtn").disabled=false;
 }catch(e){alert(e.message)}finally{$("analyzeBtn").disabled=false;$("analyzeBtn").textContent="① AI分析商品"}
};
if(false && $("generateBtn")) $("generateBtn").onclick=async()=>{
 try{
  const data={product_type:productType,brand:$("brand").value,model:$("model").value,product_name:$("product_name").value,info:$("info").value,brand_mode:brandMode,configurations:configs,analysis:window.analysis,use_web:$("useWeb").checked};
  $("generateBtn").disabled=true;$("generateBtn").textContent="生成中…";show("output","AI正在生成…");const result=await post("/api/generate",data);show("output",result);
 }catch(e){alert(e.message)}finally{$("generateBtn").disabled=false;$("generateBtn").textContent="② 生成 Listing"}
};
if(false && $("lookupBtn")) $("lookupBtn").onclick=async()=>{try{const j=await post("/api/part-lookup",{part_number:$("partNumber").value,notes:$("partNotes").value});show("output",j)}catch(e){alert(e.message)}};
if(false && $("optimizeBtn")) $("optimizeBtn").onclick=async()=>{try{const j=await post("/api/optimize",{meta:$("meta").value,brand_mode:brandMode,title:$("oldTitle").value,description:$("oldDesc").value,hashtags:$("oldTags").value,notes:$("notes").value});show("output",j)}catch(e){alert(e.message)}};

// ChatGPT Plus assisted mode: all prompts generated locally on server, no paid API calls.
function collectPlusData(){
 if($("partNumber")) return {mode:"part_lookup",data:{part_number:$("partNumber").value,notes:$("partNotes").value}};
 if($("oldTitle")) return {mode:"optimize",data:{meta:$("meta").value,brand_mode:brandMode,title:$("oldTitle").value,description:$("oldDesc").value,hashtags:$("oldTags").value,notes:$("notes").value}};
 return {mode:"generate",data:{product_type:productType,brand:$("brand").value,model:$("model").value,product_name:$("product_name").value,info:$("info").value,brand_mode:brandMode,configurations:configs.slice(),use_web:$("useWeb").checked}};
}
// V1.6.1: never restore the old per-page cache. Drafts belong to one exact product.
const DRAFT_PREFIX='ozon_listing_import_draft_v161_';
let activeDraftKey=null, contextEpoch=0, promptSequence=0;
const normalizedIdentity=value=>String(value||'').trim().toUpperCase();
function draftKeyFor(v){
 const d=v.data;let identity;
 if(v.mode==='generate'){
  if(!String(d.model||d.product_name||d.info||'').trim())return null;
  identity=[d.product_type,d.brand,d.model||d.product_name||d.info,d.brand_mode];
 }else if(v.mode==='optimize'){
  if(!String(d.title||'').trim())return null;
  identity=[d.meta,d.title,d.brand_mode];
 }else{
  if(!String(d.part_number||'').trim())return null;
  identity=[d.part_number];
 }
 return DRAFT_PREFIX+location.pathname+'_'+JSON.stringify(identity.map(normalizedIdentity));
}
function draftRead(key){try{return key?localStorage.getItem(key)||'':''}catch(_e){return ''}}
function draftWrite(key,value){if(!key)return;try{if(value.trim())localStorage.setItem(key,value);else localStorage.removeItem(key)}catch(_e){}}
function clearDraftIfSame(key,value){
 if(key&&draftRead(key)===value)draftWrite(key,'');
}
function syncProductContext(){
 if(!$('importText'))return null;
 const next=draftKeyFor(collectPlusData());
 if(next!==activeDraftKey){
  contextEpoch++;activeDraftKey=next;
  // Never keep a previous prompt, packet or result when the product changes.
  ['promptPreview','packetText','importText'].forEach(id=>{if($(id))$(id).value=''});
  ['importStatus','packetStatus'].forEach(id=>{if($(id))$(id).textContent=''});
  ['output','analysis'].forEach(id=>{if($(id)){$(id).classList.add('hidden');$(id).replaceChildren()}});
  if(next&&draftRead(next)){
   $('importText').value=draftRead(next);
   $('importStatus').textContent='已恢复此商品未保存的JSON草稿，请确认内容后保存。';
  }
 }
 return next;
}
function packetUrl(v){
 return '/api/data-packet?model='+encodeURIComponent(v.data.model||'')+'&brand='+encodeURIComponent(v.data.brand||'');
}
async function preparePlusPrompt(){
 const key=syncProductContext(), epoch=contextEpoch, sequence=++promptSequence;
 const v=collectPlusData();
 if(!key)throw Error('请先填写当前商品资料');
 const isCurrent=()=>epoch===contextEpoch&&sequence===promptSequence&&key===draftKeyFor(collectPlusData());
 if(v.mode==='generate'&&v.data.product_type==='part'){
  let packet=$('packetText')?.value.trim();
  if(!packet&&v.data.model){
   try{
    const response=await fetch(packetUrl(v));const saved=await response.json();
    if(!isCurrent())throw Error('商品资料已切换，请重新生成当前商品指令');
    if(!response.ok)throw Error(saved.error||'读取Data Packet失败');
    packet=$('packetText')?.value.trim();
    if(!packet&&saved.found){
     packet=saved.output;
     if($('packetText'))$('packetText').value=packet;
     if($('packetStatus'))$('packetStatus').textContent='已读取当前零件的 Data Packet #'+saved.id;
    }
   }catch(e){
    if(!isCurrent())throw e;
    packet=$('packetText')?.value.trim();
    if($('packetStatus'))$('packetStatus').textContent='暂时无法读取已保存Data Packet，本次按当前商品资料生成指令。';
   }
  }
  if(packet)v.data.verified_data_packet=packet;
 }
 const r=await post('/api/chatgpt-prompt',{mode:v.mode,...v.data});
 if(!isCurrent())throw Error('商品资料已切换，请重新生成当前商品指令');
 $('promptPreview').value=r.prompt;return r.prompt;
}
async function copyPlus(){try{const txt=await preparePlusPrompt();await navigator.clipboard.writeText(txt);alert('指令已复制，请粘贴到 ChatGPT');}catch(e){alert('复制失败：'+e.message+'。可手动复制预览框中的文字。');}}
if($('copyPromptBtn')) $('copyPromptBtn').onclick=copyPlus;
if($('openChatBtn')) $('openChatBtn').onclick=()=>window.open('https://chatgpt.com/','_blank','noopener,noreferrer');
if($('importText')){
 ['brand','model','product_name','info','meta','oldTitle','partNumber'].forEach(id=>{
  if($(id)){ $(id).addEventListener('input',syncProductContext);$(id).addEventListener('change',syncProductContext);}
 });
 document.querySelectorAll('[data-type],#withBrand,#noBrand').forEach(button=>button.addEventListener('click',syncProductContext));
 // On a fresh page the product fields are blank, so no prior JSON can appear.
 if(!draftKeyFor(collectPlusData()))$('importText').value='';
 syncProductContext();
 $('importText').addEventListener('input',()=>{
  const key=syncProductContext();
  draftWrite(key,$('importText').value);
 });
}
if($('importBtn')) $('importBtn').onclick=async()=>{
 const button=$('importBtn');if(button.disabled)return;
 const key=syncProductContext(),v=collectPlusData(),output=$('importText').value;
 if(!key)return alert('请先填写当前商品资料');
 if(!output.trim())return alert('请先粘贴 ChatGPT 结果');
 draftWrite(key,output);button.disabled=true;
 const label=button.textContent;button.textContent='正在保存…';
 try{
  const result=await post('/api/import-listing',{mode:v.mode,input_data:v.data,output});
  clearDraftIfSame(key,output);
  const message=result.message+'，文案编号：'+result.listing_id+'。'+(result.draft?'请核验后再发布。':'前往文案库查看。');
  if(key===activeDraftKey){
   // Only clear the submitted JSON, not text the seller edited while saving.
   if($('importText').value===output)$('importText').value='';
   $('importStatus').textContent=message;
  }else alert('之前提交的商品：'+message);
 }catch(e){alert(e.message)}
 finally{button.disabled=false;button.textContent=label}
};
if($('analyzeBtn')) {$('analyzeBtn').textContent='① 生成 ChatGPT 分析指令';$('analyzeBtn').onclick=async()=>{try{const v=collectPlusData();const r=await post('/api/chatgpt-prompt',{mode:'analyze',...v.data});$('promptPreview').value=r.prompt;await navigator.clipboard.writeText(r.prompt);alert('分析指令已复制，请到 ChatGPT 核验商品资料。');}catch(e){alert(e.message)}};}
if($('generateBtn')) {$('generateBtn').disabled=false;$('generateBtn').textContent='② 生成 Listing 指令';$('generateBtn').onclick=copyPlus;}
if($('lookupBtn')) {$('lookupBtn').textContent='生成零件号核验指令';$('lookupBtn').onclick=copyPlus;}

if($('savePacketBtn')) $('savePacketBtn').onclick=async()=>{try{const key=syncProductContext(),epoch=contextEpoch,v=collectPlusData();const r=await post('/api/data-packet',{input_data:v.data,output:$('packetText').value});if(key===activeDraftKey&&epoch===contextEpoch)$('packetStatus').textContent='已保存 Data Packet #'+r.id;}catch(e){alert(e.message)}};
if($('loadPacketBtn')) $('loadPacketBtn').onclick=async()=>{try{const key=syncProductContext(),epoch=contextEpoch,v=collectPlusData();if(!v.data.model)throw Error('请先填写零件号');const res=await fetch(packetUrl(v));const r=await res.json();if(key!==activeDraftKey||epoch!==contextEpoch)return;if(!res.ok||!r.found)throw Error(r.error||'未找到当前品牌与零件号的 Data Packet');$('packetText').value=r.output;$('packetStatus').textContent='已读取 Data Packet #'+r.id;}catch(e){alert(e.message)}};
if($('copyPacketBtn')) $('copyPacketBtn').onclick=async()=>{const t=$('packetText').value;if(!t)return alert('Data Packet 为空');await navigator.clipboard.writeText(t);alert('已复制 Data Packet')};
function librarySection(title,content,kind='text'){
 const section=document.createElement('section');section.className='listing-section';
 const top=document.createElement('div');top.className='listing-section-head';
 const heading=document.createElement('h3');heading.textContent=title;top.appendChild(heading);
 const button=document.createElement('button');button.className='secondary';button.textContent='复制此部分';button.onclick=async()=>{await navigator.clipboard.writeText(Array.isArray(content)?content.join(' '):String(content||''));button.textContent='已复制 ✓';setTimeout(()=>button.textContent='复制此部分',1300)};top.appendChild(button);section.appendChild(top);
 if(Array.isArray(content)){const wrap=document.createElement('div');wrap.className='tag-list';content.forEach(t=>{const tag=document.createElement('span');tag.className='tag';tag.textContent=t;wrap.appendChild(tag)});section.appendChild(wrap)}
 else {const body=document.createElement('div');body.className='listing-body';body.textContent=content||'暂无内容';section.appendChild(body)}
 return section;
}
function parseListingOutput(out){if(out&&typeof out.raw_output==='string'){let raw=out.raw_output.trim();raw=raw.replace(/^```(?:json)?\s*/i,'').replace(/\s*```$/,'');try{return JSON.parse(raw)}catch(e){return {unparsed:out.raw_output}}}return out||{};}
let currentLibraryText='';
async function openLibraryListing(listingId){try{
 const r=await fetch('/api/listings/'+listingId);if(!r.ok)throw Error('获取失败');const j=await r.json();const out=parseListingOutput(j.output_data);const holder=$('librarySections');holder.replaceChildren();
 $('detailTitle').textContent=j.input_data.product_name||j.title;
 const revision=out._revision_meta;
 $('detailMeta').textContent='型号 / 零件号：'+(j.model||'—')+' · 记录 #'+j.id+(revision?' · ✓ 已修订 '+revision.revision_count+'次 · '+revision.version:' · 原始文案')+(out._review_status==='draft_pending_verification'?' · 待核验草稿':'');
 const badge=document.querySelector('.revisionBadge[data-id="'+j.id+'"]');if(badge && revision)badge.hidden=false;
 currentLibraryText=JSON.stringify(out,null,2);$('libraryOutput').textContent=currentLibraryText;
 if(out.unparsed){holder.appendChild(librarySection('原始文案（无法解析为 JSON）',out.unparsed));}
 else if(Array.isArray(out.listings)&&out.listings.length){
 holder.appendChild(librarySection('Part0｜Compatibility Analysis · 事实与适配核验',out.analysis_summary||''));
 out.listings.forEach((v,i)=>{
 if(out.listings.length>1){const sub=document.createElement('h2');sub.textContent='配置 '+(i+1)+'｜'+(v.configuration||'');holder.appendChild(sub)}
 [['Part1｜俄文 SEO 标题',v.part1_title_ru],['Part2｜标题中文翻译',v.part2_title_zh],['Part3｜俄文商品描述',v.part3_description_ru],['Part4｜商品描述中文翻译',v.part4_description_zh],['Part5｜俄文 SEO 标签',v.part5_hashtags],['Part6｜标签中文说明',v.part6_hashtags_zh],['Part7｜Комплектация · 俄文包装清单',v.part7_packaging_ru],['Part8｜包装清单中文',v.part8_packaging_zh]].forEach(([name,value])=>holder.appendChild(librarySection(name,value)));
 });
 if(Array.isArray(out.compatibility_table)){
  const sec=document.createElement('section');sec.className='listing-section';
  const heading=document.createElement('h3');heading.textContent='独立机器适配表 · 可直接截图';sec.appendChild(heading);
  const note=document.createElement('p');note.className='muted';note.textContent='仅展示资料支持的对应关系；核验等级 A=官方、B=独立公开维修资料。';sec.appendChild(note);
  if(out.compatibility_table.length){const table=document.createElement('table');table.className='compat-table';
    const header=document.createElement('tr');['机器型号','完整订货号','Type / 版本','地区','证据等级'].forEach(t=>{const th=document.createElement('th');th.textContent=t;header.appendChild(th)});table.appendChild(header);
    out.compatibility_table.forEach(row=>{const tr=document.createElement('tr');['model','order_number','type','region','evidence_level'].forEach(k=>{const td=document.createElement('td');td.textContent=row[k]||'—';tr.appendChild(td)});table.appendChild(tr)});sec.appendChild(table);
    const copy=document.createElement('button');copy.className='secondary';copy.textContent='复制表格';copy.onclick=()=>navigator.clipboard.writeText(out.compatibility_table.map(r=>[r.model,r.order_number,r.type,r.region,r.evidence_level].join('\t')).join('\n'));sec.appendChild(copy);
  }else{const msg=document.createElement('p');msg.textContent='暂无可核验的机器适配关系，未生成推测数据。';sec.appendChild(msg)}
  holder.appendChild(sec);
 }
 if(out.risk_check)holder.appendChild(librarySection('合规与风险检查',JSON.stringify(out.risk_check,null,2)));
 }else{holder.appendChild(librarySection('已保存内容',JSON.stringify(out,null,2)))}
 $('libraryListView').classList.add('hidden');$('libraryDetail').classList.remove('hidden');history.replaceState(null,'','/workspace?listing='+encodeURIComponent(listingId));window.scrollTo({top:0,behavior:'instant'});
 }catch(e){alert(e.message)}}
// Library list: search, ten rows per page, and isolated detail view.
const libraryRows=[...document.querySelectorAll('.library-record')];
const librarySearch=$('librarySearch'),libraryFilter=$('libraryFilter');
let libraryPage=1;const libraryPageSize=10;
function detectPart(row){
 const input=(()=>{try{return JSON.parse(row.dataset.input||'{}')}catch(e){return {}}})();
 const out=(()=>{try{return JSON.parse(row.dataset.output||'{}')}catch(e){return {}}})();
 const text=[row.dataset.title,row.dataset.model,out.master_title,...(out.listings||[]).flatMap(v=>[v.part1_title_ru,v.part2_title_zh,v.part7_packaging_ru,v.part8_packaging_zh])].filter(Boolean).join(' ');
 const pattern=/(?<![A-Za-z0-9])(?:[A-Z]{1,4}\d{4,8}(?:-[A-Z0-9]{1,4})?|\d{5,10}[A-Z0-9]{0,4}(?:-[A-Z0-9]{1,4})?)(?![A-Za-z0-9])/gi;
 const reject=/^(?:DCF|DCD|DCS|DCG|DCH|GSR|GSB|GWS|TD|DT|SB|BH|RB|ARS|CAM|JM|QD)\d/i;
 const matches=[...text.matchAll(pattern)].map(m=>m[0]).filter(x=>!reject.test(x));
 const explicit=[input.part_number,out.fact_packet?.part_number,out.part_number].filter(Boolean).map(String);
 const unique=[...new Set((explicit.length?explicit:matches).flatMap(x=>x.split(/\s*\/\s*/)).filter(x=>x&&!reject.test(x)))].slice(0,4);
 row.dataset.part=unique.join(' / ');row.querySelector('.library-part').textContent=unique.length?unique.join(' / '):'未识别';
}
async function editLibraryPart(row){
 const current=row.dataset.part||'';
 const entered=window.prompt('修改商品档案零件号（多个编号用 / 分隔）。仅修改档案，不自动改写原文案：',current);
 if(entered===null)return;
 const value=entered.trim();if(!value)return alert('请输入零件号');
 try{
  const res=await fetch('/api/listings/'+row.dataset.id+'/part-number',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({part_number:value})});
  const data=await res.json();if(!res.ok)throw Error(data.error||'保存失败');
  const input=JSON.parse(row.dataset.input||'{}');input.part_number=data.part_number;row.dataset.input=JSON.stringify(input);row.dataset.model=data.part_number;
  detectPart(row);renderLibraryPage();alert(data.message);
 }catch(e){alert('保存失败：'+e.message)}
}
document.querySelectorAll('.editLibraryPart').forEach(btn=>btn.addEventListener('click',()=>editLibraryPart(btn.closest('.library-record'))));
libraryRows.forEach(detectPart);
function filteredLibrary(){const q=(librarySearch?.value||'').trim().toLowerCase(),status=libraryFilter?.value||'all';return libraryRows.filter(r=>{
 const revised=!r.querySelector('.revisionBadge').hidden;
 return (status==='all'||(status==='revised'?revised:!revised))&&(!q||[r.dataset.id,r.dataset.part,r.dataset.model,r.dataset.title,r.textContent].join(' ').toLowerCase().includes(q));
});}
function renderLibraryPage(){if(!librarySearch)return;const rows=filteredLibrary(),pages=Math.max(1,Math.ceil(rows.length/libraryPageSize));libraryPage=Math.min(Math.max(libraryPage,1),pages);
 libraryRows.forEach(r=>r.classList.add('hidden'));rows.slice((libraryPage-1)*libraryPageSize,libraryPage*libraryPageSize).forEach(r=>r.classList.remove('hidden'));
 $('libraryEmpty').classList.toggle('hidden',rows.length!==0);$('libraryCount').textContent='共 '+rows.length+' 条 · 每页最多10条';$('libraryPageInfo').textContent='第 '+libraryPage+' / '+pages+' 页';$('libraryPrev').disabled=libraryPage<=1;$('libraryNext').disabled=libraryPage>=pages;
}
if(librarySearch){librarySearch.oninput=()=>{libraryPage=1;renderLibraryPage()};libraryFilter.onchange=()=>{libraryPage=1;renderLibraryPage()};$('libraryPrev').onclick=()=>{libraryPage--;renderLibraryPage()};$('libraryNext').onclick=()=>{libraryPage++;renderLibraryPage()};renderLibraryPage();}
document.querySelectorAll('.viewListing').forEach(b=>b.onclick=()=>openLibraryListing(b.dataset.id));
function backToLibrary(){if(!$('libraryListView'))return;$('libraryDetail').classList.add('hidden');$('libraryListView').classList.remove('hidden');history.replaceState(null,'','/workspace');renderLibraryPage();window.scrollTo({top:0,behavior:'instant'});}
document.querySelectorAll('[data-back-library]').forEach(b=>b.onclick=backToLibrary);
const initialListing=new URLSearchParams(location.search).get('listing');
if(initialListing&&document.querySelector('.viewListing[data-id="'+initialListing+'"]'))openLibraryListing(initialListing);
if($('copyLibrary')) $('copyLibrary').onclick=async()=>{await navigator.clipboard.writeText(currentLibraryText);alert('已复制完整 JSON')};

// V1.3.1: Plus is the default. API remains an explicitly labeled optional action.
if($('oneClickBtn')) $('oneClickBtn').onclick=async()=>{
 const button=$('oneClickBtn');const v=collectPlusData();
 if(v.mode==='optimize'&&!v.data.title.trim())return alert('请先输入旧商品标题');
 if(v.mode==='generate'&&!String(v.data.model||v.data.product_name||v.data.info||'').trim())return alert('请先输入商品型号、名称或资料');
 button.disabled=true;const label=button.textContent;button.textContent='正在整理完整指令…';
 try{const prompt=await preparePlusPrompt();
   try{await navigator.clipboard.writeText(prompt);alert('完整指令已复制！请粘贴到 ChatGPT，生成后把 JSON 粘贴回来保存。');}
   catch(e){alert('指令已生成，请在下方指令预览框中手动复制。');}
   $('chatPanel')?.scrollIntoView({behavior:'smooth'});
 }catch(e){alert('生成指令失败：'+e.message)}finally{button.disabled=false;button.textContent=label;}
};
if($('apiGenerateBtn')) $('apiGenerateBtn').onclick=async()=>{
 const button=$('apiGenerateBtn');const v=collectPlusData();
 if(!confirm('API 自动生成需要单独付费的 OpenAI API Key 和额度。确定继续？'))return;
 button.disabled=true;button.textContent='API 核验与生成中…';
 try{const r=await post('/api/one-click',{...v.data,mode:v.mode});location.href='/workspace?listing='+r.listing_id;}
 catch(e){alert('API 生成未保存：'+e.message)}finally{button.disabled=false;button.textContent='API 自动生成（需单独付费）';}
};

// Delete only the selected saved listing after confirmation.
document.querySelectorAll('.deleteListing').forEach(btn=>btn.onclick=async()=>{
 if(!confirm('确定永久删除文案 #'+btn.dataset.id+'？此操作不能撤销。'))return;
 try{const r=await fetch('/api/listings/'+btn.dataset.id,{method:'DELETE'});if(!r.ok)throw Error('删除失败');location.reload();}catch(e){alert(e.message)}
});

if(document.querySelector('.revisionBadge'))fetch('/api/revision-status').then(r=>r.json()).then(data=>{document.querySelectorAll('.revisionBadge').forEach(b=>{if(data[b.dataset.id]){b.hidden=false;b.title='修订'+data[b.dataset.id].revision_count+'次';}});renderLibraryPage();}).catch(()=>{});
