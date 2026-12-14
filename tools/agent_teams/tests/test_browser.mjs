import {spawn} from 'node:child_process';
import {mkdtemp,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';

const delay = ms => new Promise(resolve=>setTimeout(resolve,ms));
const tmp = await mkdtemp(join(tmpdir(),'teams-browser-'));
const server = spawn('python',['-m','agent_teams'],{cwd:fileURLToPath(new URL('../',import.meta.url)),windowsHide:true,env:{...process.env,TEAM_PORT:'0',TEAM_DATA:join(tmp,'data')},stdio:['ignore','pipe','inherit']});
let chrome;
try {
 const url = await new Promise((resolve,reject)=>{server.stdout.once('data',data=>resolve(String(data).match(/http:\/\/127\.0\.0\.1:\d+/)[0]));server.once('error',reject)});
 const profile=join(tmp,'profile');
 chrome=spawn(process.env.TEAM_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe',['--headless','--disable-gpu','--disable-background-networking','--no-first-run','--disable-extensions','--remote-debugging-port=0','--user-data-dir='+profile,url],{windowsHide:true,stdio:'ignore'});
 let port;
 for(let i=0;i<100&&!port;i++){await delay(150);try{port=(await readFile(join(profile,'DevToolsActivePort'),'utf8')).split(/\r?\n/)[0]}catch{}}
 assert.ok(port,'Browser did not start');
 const pages=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();
 const ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);
 await new Promise(resolve=>ws.onopen=resolve);
 let seq=0;
 const pending=new Map();
 ws.onmessage=e=>{const msg=JSON.parse(e.data);pending.get(msg.id)?.(msg);pending.delete(msg.id)};
 async function evaluate(expression){
   const id=++seq;
   const reply=new Promise(resolve=>pending.set(id,resolve));
   ws.send(JSON.stringify({id,method:'Runtime.evaluate',params:{expression,returnByValue:true,awaitPromise:true}}));
   const {result}=await reply;
   if(result.exceptionDetails)throw Error(result.exceptionDetails.exception?.description||result.exceptionDetails.text);
   return result.result.value;
 }
 async function until(expression){for(let i=0;i<900;i++){if(await evaluate(expression))return;await delay(200)}throw Error('Timed out: '+expression+' '+await evaluate("document.querySelector('output')?.textContent"))}
 const click=async id=>evaluate("document.getElementById("+JSON.stringify(id)+").click()");
 const nav=async page=>evaluate("document.querySelector('[data-page="+page+"]').click()");
 async function fill(form,fields){await evaluate("for(const [key,value] of Object.entries("+JSON.stringify(fields)+")) document.getElementById("+JSON.stringify(form)+").elements[key].value=value")}
 const submit=async id=>evaluate("document.getElementById("+JSON.stringify(id)+").requestSubmit()");
 await until("typeof page!=='undefined'&&page==='projects'");
 await click('newProject');await fill('projectForm',{name:'First project',goal:'Read the file input.txt using read_file, then pass the proposal turn.'});
 await click('addProfile');await fill('agentForm',{name:'Writer',persona:'Read the project input carefully',custom:'verify numbers'});
 await evaluate("document.querySelector('#traits input').click()");await submit('agentForm');
 await until("page==='editor' && pf.name.value==='First project' && agents.length===1");
 await nav('agents');await evaluate("document.querySelector('#agentList button').click()");
 await fill('agentForm',{name:'Reader',persona:'Check every number'});await submit('agentForm');
 await until("agents[0]?.name==='Reader'");await evaluate("location.reload()");await until("typeof page!=='undefined'&&page==='projects'");
 await nav('agents');await until("$('agentList').textContent.includes('verify numbers')&&$('agentList').textContent.includes('Check every number')");
 await nav('connections');await click('newConnection');await submit('connectionForm');
 await until("connections.length===1");await evaluate("document.querySelectorAll('#connectionList button')[1].click()");
 const live=process.env.TEAM_LIVE_TEST==='1';
 if(live){
   await until("connections[0].models.includes('gemma4:e4b')");
   await evaluate("document.querySelectorAll('#connectionList button')[2].click()");
   await until("connections[0].tests['gemma4:e4b']?.ok");
   console.log('Ollama gemma4:e4b actual reply:',await evaluate("connections[0].tests['gemma4:e4b'].message"));
 }
 await nav('agents');await evaluate("document.querySelector('#agentList button').click();af.connection.selectedIndex=1;af.connection.onchange()");await submit('agentForm');await until("agents[0].connection_id");
 await click('newAgent');await fill('agentForm',{name:'Editor',persona:'Check grammar'});await evaluate("af.connection.selectedIndex=1;af.connection.onchange()");await submit('agentForm');await until("agents.length===2");
 async function createProject(name,secondProposes){
   await nav('projects');await click('newProject');await fill('projectForm',{name,goal:'Read input.txt using read_file, then pass the proposal turn.'});
   await evaluate("for(const row of document.querySelectorAll('#choices article')) row.querySelector('input').click()");
   await evaluate("document.querySelectorAll('#choices article')["+ (secondProposes?0:1)+"].querySelectorAll('input')[1].click()");
   await evaluate("const transfer=new DataTransfer(); transfer.items.add(new File(['Sample 42'],'input.txt'));pf.file.files=transfer.files".replace('const transfer','var transfer'));
   await submit('projectForm');await until("page==='detail'&&detail?.name==="+JSON.stringify(name));
 }
 if(live){
   await nav('agents');await evaluate("document.querySelectorAll('#agentList article')[1].querySelector('button').click()");
   await click('refreshAgentModels');await until("af.model.options.length>1");
   const other=await evaluate("[...af.model.options].map(o=>o.value).find(m=>m!==defaultModel)");
   await evaluate("af.model.value="+JSON.stringify(other)+";af.model.onchange()");
   await submit('agentForm');await until("agents[1].model==="+JSON.stringify(other));
   await evaluate("document.querySelectorAll('#agentList article')[1].querySelector('button').click()");
   assert.equal(await evaluate("af.model.value"),other);
   console.log('Edited agent persisted selected installed model:',other);
 }
 await createProject('Project one',false);
 assert.deepEqual(await evaluate("detail.members.map(m=>m.propose)"),[true,false]);
 const first=await evaluate("detail.id");
 await createProject('Project two',true);
 assert.deepEqual(await evaluate("detail.members.map(m=>m.propose)"),[false,true]);
 await nav('projects');
 await until("projects.length===2 && projects.every(p=>p.goal_preview && p.last_activity)");
 await evaluate("$('projectQuery').value='PROJECT TWO'; $('projectQuery').dispatchEvent(new Event('input'))");
 assert.deepEqual(await evaluate("[...document.querySelectorAll('#projectList h2')].map(el=>el.textContent)"),['Project two']);
 await evaluate("document.querySelector('#projectFilters [data-status=running]').click()");
 assert.ok(await evaluate("$('projectList').querySelector('.empty-state')"));
 await evaluate("document.querySelector('.empty-state button').click()");
 assert.equal(await evaluate("document.querySelectorAll('#projectList .project-row').length"),2);
 await evaluate("openProject("+JSON.stringify(first)+")");
 await evaluate(live?"document.querySelector('#controls button').click()":"$('mockStart').click()");
 await until("detail.run?.calls>0");await nav('agents');await evaluate("document.querySelector('#agentList button').click()");
 await fill('agentForm',{persona:'Updated perspective'});await submit('agentForm');await until("agents[0].persona==='Updated perspective'");
 await nav('projects');await evaluate("[...document.querySelectorAll('#projectList article')].find(a=>a.querySelector('h2').textContent==='Project one').querySelector('button').click()");
 await until("detail?.id==="+JSON.stringify(first)+" && detail.members[0].persona==='Updated perspective'");
 assert.equal(await evaluate("detail.run_members[0].persona"),'Check every number');
 if(live){await until("document.querySelector('#events').textContent.includes('proposal_pass')||document.querySelector('#events').textContent.includes('proposed')");console.log('Actual project action:',await evaluate("$('events').querySelector('summary').textContent"))}
 await evaluate("[...document.querySelectorAll('#controls button')].find(b=>b.textContent==='종료').click()");
 await until("detail.run.status==='ended'");await evaluate(live?"document.querySelector('#controls button').click()":"$('mockStart').click()");
 await until("detail.run_members[0].persona==='Updated perspective'");await evaluate("[...document.querySelectorAll('#controls button')].find(b=>b.textContent==='종료').click()");
 await nav('projects');await evaluate("[...document.querySelectorAll('#projectList article')].find(a=>a.querySelector('h2').textContent==='Project two').querySelector('button').click()");await until("detail?.name==='Project two'");
 assert.equal(await evaluate("detail.run"),null);console.log('Browser verified profile persistence, two projects, proposal rights, and run snapshots.');
 if(!live){
   await click('mockStart');
   await until("document.querySelector('#events .pill.applied')");
   assert.ok(await evaluate("document.querySelector('#events .reply strong') && document.querySelector('#events .ballot')"));
   assert.equal(await evaluate("document.querySelectorAll('#events .thread[open]').length"),0);
   await evaluate("document.querySelector('.thread:has(.pill.applied) > summary').click(); document.querySelector('.thread:has(.pill.applied) .reply-profile summary').click()");
   assert.ok(await evaluate("detail.run_members.some(m=>m.persona===document.querySelector('.reply-profile[open] p')?.textContent)"));
   await evaluate("document.querySelector('.thread:has(.pill.applied)').open=true;document.querySelector('.thread:has(.pill.applied) .change').open=true");
   await evaluate("refresh(detail.id)");
   assert.ok(await evaluate("document.querySelector('.change[open] pre').textContent.length>0"));
   await nav('projects');await click('newProject');
   await fill('projectForm',{name:'Segmented browser case',goal:'Translate each line into a separate file'});
   await evaluate("var uploadFile=new DataTransfer();uploadFile.items.add(new File(['first\\nsecond\\nthird'],'long.txt'));pf.file.files=uploadFile.files;pf.file.dispatchEvent(new Event('change'));pf.segmented.click()");
   await fill('projectForm',{target:'translated.txt',chunkLines:'2'});
   await evaluate("document.querySelector('#choices input').click()");
   await submit('projectForm');await until("page==='detail' && detail?.file_work?.total===3");
   assert.ok(await evaluate("$('workProgress').textContent.includes('0 / 3') && $('mockStart').disabled"));
   await evaluate("location.reload()");await until("typeof detail!=='undefined' && detail?.file_work?.target==='translated.txt'");
   console.log('Browser verified discussion replies, tallies, expandable changes, segmented setup and deep link.');
 }
 ws.close();
} finally {chrome?.kill();server.kill()}
