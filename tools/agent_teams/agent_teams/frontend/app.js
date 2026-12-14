const $ = id => document.getElementById(id);
const defaultModel = 'gemma4:e4b';
const presets = ['꼼꼼함','비판적 검토','창의적 제안','정확성 중시','간결한 설명','적극적인 의견 제시'];
let agents=[], connections=[], projects=[], page='', detail=null, agentId='', connId='', editId='', draft=false, before='', version=0;
let selected=new Map();
const af=$('agentForm').elements, cf=$('connectionForm').elements, pf=$('projectForm').elements;
function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n}
function btn(label,action){const b=node('button',label);b.type='button';b.onclick=action;return b}
function check(text,on){const l=node('label',''),i=document.createElement('input');i.type='checkbox';i.checked=on;l.append(i,' '+text);return [l,i]}
function card(title,body,...actions){const a=node('article','');a.append(node('h2',title),node('p',body),...actions);return a}
function list(id,items,empty){$(id).replaceChildren(...(items.length?items:[node('p',empty)]))}
function notify(msg){$('notice').textContent=msg}
async function api(path,data){const r=await fetch(path,data===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});const v=await r.json();if(!r.ok)throw Error(v.error);return v}
async function save(path,data){notify('저장 중…');const result=await api(path,data);notify('저장 완료');return result}
window.onunhandledrejection=e=>notify('실패 · '+e.reason.message);
async function reload(){[projects,agents,connections]=await Promise.all(['/projects','/agents','/connections'].map(p=>api(p)))}
const statusLabels = {idle:'시작 전', running:'진행 중', paused:'일시정지', ended:'종료'};
const projectsPerPage = 10;
let projectFilter = 'all', projectPage = 0;

function projectRow(project) {
  const row = styled('article', 'project-columns project-row');
  const heading = node('h2', '');
  const open = btn(project.name, () => openProject(project.id));
  open.className = 'project-link';
  heading.append(open);
  const subject = styled('div', 'project-subject');
  subject.append(heading);
  if (project.goal_preview) subject.append(styled('p', 'goal-preview', project.goal_preview));

  const state = project.status || 'idle';
  const badge = styled('span', 'run-state ' + state, statusLabels[state]);
  const progress = styled('div', 'project-progress', project.turn ? project.turn + '턴' : '—');
  if (project.progress) {
    const {done, total} = project.progress;
    progress.append(styled('small', '', done.toLocaleString() + ' / ' + total.toLocaleString() + '줄 적용'));
  }
  row.append(subject, badge, progress, activityTime(project.last_activity));
  return row;
}

function drawProjects() {
  const query = $('projectQuery').value.trim().toLocaleLowerCase();
  const matches = projects.filter(p =>
    (projectFilter === 'all' || (p.status || 'idle') === projectFilter) &&
    p.name.toLocaleLowerCase().includes(query)
  ).sort((a, b) => Number(b.status === 'running') - Number(a.status === 'running'));
  projectPage = Math.min(projectPage, Math.max(0, Math.ceil(matches.length / projectsPerPage) - 1));
  const start = projectPage * projectsPerPage;
  const visible = matches.slice(start, start + projectsPerPage);
  $('projectList').replaceChildren(...visible.map(projectRow));
  if (!visible.length) {
    const empty = styled('div', 'empty-state');
    empty.append(styled('h2', '', projects.length ? '조건에 맞는 프로젝트가 없습니다' : '아직 프로젝트가 없습니다'));
    if (projects.length) {
      empty.append(btn('검색과 필터 초기화', () => {
        $('projectQuery').value = '';
        selectProjectFilter('all');
      }));
    } else {
      empty.append(node('p', '프로젝트 만들기에서 목표와 참여자를 정하세요.'));
    }
    $('projectList').append(empty);
  }
  $('projectCount').textContent = projects.length.toLocaleString();
  $('projectRange').textContent = visible.length
    ? '총 ' + matches.length.toLocaleString() + '개 중 ' + (start + 1) + '–' + (start + visible.length) + '개'
    : '총 0개';
  $('projectPrev').disabled = projectPage === 0;
  $('projectNext').disabled = start + visible.length >= matches.length;
}

function selectProjectFilter(status) {
  projectFilter = status;
  projectPage = 0;
  for (const button of $('projectFilters').querySelectorAll('button')) {
    button.setAttribute('aria-pressed', String(button.dataset.status === status));
  }
  drawProjects();
}
$('projectFilters').onclick = event => {
  const button = event.target.closest('button');
  if (button) selectProjectFilter(button.dataset.status);
};
$('projectQuery').oninput = () => { projectPage = 0; drawProjects(); };
$('projectPrev').onclick = () => { projectPage--; drawProjects(); };
$('projectNext').onclick = () => { projectPage++; drawProjects(); };
function go(next){const prior=page;page=next;version++;if(next!=='detail'&&location.hash.startsWith('#project/')) history.replaceState(null,'',location.pathname+location.search);for(const n of ['projects','agents','connections','editor','detail']) $(n+'Page').hidden=n!==next;
 document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',b.dataset.page===(['editor','detail'].includes(next)?'projects':next)));
 if(next==='projects'){drawProjects();if(prior)api('/projects').then(items=>{if(page==='projects'){projects=items;drawProjects()}})}
 if(next==='agents')drawAgents();if(next==='connections')drawConnections();if(next==='editor')drawChoices()}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>go(b.dataset.page));
function connection(id){return connections.find(c=>c.id===id)}
function ready(c,m){if(!c)return '연결을 선택하세요';if(c.status==='offline')return '서버에 연결할 수 없음';if(c.status!=='online')return '서버 연결 확인 필요';if(!c.models.includes(m))return '모델 미설치 · ollama pull '+m;
 const test=c.tests[m];return test?(test.ok?'모델 응답 테스트 성공':'모델 응답 테스트 실패'):'서버 연결 성공 · 모델 설치됨 (응답 미확인)'}
function drawAgents(){list('agentList',agents.map(a=>{const c=connection(a.connection_id);return card(a.name,[a.persona,a.traits.join(' · '),(c?'Ollama / '+c.name:'연결 미지정')+' / '+a.model,ready(c,a.model)].filter(Boolean).join('\n'),btn('편집',()=>agentForm(a)),btn('모델 연결',()=>go('connections')))}),'등록된 에이전트가 없습니다. 에이전트 만들기를 선택하세요.')}
function models(select,c,value){select.replaceChildren(...[...new Set([value,defaultModel,...(c?.models||[])])].map(m=>new Option(m,m)));select.value=value}
function agentForm(a={}){go('agents');agentId=a.id||'';$('agentForm').hidden=false;$('agentTitle').textContent=a.id?'에이전트 편집':'에이전트 만들기';af.name.value=a.name||'';af.persona.value=a.persona||'';af.custom.value=(a.traits||[]).filter(t=>!presets.includes(t)).join(', ');
 $('traits').replaceChildren(...presets.map(t=>{const [l,i]=check(t,a.traits?.includes(t));i.value=t;return l}));
 af.connection.replaceChildren(new Option('연결 미지정',''),...connections.map(c=>new Option(c.name,c.id)));af.connection.value=a.connection_id||'';models(af.model,connection(af.connection.value),a.model||defaultModel);agentState();$('agentForm').scrollIntoView()}
function agentState(){$('refreshAgentModels').disabled=!af.connection.value;$('agentReady').textContent=ready(connection(af.connection.value),af.model.value)}
af.connection.onchange=()=>{models(af.model,connection(af.connection.value),af.model.value);agentState()};af.model.onchange=agentState;
$('newAgent').onclick=()=>agentForm();$('toConnection').onclick=()=>connectionForm();
$('agentForm').onsubmit=async e=>{e.preventDefault();await save('/agents'+(agentId?'/'+agentId:''),{name:af.name.value,persona:af.persona.value,traits:[...document.querySelectorAll('#traits :checked')].map(i=>i.value).concat(af.custom.value.split(',').map(t=>t.trim()).filter(Boolean)),connection_id:af.connection.value,model:af.model.value});await reload();$('agentForm').hidden=true;go(draft?'editor':'agents')};
function connectionForm(c={}){go('connections');connId=c.id||'';$('connectionForm').hidden=false;cf.name.value=c.name||'로컬 Ollama';cf.url.value=c.url||'http://localhost:11434';$('connectionForm').scrollIntoView()}
$('newConnection').onclick=()=>connectionForm();
$('connectionForm').onsubmit=async e=>{e.preventDefault();const c=await save('/connections'+(connId?'/'+connId:''),{name:cf.name.value,url:cf.url.value});await reload();$('connectionForm').hidden=true;drawConnections();if(!$('agentForm').hidden){af.connection.add(new Option(c.name,c.id));af.connection.value=c.id;af.connection.onchange()}};
function drawConnections(){list('connectionList',connections.map(c=>{const select=document.createElement('select');select.setAttribute('aria-label','응답 테스트 모델');models(select,c,defaultModel);const status=node('p','');function state(){const m=select.value;status.textContent=[ready(c,m),c.tests[m]?.message].filter(Boolean).join('\n')}select.onchange=state;state();
 async function probe(op){notify(op==='test'?'모델 응답 대기 중…':'설치 모델 조회 중…');const m=select.value;const updated=await api('/connections/'+c.id+'/'+op,{model:m});Object.assign(c,updated);models(select,c,m);state();notify(ready(c,m));if(!$('agentForm').hidden&&af.connection.value===c.id){models(af.model,c,af.model.value);agentState()}}
 return card(c.name,'Ollama · '+c.url,btn('연결 편집',()=>connectionForm(c)),btn('연결 확인 · 모델 목록 새로고침',()=>probe('check')),select,btn('선택 모델 응답 테스트',()=>probe('test')),status)}),'등록된 모델 연결이 없습니다. Ollama 연결 설정에서 백엔드가 사용할 서버를 등록하세요.')}
function editor(p){if(p||!draft||editId){pf.name.value=p?.name||'';pf.goal.value=p?.goal||'';pf.file.value='';pf.rev.value=p?.policy.revisions??2;pf.ac.checked=!!p?.policy.anonymous_comments;pf.av.checked=p?.policy.anonymous_votes??true;pf.live.checked=!!p?.policy.live;selected=new Map((p?.memberships||[]).map(l=>[l.profile_id,l.propose]));
   pf.segmented.checked=!!p?.file_work;pf.chunkLines.value=p?.file_work?.lines||32;pf.target.value=p?.file_work?.target||'';
   $('workOptions').disabled=!!(p?.run&&p.run.status!=='ended')||!!p?.file_work;fillSources(p?.files||[],p?.file_work?.source);showRangeFields()}
 editId=p?.id||'';draft=true;$('initialFile').hidden=!!p;$('projectTitle').textContent=p?'프로젝트 설정 편집':'프로젝트 만들기';go('editor')}
$('newProject').onclick=()=>editor();$('editProject').onclick=()=>editor(detail);$('addProfile').onclick=()=>agentForm();
function drawChoices(){list('choices',agents.map(a=>{const [label,i]=check(a.name,selected.has(a.id)),[right,r]=check('제안 가능',selected.get(a.id)??true);r.disabled=!i.checked;i.onchange=()=>{if(i.checked)selected.set(a.id,r.checked);else selected.delete(a.id);r.disabled=!i.checked;count()};r.onchange=()=>selected.set(a.id,r.checked);const row=node('article','');row.append(label,node('small',[a.persona,a.traits.join(' · '),a.model].filter(Boolean).join(' / ')),right);return row}),'먼저 에이전트 매니저에서 프로필을 만드세요. 작성 중인 프로젝트는 유지됩니다.');count()}
function count(){$('count').textContent=selected.size+'명 선택 · '+agents.filter(a=>selected.has(a.id)).map(a=>a.name).join(', ')}
function fillSources(names,value){pf.source.replaceChildren(...names.map(n=>new Option(n,n)));if(value&&names.includes(value))pf.source.value=value}
function showRangeFields(){
 const enabled=pf.segmented.checked;$('rangeFields').hidden=!enabled;
 for(const field of [pf.source,pf.target,pf.chunkLines]){field.disabled=!enabled;field.required=enabled}
}
function suggestTarget(){const source=pf.source.value;if(source && !pf.target.value){const dot=source.lastIndexOf('.');pf.target.value=dot>source.lastIndexOf('/')?source.slice(0,dot)+'.out'+source.slice(dot):source+'.out'}}
pf.file.onchange=()=>{fillSources([...pf.file.files].map(f=>f.name),pf.source.value);if(pf.segmented.checked)suggestTarget()};
pf.source.onchange=()=>{pf.target.value='';suggestTarget()};
pf.segmented.onchange=()=>{showRangeFields();if(pf.segmented.checked)suggestTarget()};
async function fileData(file,path){if(file.size>2*1024*1024)throw Error('파일당 2 MiB까지 지원합니다');return {path:path||file.name,content:new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer())}}
$('projectForm').onsubmit=async e=>{e.preventDefault();const data={name:pf.name.value,goal:pf.goal.value,memberships:[...selected].map(([profile_id,propose])=>({profile_id,propose})),policy:{anonymous_comments:pf.ac.checked,anonymous_votes:pf.av.checked,live:pf.live.checked,revisions:Number(pf.rev.value)}};
 if(pf.segmented.checked&&!$('workOptions').disabled)data.file_work={source:pf.source.value,target:pf.target.value.trim(),lines:Number(pf.chunkLines.value)};
 if(!editId)data.files=await Promise.all([...pf.file.files].map(f=>fileData(f)));const saved=await save(editId?'/projects/'+editId+'/configure':'/projects',data);draft=false;await reload();await openProject(editId||saved.id)};
async function openProject(id){detail=null;before='';boardSignature='';$('events').replaceChildren();$('query').value='';$('eventFilter').value='all';clearPreview();go('detail');history.replaceState(null,'','#project/'+id);await refresh(id)}
$('backProjects').onclick=()=>go('projects');
async function act(op,mode){await save('/projects/'+detail.id+'/'+op,mode?{mode}:{});await refresh(detail.id)}
function renderStatus(run) {
 const root=$('status');
 if(!run){root.replaceChildren(node('p','시작 전'));return}
 const phases={proposal:'제안',proposal_pass:'제안 패스',revision:'수정안',comment:'코멘트',respond:'제안자 답변',followup:'답변 검토',comment_pass:'코멘트 패스',vote:'투표',execute:'승인안 실행',execution:'변경 적용'};
 const errors={transport:'연결·시간 초과',provider_http:'모델 서버',empty_output:'빈 응답',truncated:'출력 길이',invalid_json:'JSON 구문',schema:'응답 형식',read_tool:'조회 도구',validation:'행동 검증',runtime:'실행'};
 const stops={'File complete':'모든 구간 적용 완료','Turn limit':'최대 턴 수 도달','Call limit':'실행 호출 한도 도달','Action call limit':'행동 호출 한도 도달','All proposers passed':'모든 제안권자 연속 패스','User pause':'사용자 일시정지','User ended':'사용자 종료'};
 const status=({running:'진행 중',paused:'일시정지',ended:'종료'})[run.status];
 const badge=styled('strong','run-state '+run.status,status);
 const facts=styled('dl','run-facts');
 const add=(label,value)=>{if(value)facts.append(node('dt',label),node('dd',value))};
 add('현재 턴',run.turn+'턴'+(run.rev?' · 수정 '+run.rev+'차':''));
 if(run.status!=='ended')add('단계',[phases[run.phase],run.actor_name].filter(Boolean).join(' · '));
 add(run.mode==='mock'?'Mock 호출':'모델 호출',run.calls+'회'+(run.calling&&run.mode==='model'?' · 응답 대기 중':''));
 add('최근 처리',phases[run.last_success]);
 if(run.tries&&run.status==='running')add('자동 재시도',run.tries+' / 2');
 const reason=run.reason?.startsWith('Action failed (')?'재시도 소진':(stops[run.reason]||run.reason);
 add('정지 사유',reason);
 root.replaceChildren(badge,facts);
 if(run.last_error)root.append(styled('p','event-note error',(errors[run.error_type]||'오류')+' · '+run.last_error));
}
let previewPath='',previewVersion=-1,previewRequest=0;
function clearPreview(){
 previewPath='';previewVersion=-1;previewRequest++;$('content').replaceChildren();
}
async function showFile(project,path){
 previewPath=path;previewVersion=project.version;const ticket=++previewRequest;
 const address='/projects/'+project.id+'/file?path='+encodeURIComponent(path);
 const body=await api(address);
 if(page!=='detail'||detail?.id!==project.id||ticket!==previewRequest)return;
 const download=btn('다운로드',async()=>{
   const latest=await api(address);
   const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([latest],{type:'text/plain;charset=utf-8'}));
   a.download=path.split('/').pop();a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
 });
 const actions=styled('div','row');actions.append(download,btn('닫기',clearPreview));
 $('content').replaceChildren(styled('pre','code',body),actions);
}
$('jumpToTools').onclick=e=>{e.preventDefault();$('projectTools').scrollIntoView()};
async function refresh(id){const token=++version;const url='/projects/'+id;const filters=new URLSearchParams({q:$('query').value,before,category:$('eventFilter').value});const [p,board]=await Promise.all([api(url),api(url+'/board?'+filters)]);if(token!==version||page!=='detail')return;detail=p;
 $('projectName').textContent=p.name;$('goal').textContent=p.goal;renderStatus(p.run);const active=p.run&&p.run.status!=='ended';const members=active?p.run_members:p.members;
 list('members',members.map(m=>{
   const box=styled('div','member'), text=node('div','');
   text.append(node('strong',m.name));
   if(m.persona)text.append(styled('p','member-bio',m.persona.trim().split(/\r?\n/,1)[0]));
   text.append(node('small',(m.propose?'제안 · 검토 · 투표':'검토 · 투표')+' / '+(m.model||'이전 모델')));
   box.title=[m.persona,...(m.traits||[])].filter(Boolean).join(' · ');
   box.append(styled('span','avatar',m.name.slice(0,1)),text);
   return box;
 }),'등록된 참여자가 없습니다.');
 const work=p.file_work,completed=work && work.done===work.total && !work.repair_line,progress=$('workProgress');progress.replaceChildren();
 if(work){const bar=node('progress','');bar.value=work.done;bar.max=work.total;bar.setAttribute('aria-label','승인되어 적용된 줄 수');progress.append(node('strong',work.done.toLocaleString()+' / '+work.total.toLocaleString()+'줄 적용'),bar,node('small',work.source+' → '+work.target));if(work.repair_line)progress.append(node('small',work.repair_line+'줄 서식 재검토'));}
 const reasons=p.members.filter(m=>m.reason).map(m=>m.name+' · '+m.reason);if(!p.members.some(m=>m.propose))reasons.push('제안 가능한 참여자를 선택하세요');$('blocked').textContent=active||completed?'':reasons.join('\n');
 const start=btn('프로젝트 실행',()=>act('start','model'));start.disabled=!!active||!!reasons.length||!!completed;$('controls').replaceChildren(start);
 if(!active&&reasons.length)$('controls').append(btn('모델 연결 설정',()=>go('connections')),btn('에이전트 설정',()=>go('agents')));
 if(active){const paused=p.run.status==='paused';$('controls').append(btn(paused?'재개':'일시정지',()=>act(paused?'resume':'pause')),btn('종료',()=>act('end')))}
 $('mockStart').disabled=!!work||!!active||!p.members.some(m=>m.propose);$('editProject').disabled=active&&!(p.run.status==='paused'&&p.run.phase==='proposal');
 list('files',p.files.map(path=>btn(path,()=>showFile(p,path))),'등록된 파일이 없습니다.');
 if(previewPath&&previewVersion>=0&&previewVersion!==p.version){
    if(p.files.includes(previewPath))showFile(p,previewPath);else clearPreview();
 }
 list('rules',Object.values(p.rules).map(v=>node('p',v.rule.title+' · '+v.rule.content+'\n'+v.source)),'활성 규칙 없음');
 renderBoard(p,board,!before&&!$('query').value&&$('eventFilter').value==='all');$('latest').disabled=!before;
 $('older').disabled=!board.before;$('older').onclick=()=>{before=board.before;refresh(id)}}
$('mockStart').onclick=()=>act('start','mock');$('latest').onclick=$('eventFilter').onchange=$('query').oninput=()=>{before='';if(detail)refresh(detail.id)};
$('upload').onsubmit=async e=>{e.preventDefault();const f=e.target.elements;await save('/projects/'+detail.id+'/upload',await fileData(f.file.files[0],f.path.value));await refresh(detail.id)};
reload().then(()=>{const match=location.hash.match(/^#project\/([a-f0-9]+)$/);if(match&&projects.some(p=>p.id===match[1]))openProject(match[1]);else go('projects')});
setInterval(()=>{if(page==='detail'&&detail)refresh(detail.id)},2500);


$('refreshAgentModels').onclick=async()=>{
 const id=af.connection.value;
 notify('설치된 모델을 조회하고 있습니다…');
 const updated=await api('/connections/'+id+'/check',{});
 Object.assign(connection(id),updated);
 if(af.connection.value!==id)return;
 models(af.model,updated,af.model.value);
 agentState();
 notify(updated.status==='online'?updated.models.length+'개 설치 모델을 조회했습니다.':'Ollama 서버에 연결할 수 없습니다. 서버 주소를 확인하세요.');
};

