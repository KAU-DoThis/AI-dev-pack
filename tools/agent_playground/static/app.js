"use strict";
const $ = id => document.getElementById(id);
const paths = {
  wallet:'M20 8V6H5a2 2 0 0 1 0-4h12v4M3 4v14a2 2 0 0 0 2 2h15V8M21 10h-5a3 3 0 0 0 0 6h5zM16 13h.2',
  plus:'M12 5v14M5 12h14',x:'M6 6l12 12M18 6L6 18',down:'m6 9 6 6 6-6', up:'M12 20V4M5 11l7-7 7 7',
  left:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2M9 3v18', activity:'M2 12h5l3-9 4 18 3-9h5',
  cpu:'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3',
  search:'M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0ZM16 16l5 5',
  reset:'M4 10a8.5 8.5 0 1 1 1.5 7M4 4v6h6',help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM9 9a3 3 0 1 1 4 3q-1 .5-1 2M12 17h.01',
  server:'M3 4h18v6H3zM3 14h18v6H3zM7 7h.1M7 17h.1',copy:'M9 9h12v12H9zM5 15H3V3h12v2',
  list:'M8 6h13M8 12h13M8 18h13M3 6h.2M3 12h.2M3 18h.2',square:'M5 5h14v14H5z',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 1 1 8 0v3M12 14v3',
  clock:'M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 0 1 19 0ZM12 6.5V12l3.5 2.5',
  cloud:'M6 13a5 5 0 1 1 8-6M8 20a4 4 0 0 1-.5-8 6 6 0 0 1 11.6 1A3.5 3.5 0 0 1 19 20ZM8 1v1M1 9H0M2 3l1 1m11 0 1-1',
  globe:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0ZM2 12h20M12 2q-9 10 0 20 9-10 0-20',
  book:'M5 3h10l4 4v14H5zM14 3v5h5M9 12h6m-6 4h5',check:'M5 12l4 4L19 6',
  msg:'M4 17a2 2 0 0 1-1-2V6a2 2 0 0 1 2-2h14q2 0 2 2v9q0 2-2 2H10l-6 4z',
  more:'M5 12h.3M12 12h.3M19 12h.3',bin:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  pen:'M4 16l-1 5 5-1L21 7l-4-4zM14 6l4 4',save:'M4 16v5h16v-5M12 3v12m-5-5 5 5 5-5',
  loader:'M21 12a9 9 0 1 1-9-9',play:'M6 4v16l14-8z',power:'M12 2v10M6 5a9 9 0 1 0 12 0',
  flow:'M4 4h5v5H4zM15 15h5v5h-5zM6.5 10v4q0 4 4 4H15M15 6h5m-2.5-2.5v5'
};
function ico(name) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="${name==='more'?3.5:1.8}" stroke-linecap="round" stroke-linejoin="round" class="${name==='loader'?'spin':''}"><path d="${paths[name]||''}"/></svg>`;
}
document.querySelectorAll('[data-icon]').forEach(e=>e.innerHTML=ico(e.dataset.icon));
const esc = value => String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const action=(op,label,icon,cls='',id='')=>`<button type="button" data-do="${op}" data-id="${esc(id)}" class="${cls}" title="${esc(label)}" aria-label="${esc(label)}">${ico(icon)}${cls.includes('icon')?'':esc(label)}</button>`;
const sprout=$('welcome').querySelector('svg').outerHTML.replace(/<defs>[\s\S]*?<\/defs>/,'')
  .replace('class="flame"','').replace('url(#ember)','#ff9e32').replace('url(#light)','#ffeb92');
const memoryLab=location.port==='8767';
const firstTab=memoryLab?'memory':'plan';
const ideas=memoryLab?[
 ['cloud','#edf5ff','#387ad9','내일 날씨','웹 검색과 출처 확인','서울 내일 날씨를 웹에서 검색해서 알려줘. 출처 링크도 줘.'],
 ['wallet','#e3f7ee','#098568','가상 잔액','블록과 미배분 자금 조회','생활비 블록 잔액과 미배분 자금은 각각 얼마야?'],
 ['save','#e3f7ee','#098568','이름 저장','첫 대화에서 보내기','내 이름은 민수야. 기억해 줘.'],
 ['msg','#edf5ff','#387ad9','이름 확인','새 대화에서 묻기','내 이름이 뭐야?'],
 ['book','#fff4df','#cd801d','여행 이야기','사건 요약 시험하기','어제 친구 소라와 제주도 여행을 준비하면서 한라산 등산용 등산화를 샀어.'],
 ['clock','#f1edff','#8661ce','여행 회상','사건 저장 후 묻기','내가 누구랑 어디로 여행 가려고 등산화를 샀지?']
]:[
 ['cloud','#edf5ff','#387ad9','오늘의 날씨','서울 날씨 확인하기','오늘 서울 날씨 어때?'],
 ['clock','#fff4df','#cd801d','현재 시각','지금 한국 시간 묻기','지금 한국은 몇 시야?'],
 ['globe','#e3f7ee','#098568','웹 검색','검색 결과와 출처 보기','웹 검색 도구를 사용해서 Python을 찾아줘. 지금 검색된 상위 세 문서의 제목과 URL이 필요해. 단순 답변으로 대체하지 말고 실제 검색을 포함한 계획을 실행해줘.'],
 ['book','#f1edff','#8661ce','본문 읽기','링크 내용 요약하기','지금 https://www.python.org/ 의 본문을 직접 조회하는 계획을 실행해줘. 첫 화면에 있는 파이썬 소개를 한국어로 번역하고 원문 링크를 남겨줘. 본문을 확인한 뒤에만 답해줘.']
];
$('ideas').innerHTML=ideas.map(([icon,bg,fg,title,subtitle],i)=>`<button class="idea" data-do="idea" data-id="${i}"><span class="tile" style="color:${fg};background:${bg}">${ico(icon)}</span><span><strong>${title}</strong><small>${subtitle}</small></span></button>`).join('');
const shell=$('shell'), input=$('input'), scroll=$('scroll'), modal=$('modal');
const moods={
  neutral:['평상시','M8 10v1m8-1v1M9 15q3 2 6 0'],
  happy:['기쁨','M6.5 10q1.5-3 3 0m5 0q1.5-3 3 0M8 14q4 7 8 0Z'],
  worried:['걱정','M6.5 9l3-1.5m5 0 3 1.5M8 11v1m8-1v1M9 16q3-2 6 0'],
  sad:['슬픔','M6.5 10q1.5 2 3 0m5 0q1.5 2 3 0M9 17q3-4 6 0M6 13v1.5'],
  angry:['화남','M6.5 8l3.5 2m4 0 3.5-2M9 11v.5m6-.5v.5M9 16q3-3 6 0']
};
const moodSelect=$('mood');
for(const [type,[label]] of Object.entries(moods))moodSelect.add(new Option(label,type));
function face(type){
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><path d="${moods[type][1]}"/></svg>`;
}
function renderMood(){
  const type=current()?.mood?.type;
  $('moodPicker').hidden=!type||current()?.plain;
  if(!type)return;
  if(moodSelect.value!==type)moodSelect.value=type;
  if($('moodPicker').dataset.mood!==type){
    $('moodPicker').dataset.mood=type;
    $('moodIcon').innerHTML=face(type);
  }
}
let sid=localStorage.getItem('fintris.lab.sid')||'', state={sessions:[]}, turnId='', tab=firstTab;
let busy=false, offline=false, stopped=false, refreshId=0, timer, toastId, accept, lastChat='', lastTrace='', lastRooms='';
const drafts=new Map();
const terminal = job => ['completed','failed','cancelled'].includes(job?.status);
const current = ()=> state.session;
const latest = ()=> current()?.turns.at(-1);
const selected = ()=> current()?.turns.find(t=>t.id===turnId)||latest();
const active = ()=> !!latest()&&!terminal(latest().job);
const fmtTime = date=> date?new Date(date).toLocaleTimeString('ko-KR',{hour12:false,hour:'2-digit',minute:'2-digit',second:'2-digit'}):'';
const labels={queued:'대기 중',running:'실행 중',waiting_for_user:'답변 필요',completed:'완료',failed:'실패',cancelled:'중단',idle:'대기 중'};
function responsive(){
  shell.classList.toggle('nav-open',innerWidth>820);
  shell.classList.toggle('ins-open',innerWidth>1150);
}
responsive();
for(const px of [820,1150])matchMedia(`(max-width:${px}px)`).addEventListener('change',responsive);
function toast(text){
  $('toast').textContent=text;$('toast').hidden=false;
  clearTimeout(toastId);toastId=setTimeout(()=>$('toast').hidden=true,2800);
}
async function api(route,body) {
  let r;
  try {r=await fetch('/api/'+route,{method:body?'POST':'GET',headers:{'X-Agent-Lab':'1','Content-Type':'application/json'},body:body?JSON.stringify(body):undefined,signal:AbortSignal.timeout(12000)})}
  catch {throw Error('로컬 서버에 연결할 수 없습니다. '+launcher()+'를 실행하세요.')}
  const data=await r.json();
  if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:'요청을 처리하지 못했습니다.');
  return data;
}
function choose(id){
  drafts.set(sid,input.value);
  sid=id||'';localStorage.setItem('fintris.lab.sid',sid);
  input.value=drafts.get(sid)||'';turnId='';lastChat=null;lastTrace='';tab=firstTab;
  $('messages').replaceChildren();$('trace').replaceChildren();$('sessionInfo').replaceChildren();
  $('welcome').hidden=true;
  if(innerWidth<=820)shell.classList.remove('nav-open');
}
async function refresh(){
  if(stopped)return;
  clearTimeout(timer);
  const seq=++refreshId;
  try{
    const data=await api('state?sid='+encodeURIComponent(sid)+(tab==='memory'?'&inspect=true':''));
    if(seq!==refreshId)return;
    if(!data.session){
      const next=data.sessions[0]||(await api('new',{}));
      if(seq!==refreshId)return;
      choose(next.id);return refresh();
    }
    state=data;offline=false;render();
  }catch(e){
    offline=true;$('live').className='err';$('live').textContent='오프라인';
    $('notice').hidden=false;$('notice').textContent=e.message;resize();
  }finally{
    if(seq===refreshId&&!stopped)timer=setTimeout(refresh,active()||!state.ready?650:2500);
  }
}
async function execute(op,extra={},after){
  if(busy)return;
  busy=true;refreshId++;clearTimeout(timer);resize();
  try {
    const res=await api(op,{sid,...extra});
    if(after)after(res);
    if(['send','answer','batch'].includes(op)){turnId='';lastChat='';tab=firstTab}
    if(op==='stop'){
      stopped=offline=true;
      $('notice').hidden=false;$('notice').textContent='서버를 종료했습니다. 다시 열려면 '+launcher()+'를 실행하세요.';
      $('live').textContent='종료됨';$('live').className='';return;
    }
  }catch(e){toast(e.message)}
  finally{busy=false;resize();if(!stopped)await refresh()}
}
function resize(){
  input.style.height='auto';input.style.height=input.scrollHeight+'px';
  const ask=latest()?.job.interaction;
  input.maxLength=ask?2000:8000;
  input.placeholder=current()?.plain?'모델에 직접 질문하기':ask?'추가 질문에 답하기':active()?'진행 중인 질문에 내용 추가하기':'초불이에게 메시지 보내기';
  $('batch').disabled=active()||busy||!state.ready||offline;
  moodSelect.disabled=active()||busy||offline||current()?.id!==sid;
  $('moodPicker').title=active()?'응답이 끝난 뒤 기분을 변경할 수 있어요.':'초불이 기분 선택';
  $('sendButton').disabled=busy||offline||!state.ready||!input.value.trim()||ask?.allowFreeText===false||current()?.id!==sid||(current()?.plain&&active());
  $('stopButton').hidden=!active();
  $('hint').textContent=active()?(ask?'답변 대기 중':current()?.plain?'응답 중':'Enter로 내용 추가'):'Shift + Enter 줄바꿈';
}
document.querySelector('.send').id='sendButton';
document.querySelector('.stop').id='stopButton';
function renderRooms(){
  const filter=$('filter').value.trim().toLowerCase();
  $('sn').textContent=state.sessions.length;
  const html=state.sessions.filter(r=>r.title.toLowerCase().includes(filter)).map(r=>
    `<div class="room ${r.id===sid?'sel':''}"><button data-do="room" data-id="${r.id}" title="${esc(r.title)}">${r.user?`<small class="owner">#${r.user}</small>`:ico(r.status==='idle'?(r.plain?'cpu':'msg'):r.status==='waiting_for_user'?'help':'loader')}<span>${esc(r.title)}</span></button>${action('menu','세션 메뉴','more','icon',r.id)}</div>`).join('')||'<div class="hint">검색 결과가 없어요.</div>';
  if(html!==lastRooms){$('rooms').innerHTML=html;lastRooms=html}
}
function link(url,label){
  try{if(!['https:','http:'].includes(new URL(url).protocol))throw Error()}catch{return esc(label)}
  return `<a href="${esc(url)}" target="_blank" rel="noreferrer noopener">${esc(label)}</a>`;
}
function rich(text){
  // Escape arbitrary model output, allowing just links, emphasis and code.
  const re=/\x60\x60\x60(?:[\w+-]*\n)?([\s\S]*?)\x60\x60\x60|\x60([^\x60\n]+)\x60|\*\*([^*\n]+)\*\*|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>\[\]()"']+)/g;
  let html='',start=0;
  for(const m of text.matchAll(re)){
    html+=esc(text.slice(start,m.index));
    if(m[1]!==undefined)html+='<pre>'+esc(m[1])+'</pre>';
    else if(m[2])html+='<code>'+esc(m[2])+'</code>';
    else if(m[3])html+='<strong>'+esc(m[3])+'</strong>';
    else if(m[5])html+=link(m[5],m[4]);
    else html+=link(m[6],m[6]);
    start=m.index+m[0].length;
  }
  return html+esc(text.slice(start));
}
function duration(job){
  if(!job.startedAt||!job.endedAt)return '';
  return ((Date.parse(job.endedAt)-Date.parse(job.startedAt))/1000).toFixed(1)+'초';
}
function toolLabel(t){
  if(t.calls[0]?.mode==='PLAIN')return '모델 단독';
  const calls=t.calls.filter(c=>c.task.startsWith('web.'));
  if(!calls.length&&state.memory){
    const count=t.events.filter(e=>e.type==='tool.running').length;
    return count?'도구 호출 '+count+'회':terminal(t.job)?'장기기억 보기':'진행 보기';
  }
  if(!calls.length)return terminal(t.job)?'검색 안 함':'진행 보기';
  const search=calls.some(c=>c.task==='web.search'&&c.ok),fetch=calls.some(c=>c.task==='web.fetch'&&c.ok);
  return [search&&'웹 검색',fetch&&'본문 수집'].filter(Boolean).join(' · ')||(calls.some(c=>c.ok===null)?'조회 중':'조회 실패');
}
const won=n=>Number(n).toLocaleString('ko-KR')+'원';
function proposalCard(result){
  if(!state.memory)return '';
  const tr=result?.transfer, goal=result?.savingGoalProposal;
  if(!tr&&!goal)return '';
  const text=tr?`블록 #${Number(tr.fromBlockId)} → #${Number(tr.toBlockId)} · ${won(tr.amount)}`:
    `카테고리 #${Number(goal.categoryId)} 절약 목표`;
  return `<div class="proposal"><strong>가상 제안 · ${text}</strong><small>제안만 생성했습니다. 잔액과 목표는 바뀌지 않습니다.</small></div>`;
}
function renderChat(){
  const s=current(),area=$('messages');
  $('welcome').hidden=!!s.turns.length;
  $('waiting').hidden=!s.queue.length;
  $('waiting').textContent=s.queue.length?`다음 질문 ${s.queue.length}개 대기 중 · ${s.queue[0].slice(0,40)}`:'';
  const html=s.turns.map(t=>{
    const j=t.job, question=j.interaction, done=terminal(j);
    const activity=j.message||j.activity?.message||labels[j.status]||'응답을 준비하고 있어요.';
    const user=t.inputs.map(item=>(item.question?`<div class="prompt">${esc(item.question)}</div>`:'')+`<div class="user">${esc(item.text)}</div>`).join('');
    let body;
    if(question){
      body=`<div class="prompt">${esc(question.question)}<div>${question.options.map((opt,i)=>`<button data-do="option" data-id="${i}">${esc(opt)}</button>`).join('')}</div></div>`;
    }else if(j.status==='completed')body=`<div class="content">${rich(j.result?.text||'답변이 없습니다.')}</div>`+proposalCard(j.result);
    else if(done)body=`<div class="content err">${j.status==='cancelled'?'응답을 중단했습니다.':'요청에 실패했습니다. '+esc(j.error?.code)}</div>`;
    else body=`<div class="content">${esc(activity)}</div>`;
    const mood=t.mood?.type;
    const tag=mood?`<span class="mood moodTag" data-mood="${esc(mood)}" title="mood.type = ${esc(mood)}">${face(mood)}${moods[mood][0]}</span>`:'';
    const model=t.remote?`<span class="modelTag" title="${esc(t.remote)}">${esc(t.model)}</span>`:'';
    const bot=s.plain?ico('cpu')+'모델 단독':`<span class="avatar">${sprout}</span>초불이${tag}`;
    return `<div class="turn">${user}<div class="bot">${bot}${model}${done?'':ico('loader')}</div>${body}
      <div class="tools">${action('view',toolLabel(t),t.calls.some(c=>c.task.startsWith('web.'))?'globe':'activity',selected()===t?'selected':'',t.id)}
      ${j.result?.text?action('copy','답변 복사','copy','icon',t.id):''}
      ${done&&!active()?action('retry','다시 보내기','reset','icon',t.id):''}
      <span>${duration(j)}</span></div></div>`;
  }).join('');
  if(html!==lastChat){
    const follow=!lastChat||scroll.scrollHeight-scroll.clientHeight-scroll.scrollTop<110;
    area.innerHTML=html;lastChat=html;
    if(follow)scroll.scrollTop=scroll.scrollHeight;
  }
}
function memoryTrace(turn){
  const stored=state.stored;
  if(!stored)return '<p class="hint">기억 저장소를 확인하고 있어요.</p>';
  if(stored.error)return `<p class="hint">저장소 조회 실패 (${esc(stored.error)})</p>`;
  const {records,events}=stored;
  const recall=turn?.calls.filter(c=>c.recall).at(-1)?.recall;
  const kinds={profile:'프로필',plan:'계획',fact:'사실',topic:'주제'};
  const idle=stored.mindmap!=='ready'?'사건 처리 중 오류가 발생했습니다.':
    stored.archiving?'대화에서 사건을 추리고 있어요.':
    stored.pending?'대화가 멈춘 뒤 30~60초 후에 요약을 시작합니다. 새 메시지를 보내면 대기 시간이 다시 시작됩니다.':
    '요약을 기다리는 대화가 없습니다.';
  return `<h3>사용자 #${current().user}의 장기기억</h3>
    ${recall?`<div class="blank">모델에 전달한 기억 · 일반 ${recall.general}건 · 사건 ${recall.mindmap}건</div>`:
      '<p class="hint">같은 사용자로 새 대화를 열면 이전 채팅 기록 없이 저장된 기억을 확인할 수 있어요.</p>'}
    <div class="group"><h3>GeneralMemory <span class="pill">${records.length}건</span></h3>
      ${records.map(r=>`<div class="log"><small>${esc(r.key||kinds[r.kind]||r.kind)} · ${esc(r.status)}</small>${esc(r.content)}</div>`).join('')||'<p class="hint">아직 저장된 항목이 없습니다.</p>'}</div>
    <div class="group"><h3>MindMap <span class="pill">${events.length}건</span></h3>
      <p class="hint">${idle}</p>${events.map(e=>`<div class="log">${esc(e)}</div>`).join('')}</div>`;
}
function renderTrace(){
  const t=selected(),j=t?.job,none=!j,done=terminal(j);
  document.querySelectorAll('[data-tab]').forEach(b=>b.classList.toggle('on',b.dataset.tab===tab));
  const s=current();
  const sel=none?'':`<div class="traceHead"><select id="pick" aria-label="확인할 질문">${s.turns.map((x,i)=>`<option value="${x.id}" ${t.id===x.id?'selected':''}>${i+1}. ${esc(x.inputs[0].text.slice(0,32))}</option>`).join('')}</select></div>`;
  const mode=t?.calls.filter(c=>c.mode).at(-1)?.mode;
  const status=labels[j?.status||'idle'];
  const pill=`<span class="pill ${j?.status==='completed'?'ok':j?.error?'err':none?'':'busy'}">${status}</span>`;
  let body='';
  if(tab==='memory'){
    body=memoryTrace(t);
  }else if(tab==='plan'){
    const steps=j?.plan?.steps||[];
    body=`<h3>실행 계획 ${pill}</h3>`;
    if(s.plain){
      body+='<p class="hint">이 대화의 질문과 이전 답변만 모델에 보냅니다. 에이전트 지시문, 기분, 도구는 사용하지 않습니다.</p>';
    }else if(!steps.length){
      const msg=none?'메시지를 보내면 계획과 단계별 진행 상황이 여기에 표시됩니다.':mode==='DIRECT'?'모델이 계획 없이 직접 답변했습니다.':done?'실행 계획이 생성되지 않았습니다.':j.status==='queued'?'앞선 요청이 끝나면 시작합니다.':'질문을 분석하고 있습니다.';
      body+=`<p class="hint">${msg}</p>`;
    }else{
      body+=steps.map((step,i)=>`<div class="step ${esc(step.status)}"><span class="node">${step.status==='completed'?ico('check'):i+1}</span><div>${esc(step.title)}<small>${esc(step.summary||({running:'진행 중',failed:'실패',interrupted:'중단됨',pending:'대기 중'}[step.status]||''))}</small></div></div>`).join('');
    }
    let web=t?.calls.filter(c=>c.task.startsWith('web.'))||[];
    const tools=t?.events.filter(e=>e.type.startsWith('tool.')&&e.data.name!=='web_search'&&e.data.name!=='web_fetch')||[];
    const other=tools.filter(e=>e.type==='tool.running');
    const total=web.length+other.length;
    body+=`<div class="group"><h3>도구 호출 <span class="pill">${total}회</span></h3>`;
    if(!total)body+=`<div class="blank">${ico('flow')}호출된 도구가 없습니다.</div>`;
    for(const c of web){
      const name=c.task==='web.search'?'웹 검색':'본문 수집';
      body+=`<details open><summary>${name} · ${c.ok===null?'진행 중':c.ok?c.count+(c.task==='web.search'?'건':'자'):'실패'}</summary><p>${esc(c.input)}</p>
        ${c.error?esc(c.error):''}${(c.sources||[]).map(h=>link(h.url,h.title||h.url)).join('')}</details>`;
    }
    for(const event of other){
      const result=tools.find(e=>e.seq>event.seq&&e.data.name===event.data.name&&e.type!=='tool.running');
      const outcome=result?.type==='tool.completed'?'완료':result?.type==='tool.failed'?'실패':done?'중단':'진행 중';
      body+=`<div class="log">${esc(event.data.name)} · ${outcome}</div>`;
    }
    body+=`</div><div class="group"><h3>요청 정보</h3>
      ${t?.remote?`<div class="pair">원격 Ollama<b>${esc(t.remote)}</b></div><div class="pair">모델<b>${esc(t.model)}</b></div>`:''}
      ${t?.mood?`<div class="pair">초불이 기분<b>${moods[t.mood.type][0]} · ${esc(t.mood.type)}</b></div>`:''}
      <div class="pair">응답 방식<b>${esc(mode||'—')}</b></div>
      <div class="pair">모델 호출<b>${t?.calls.filter(c=>c.task==='llm.chat').length||0}회</b></div>
      <div class="pair">소요 시간<b>${duration(j||{})||'—'}</b></div>
      <div class="pair">상태 조회<b>${t?.polls||0}회</b></div>
      ${j?.error?`<div class="log err">${esc(j.error.code)}</div>`:''}</div>`;
  }else if(tab==='events'){
    body=`<h3>이벤트 기록 ${pill}</h3>`+(t?.events.map(e=>{
      const d=e.data, detail=d.name||d.message||labels[d.status]||d.status||'';
      return `<div class="event"><time>${fmtTime(e.at)}</time><div>${esc(e.type)}<span>${esc(detail)}</span></div></div>`;
    }).join('')||'<p class="hint">실행 중 발생한 이벤트가 시간순으로 표시됩니다.</p>');
  }else{
    body=none?'<p class="hint">실행한 질문의 요청과 응답이 여기에 표시됩니다.</p>':
      `<h3>작업 응답 ${action('json','JSON 복사','copy','icon')}</h3><pre>${esc(JSON.stringify(t,null,2))}</pre>`;
  }
  const html=sel+body, area=$('trace');
  if(html!==lastTrace){
    const top=area.scrollTop;
    const folded=[...area.querySelectorAll('details')].map(d=>d.open);
    area.innerHTML=html;
    if(lastTrace)area.querySelectorAll('details').forEach((d,i)=>{if(folded[i]===false)d.open=false});
    area.scrollTop=lastTrace?top:0;
    lastTrace=html;
  }
  $('sessionInfo').innerHTML=`<div class="pair">세션 ID ${action('sessionId',sid.slice(0,10)+'…','copy')}</div>
  <div class="pair">대화 기록<b>${s.turns.length}건</b></div>${t?`<div class="pair">작업 ID ${action('jobId',t.id.slice(0,10)+'…','copy')}</div>`:''}`;
}
function launcher(){
  if(memoryLab)return 'start-agent-lab-memory.cmd';
  return location.port==='8766'?'start-agent-lab-remote.cmd':'start-agent-lab.cmd';
}
function render(){
  $('model').textContent=state.model||(state.remote?'원격 모델 선택':'Ollama');
  $('remote').hidden=!state.remote;
  if(state.memory){
    $('newLabel').textContent='같은 사용자로 새 대화';
    $('newUser').hidden=$('memoryTab').hidden=false;
    $('finance').hidden=false;
    $('welcome').querySelector('h1').textContent='초불이와 대화하기';
    $('intro').textContent='장기기억과 웹 검색을 함께 사용해 보세요. 가상 자금에서 거래 내역을 확인할 수 있어요.';
    $('privacy').textContent='사용자 #'+current().user+' · 가상 자금 사용 · 검색어와 URL은 SHS Search로 전송됩니다.';
    $('privacy').parentElement.classList.add('memoryNote');
    document.title='장기기억 · Agent Lab';
  }
  if(state.remote){
    $('newLabel').textContent='새 에이전트 대화';
    $('plain').hidden=false;
    $('ideas').hidden=current().plain;
    $('intro').textContent=current().plain?'초불이의 지시문이나 도구 없이 모델과 직접 대화하세요.':'초불이에게 질문하고 답변이 만들어지는 과정을 살펴보세요.';
    $('remote').textContent=state.remote;
    $('privacy').textContent=current().plain?'모델 단독 · 대화를 '+state.remote+'의 Ollama로 전송합니다.':'대화와 도구 결과를 '+state.remote+'의 Ollama로 전송합니다. 웹 검색은 SHS Search를 사용합니다.';
    document.title='원격 · '+(state.model||state.remote)+' · Agent Lab';
  }
  $('live').innerHTML='<b></b>'+(state.ready?'연결됨':state.remote&&!state.changing?'설정 대기':'준비 중');
  $('live').className=state.ready?'ok':'';
  $('notice').textContent=state.notice||current()?.warning||'';
  $('notice').hidden=!$('notice').textContent;
  renderMood();renderRooms();renderChat();renderTrace();resize();
}
function ask(title,html,yes='',fn=null,bad=false){
  modal.querySelector('h2').textContent=title;
  $('modalBody').innerHTML=html;
  modal.querySelector('.actions').hidden=!yes;
  $('accept').textContent=yes;$('accept').classList.toggle('destructive',bad);accept=fn;
  if(!modal.open)modal.showModal();
  modal.querySelector('input,textarea,select')?.focus();
}
$('form').onsubmit=e=>{e.preventDefault();if(accept){const value=$('field')?.value||'';modal.close();accept(value)}};
modal.onclick=e=>{if(e.target===modal)modal.close()};
function confirmReset(remove,id){
  const name=state.sessions.find(r=>r.id===id)?.title||'선택한 대화';
  const word=remove?'삭제':'초기화';
  ask('세션 '+word,`<strong>${esc(name)}</strong><p>이 세션의 대화와 실행 기록을 지우고 진행 중인 요청을 중단합니다. 다른 세션은 유지됩니다.</p>${state.memory?'<p>이미 저장된 장기기억은 남습니다. 세션 초기화 시 새 사용자로 시작합니다.</p>':''}`,word,
    ()=>execute(remove?'delete':'reset',{sid:id},r=>{if(id===sid){input.value='';choose(r.id)}drafts.delete(id);toast('세션을 '+word+'했습니다.')}),true);
}
function send(text=input.value,fromInput=true){
  if(!text.trim()||busy||offline||!state.ready||current()?.id!==sid||(current().plain&&active()))return;
  const q=latest()?.job.interaction;
  const answered=q&&fromInput;
  if(answered&&!q.allowFreeText&&!q.options.includes(text)){toast('제시된 선택지 중 하나를 골라 주세요.');return}
  execute(answered?'answer':'send',{text:text.trim(),questionId:q?.questionId,mood:answered||current().plain?undefined:current().mood},()=>{
    if(fromInput){input.value='';drafts.delete(sid)}
    if(innerWidth>1150)shell.classList.add('ins-open');
    input.focus();
  });
}
async function copy(text){
  try{await navigator.clipboard.writeText(text);toast('클립보드에 복사했습니다.')}
  catch{ask('복사할 내용','<textarea readonly>'+esc(text)+'</textarea>')}
}
function togglePane(name){
  const open=shell.classList.toggle(name);
  if(open&&innerWidth<=820)shell.classList.remove(name==='nav-open'?'ins-open':'nav-open');
}
function exportChat(id){
  api('state?sid='+id).then(data=>{
    const blob=new Blob([JSON.stringify(data.session,null,2)],{type:'application/json'});
    const a=document.createElement('a');a.href=URL.createObjectURL(blob);
    a.download='fintris-'+id.slice(0,8)+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1500);
  }).catch(e=>toast(e.message));
}
function changeTurn(id){
  turnId=id;lastTrace='';
  const t=selected();
  tab=t?.calls.some(c=>c.task.startsWith('web.'))||t?.events.some(e=>e.type==='tool.running')?'plan':firstTab;
  shell.classList.add('ins-open');
  if(innerWidth<=820)shell.classList.remove('nav-open');
  renderChat();renderTrace();
  if(tab==='memory'&&!state.stored&&!busy)refresh();
}
const financeExamples=[
  ['잔액 확인','생활비 블록 잔액과 미배분 자금은 각각 얼마야?'],
  ['지출 분석','이번 달 지출을 카테고리별로 분석해 줘.'],
  ['거래 조회','오늘 거래 내역을 하나씩 보여 줘.'],
  ['블록 이동 제안','생활비에서 여행으로 3만원 옮기는 제안을 만들어 줘.'],
  ['진행 중인 목표','지금 진행 중인 절약 목표와 진행률을 알려줘. 연결된 블록의 잔액은 제외해 줘.'],
  ['절약 추천','추천 절약 후보를 조회해서 항목과 추천 이유를 알려 줘.'],
  ['절약 목표 제안','카테고리 목록과 진행 중인 절약 목표를 먼저 조회하고, 중복이 없으면 교통 카테고리로 절약 목표를 제안해 줘.']
];
async function showFinance(){
  let d;
  try{d=await api('finance')}catch(e){toast(e.message);return}
  const pair=(name,value)=>`<div class="pair"><span>${esc(name)}</span><b>${esc(value)}</b></div>`;
  const guide=d.dailyGuide, rows=d.transactions.filter(t=>t.direction==='OUT').sort((a,b)=>b.occurredAt.localeCompare(a.occurredAt));
  const balance=d.blocks.reduce((n,b)=>n+b.balance,0)+d.waitingFunds.reduce((n,f)=>n+f.amount,0);
  const month=d.transactionCoverage.to.slice(0,7);
  const spent=rows.reduce((sum,t)=>sum+(t.occurredAt.startsWith(month)?t.amount:0),0);
  ask('가상 자금',`<div class="funds">
    <small>${esc(d.transactionCoverage.to)} 기준 · 실제 계좌 연결 없이 조회와 제안만 합니다.</small>
    <div class="balance">${d.blocks.map(b=>pair('#'+b.blockId+' '+b.name,won(b.balance))).join('')}
    ${d.waitingFunds.map(f=>pair('미배분 · '+f.label,won(f.amount))).join('')}
    <div class="total">${pair('미배분 포함 합계',won(balance))}</div></div>
    ${pair('오늘 생활비 잔여 한도',won(guide.todayRemaining)+' / '+won(guide.todayAvailable))}
    ${pair('이번 달 지출',won(spent))}
    ${d.savingGoals.map(g=>pair(g.category.name+' 지출 / 목표',won(g.spentAmount)+' / '+won(g.targetAmount))).join('')}
    ${d.savingSuggestions.map(s=>pair(s.category.name+' 추천 절약액',won(s.expectedSaving))).join('')}
    <details><summary>지출 내역 ${rows.length}건 · 지난달부터 오늘까지</summary>
    <div class="ledger">${rows.map(t=>pair(t.occurredAt.slice(5,10)+' '+t.merchantOrPayee+' · '+t.category.name,won(t.amount))).join('')}</div></details>
    <details><summary>카테고리 ${d.categories.length}개</summary><div class="ledger">${d.categories.map(c=>pair('#'+c.categoryId+' '+c.name,c.code)).join('')}</div></details>
    <strong>질문 예시</strong>
    <div class="examples">${financeExamples.map(([label],i)=>action('financeExample',label,'msg','',i)).join('')}</div>
    <small>선택하면 입력창에 질문이 채워집니다. 모든 테스트 사용자에게 같은 가상 데이터를 제공합니다.</small></div>`);
}
const acts={
  finance:showFinance,
  financeExample:id=>{modal.close();input.value=financeExamples[id][1];resize();input.focus()},
  side:()=>togglePane('nav-open'),inspect:()=>togglePane('ins-open'),
  dismiss:()=>{if(innerWidth<=820)shell.classList.remove('nav-open');if(innerWidth<=1150)shell.classList.remove('ins-open')},
  new:()=>execute('new',{sameUser:state.memory},r=>{$('filter').value='';choose(r.id);input.focus()}),
  newUser:()=>execute('new',{},r=>{$('filter').value='';choose(r.id);input.focus()}),
  plain:()=>execute('new',{plain:true},r=>{$('filter').value='';choose(r.id);input.focus()}),
  room:id=>{if(!busy){choose(id);refresh();input.focus()}},
  menu:id=>ask('세션 관리',action('rename','제목 변경','pen','',id)+action('export','JSON 내보내기','save','',id)+action('delete','세션 삭제','bin','danger',id)),
  rename:id=>ask('제목 변경',`<input id="field" maxlength="60" required aria-label="세션 제목" value="${esc(state.sessions.find(r=>r.id===id)?.title)}">`,'저장',text=>execute('rename',{text,sid:id})),
  export:id=>{modal.close();exportChat(id)},
  delete:id=>confirmReset(true,id),reset:()=>confirmReset(false,sid),
  find:()=>{const f=$('filter');f.hidden=!f.hidden;f.value='';renderRooms();if(!f.hidden)f.focus()},
  idea:i=>{input.value=ideas[i][5];resize();input.focus()},
  send:()=>send(),option:i=>send(latest().job.interaction.options[i]),
  batch:()=>ask('여러 질문 보내기','<p>한 줄에 질문 하나씩 입력하세요. 같은 세션에서 앞 답변을 받은 뒤 다음 질문을 보냅니다. 최대 20개까지 가능합니다.</p><textarea id="field" required placeholder="내 별명은 구름이야. 기억해 줘.&#10;내 별명이 뭐였지?"></textarea>','순서대로 보내기',text=>{
    const lines=text.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
    if(!lines.length||lines.length>20){toast('질문을 1~20개 입력하세요.');return}
    execute('batch',{lines,mood:current().plain?undefined:current().mood});
  }),
  cancel:()=>execute('cancel'), view:changeTurn,
  copy:id=>copy(current().turns.find(t=>t.id===id).job.result.text),
  retry:id=>send(current().turns.find(t=>t.id===id).inputs[0].text,false),
  sessionId:()=>copy(sid), jobId:()=>copy(selected().id),json:()=>copy(JSON.stringify(selected(),null,2)),
  close:()=>modal.close(),
  help:()=>ask('사용 가이드',`<p><b>대화하기</b><br>Enter로 전송하고 Shift + Enter로 줄을 바꿉니다. 응답 도중 메시지를 추가하면 같은 작업에 반영합니다.</p>
    ${state.memory?'<p><b>장기기억</b><br>답변이 끝나면 같은 사용자로 새 대화를 열고 기억을 물어보세요. 새 사용자로 시작하면 기억이 분리됩니다. 실행 과정의 장기기억 탭에서 현재 저장된 내용과 선택한 질문의 전달 건수를 확인하세요.</p>':''}
    <p><b>초불이 기분</b><br>입력창에서 초불이의 말투를 선택하세요. 대화마다 설정을 기억합니다. 진행 중인 응답과 여러 질문은 처음 선택한 기분을 유지합니다. 기분을 바꾼 후 다시 보내기로 같은 질문을 비교할 수 있어요.</p>
    <p><b>여러 질문</b><br>줄마다 한 질문을 입력해 같은 세션에서 순서대로 실행하세요. 질문을 독립적으로 시험하려면 ${state.memory?'새 사용자로 시작하세요.':'새 대화를 여세요.'}</p>
    <p><b>실행 과정</b><br>각 답변의 실행 표시를 누르면 공개된 계획과 이벤트, 도구 호출 기록을 볼 수 있습니다. DIRECT는 모델이 바로 답한 경우입니다. 검색 여부와 출처를 확인하세요.</p>
    <p><b>기록 관리</b><br>세션의 더보기 메뉴에서 JSON을 저장할 수 있습니다. 초기화하면 선택한 세션이 새 ID로 바뀝니다. 로컬 서버를 종료하면 모든 세션이 사라집니다.</p>`),
  model:()=>{
    if(!state.remote)return acts.server();
    if(state.changing)return toast('원격 모델을 연결하고 있어요.');
    const options=state.models.map(m=>`<option value="${esc(m)}" ${state.model===m?'selected':''}>${esc(m)}${state.loaded.includes(m)?' · 로드됨':''}</option>`).join('');
    ask('원격 모델 선택',`<p>Ollama · ${esc(state.remote)}</p>
      ${options?`<select id="field" aria-label="원격 모델" required>${options}</select><p>모든 대화의 다음 질문부터 적용합니다. 이전 대화의 영향 없이 비교하려면 새 대화를 여세요.</p>`:'<p>원격 PC의 Ollama를 켠 후 목록을 다시 불러오세요.</p>'}
      ${action('models','목록 새로고침','reset')}`,options?'적용':'',model=>execute('select',{model}));
  },
  models:async()=>{modal.close();await execute('models');if(!state.changing)acts.model()},
  server:()=>ask('로컬 서버',`<p>${esc(state.model)} · Ollama ${esc(state.remote)}</p><p>Fintris AI와 워커를 이 PC에서 메모리 큐로 연결합니다. 공용 AWS 큐는 사용하지 않습니다. 웹 검색과 본문 읽기에는 실제 SHS Search 서버를 사용합니다.</p>
    ${state.memory?'<p>금융 도구는 가상 데이터만 사용합니다. 서버를 정상 종료하면 임시 장기기억 DB가 삭제됩니다.</p>':''}
    ${state.remote?'<p>대화와 도구 결과를 원격 Ollama로 보냅니다. 상단 모델 이름을 눌러 모델을 바꿀 수 있어요.</p>':''}
    <p>서버 종료 시 모든 대화 기록이 사라집니다. 다시 열려면 ${launcher()}를 실행하세요.</p>`,'서버 종료',()=>execute('stop'),true),
};
document.addEventListener('click',e=>{
  const btn=e.target.closest('[data-do],[data-tab]');if(!btn||btn.disabled)return;
  if(btn.dataset.tab){tab=btn.dataset.tab;lastTrace='';renderTrace();if(tab==='memory'&&!busy)refresh();return}
  acts[btn.dataset.do]?.(btn.dataset.id);
});
$('filter').oninput=renderRooms;
moodSelect.onchange=()=>{
  const mood={type:moodSelect.value};
  execute('mood',{mood},()=>{current().mood=mood;renderMood();input.focus()});
};
$('trace').onchange=e=>{if(e.target.id==='pick')changeTurn(e.target.value)};
input.oninput=resize;
input.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();send()}};
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!modal.open)acts.dismiss()});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!busy)refresh()});
refresh();
