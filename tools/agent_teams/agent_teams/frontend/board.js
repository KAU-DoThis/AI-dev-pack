const decisionLabels = {
  APPROVE: '가결', REJECT: '부결', REQUEST_CHANGES: '수정 요청',
  NO_MAJORITY: '과반수 없음', REVISION_LIMIT: '수정 한도 도달', AUTHOR_REVISION:'제안자가 수정 수용'
};
let boardSignature = '';

function styled(tag, className, text = '') {
  const el = document.createElement(tag);
  el.className = className;
  el.textContent = text;
  return el;
}

function activityTime(value) {
  if (!value) return styled('span', 'activity-time', '—');
  const date = new Date(value);
  const today = new Date();
  const options = date.toDateString() === today.toDateString()
    ? {hour:'2-digit', minute:'2-digit'}
    : {year:'numeric', month:'2-digit', day:'2-digit'};
  const time = styled('time', 'activity-time', date.toLocaleString('ko-KR', options));
  time.dateTime = value;
  time.title = date.toLocaleString('ko-KR');
  return time;
}

function disclosure(key, title, className = '') {
  const box = styled('details', className);
  box.dataset.key = key;
  box.append(styled('summary', '', title));
  return box;
}

function participantLabel(id, members) {
  if (!id || id === 'anonymous') return '익명';
  if (/^comment-\d+$/.test(id)) return '익명 ' + id.slice(8);
  return members.find(m => m.id === id)?.name || id;
}

function ballotResult(proposal, members) {
  const box = styled('div','ballot');
  if(proposal.withdrawn){
    box.append(styled('strong','',decisionLabels[proposal.decision]),styled('span','',proposal.decision==='AUTHOR_REVISION'?'원안을 거두고 수정안을 다시 심의합니다.':'수정 한도에 도달해 이번 안건을 마쳤습니다.'));
    return box;
  }
  const tally = proposal.tally;
  if (tally) {
    const unanimous = proposal.decision==='APPROVE' && !tally.REJECT && !tally.REQUEST_CHANGES;
    box.append(styled('strong','',unanimous?'전원 찬성':proposal.decision==='APPROVE'?'과반 찬성':proposal.decision ? decisionLabels[proposal.decision] : '중간 집계'));
    box.append(styled('span','', '찬성 '+tally.APPROVE+'  ·  반대 '+tally.REJECT+'  ·  수정 요청 '+tally.REQUEST_CHANGES));
    if (proposal.ballots) {
      const labels = {APPROVE:'찬성', REJECT:'반대', REQUEST_CHANGES:'수정 요청'};
      for (const [id,vote] of Object.entries(proposal.ballots)) {
        box.append(styled('small','',participantLabel(id,members)+' · '+labels[vote]));
      }
    }
  }
  for(const reason of proposal.change_reasons||[])box.append(styled('p','vote-reason','수정 요청 이유 · '+reason));
  return box;
}

function changes(event) {
  const box = disclosure('change-'+event.seq, '제안한 변경 보기', 'change');
  for (const op of event.proposal.payload.operations) {
    const labels = {create_file:'파일 생성',update_file:'파일 수정',delete_file:'파일 삭제',
      create_rule:'규칙 생성',update_rule:'규칙 수정',delete_rule:'규칙 폐지'};
    box.append(styled('strong','file-label', (labels[op.type] || op.type)+' · '+(op.path || op.rule?.title || op.rule_id)));
    const body = op.content ?? op.diff ?? op.rule?.content ?? op.reason;
    if (body !== undefined) box.append(styled('pre','code',body));
  }
  return box;
}

function threadCard(thread, members, current) {
  const events = thread.events;
  const posts = events.filter(e => e.kind === 'proposed');
  const post = posts.at(-1);
  const last = events.at(-1);
  const outcome = events.findLast(e => ['applied','execution_failed','execution_cancelled','decision','proposal_pass'].includes(e.kind));
  const state = current && current.status !== 'ended' && thread.turn === current.turn
    ? (current.status==='paused'?'일시정지':({proposal:'제안 준비',comment:'의견 수렴',respond:'제안자 답변',followup:'답변 검토',vote:'표결 중',revision:'수정 중',execute:'적용 대기'})[current.phase])
    : ({applied:'적용 완료',execution_failed:'적용 실패',execution_cancelled:'적용 취소',proposal_pass:'패스',
        decision:decisionLabels[outcome?.proposal?.decision]})[outcome?.kind];
  const key = String(thread.run || 'setup')+'-'+String(thread.turn);
  const box = disclosure(key,'','thread');
  const headline = box.firstChild;
  const meta = styled('div','thread-meta');
  meta.append(styled('span','turn-label',thread.turn ? '턴 '+thread.turn : '프로젝트 준비'));
  if (state) meta.append(styled('span','pill '+(outcome?.kind==='applied'?'applied':''),state));
  if (post?.revision) meta.append(styled('span','','수정 '+post.revision+'차'));
  let title = post?.proposal.payload.title || (outcome?.kind==='proposal_pass'?'이번 턴 제안을 패스했습니다':thread.turn?'제안 대기 및 실행 기록':'입력 파일 등록');
  if(!post && current?.turn===thread.turn && current.work && (current.work.done<current.work.total || current.work.repair_line) && current.work.next_end) {
    title=current.work.target+' · '+(current.work.repair_line?current.work.repair_line+'줄 서식 재검토':(current.work.done+1)+'–'+current.work.next_end+'줄');
  }
  const comments = events.filter(e => e.kind==='comment');
  headline.className = 'thread-columns';
  const subject = styled('div', 'thread-subject');
  const heading = styled('h3', '', title);
  if (comments.length) {
    const count = styled('span', 'thread-count', '[' + comments.length + ']');
    count.setAttribute('aria-label', '댓글 ' + comments.length + '개');
    heading.append(' ', count);
  }
  subject.append(heading, meta);
  const author = styled('span', 'thread-author', post ? participantLabel(post.author, members) : '—');
  headline.append(subject, author, activityTime(last?.created_at));
  const content = styled('div','thread-body');
  if(!events.length && current) content.append(styled('p','event-note',(current.actor_name||'에이전트')+'의 제안을 기다리는 중입니다.'));
  for (const event of events) {
    if (event.kind==='proposed') {
      const article = styled('div','post');
      article.append(styled('strong','',participantLabel(event.author,members)+' · '+(event.revision?'수정안 '+event.revision+'차':'최초 제안')),
        styled('p','',event.proposal.payload.description));
      if(event.proposal.payload.rationale)article.append(styled('strong','',event.revision?'이렇게 수정한 이유':'이렇게 제안한 이유'),styled('p','',event.proposal.payload.rationale));
      article.append(changes(event));
      content.append(article);
    } else if (event.kind==='comment') {
      const label=participantLabel(event.comment.author,members);
      const reply=styled('div','reply');
      const text=styled('div','reply-text');
      const author = styled('strong','',label);
      const member = current && members.find(m => m.id === event.comment.author);
      if (member?.persona) {
        const profile = disclosure('profile-'+event.seq, '', 'reply-profile');
        profile.firstChild.append(author);
        profile.append(styled('p','',member.persona));
        text.append(profile);
      } else {
        text.append(author);
      }
      if(event.comment.kind){
        const kinds={change:'수정 제안',question:'질문',agree:'동의',note:'의견'};
        const ref=event.comment.reply_to?' · 의견 '+event.comment.reply_to+'에 답글':'';
        text.append(styled('small','',event.number+' · '+kinds[event.comment.kind]+ref));
      }
      text.append(styled('p','',event.comment.body ?? '의견을 패스했습니다.'));
      if(event.comment.reason)text.append(styled('p','discussion-reason','이유 · '+event.comment.reason));
      reply.append(styled('span','avatar',label.slice(0,1)),text);
      content.append(reply);
    } else if (event.kind==='respond') {
      const summary=event.summary || events.find(e=>e.revision===event.revision && e.kind==='decision')?.proposal.reply_summary;
      if(summary)content.append(styled('strong','',participantLabel(event.author,members)+' · 제안자 정리'),styled('p','',summary));
      for(const answer of event.answers){
        const source=events.find(e=>e.revision===event.revision && e.kind==='comment' && e.number===answer.number);
        const row=styled('div','discussion-answer');
        row.append(styled('strong','',participantLabel(event.author,members)+' → '+participantLabel(source?.comment.author,members)+' · 의견 '+answer.number+'에 답변'),styled('p','',answer.body));
        if(answer.disposition==='amend' && answer.before) row.append(styled('p','discussion-reason','수용한 변경 · '+answer.before+' → '+answer.after));
        content.append(row);
      }
    } else if (event.kind==='followup') {
      const source=events.find(e=>e.revision===event.revision && e.kind==='comment' && e.number===event.number);
      const row=styled('div','discussion-answer');
      row.append(styled('strong','',participantLabel(source?.comment.author,members)+' · 의견 '+event.number+(event.stance==='settled'?' · 우려 해소':' · 이견 남음')),styled('p','',event.body));
      content.append(row);
    } else if (event.kind==='decision') {
      content.append(ballotResult(event.proposal,members));
    } else {
      const message = {started:'실행 시작',ended:'실행 종료',proposal_pass:'제안 패스'+(event.reason?' · '+event.reason:''),
        applied:event.repair?'기존 '+event.first+'줄 서식 수정 적용':event.last ? '결과 파일에 '+event.first+'–'+event.last+'줄 적용 · 전체 '+event.total+'줄' : '승인된 변경 적용',
        execution_cancelled:'실행 취소',execution_failed:'적용 실패 · '+event.reason,
        action_error:'응답 오류 · 시도 '+event.attempt+' · '+event.detail,
        repair_resolved:event.line+'줄의 기존 승인본이 서식 검사를 통과했습니다.',
        range_split:'작업 구간을 '+event.lines+'줄로 축소',upload:'파일 등록 · '+event.path}[event.kind];
      if(message) content.append(styled('p','event-note '+(/error|failed/.test(event.kind)?'error':''),message));
    }
  }
  if (current?.phase==='vote' && current.turn===thread.turn && current.proposal?.tally && !current.proposal.decision)
    content.append(ballotResult(current.proposal,members));
  if (events.length) {
    const raw = disclosure('raw-'+key, '디버그 기록 · '+events.length+'건','raw');
    raw.append(styled('pre','code',JSON.stringify(events,null,2)));
    content.append(raw);
  }
  box.append(content);
  return box;
}

function renderBoard(project, data, atLatest) {
  const board=document.getElementById('events');
  const run=project.run;
  const threads=[...data.threads];
  if (atLatest && run?.status==='running' && !threads.some(t=>t.run===run.id && t.turn===run.turn)) {
    threads.unshift({run:run.id, turn:run.turn, events:[]});
  }
  const members=[...project.run_members,...project.members];
  const signature=JSON.stringify([project.id,threads,run?.status,run?.turn,run?.phase,project.proposal?.tally,members.map(m=>[m.id,m.name])]);
  if (boardSignature===signature) return;
  const opened=new Set([...board.querySelectorAll('details[open]')].map(el=>el.dataset.key));
  const focused=document.activeElement?.closest('#events details')?.dataset.key;
  boardSignature=signature;
  const cards=threads.map(t=>threadCard(t,members,t.run===run?.id?{...run,proposal:project.proposal,work:project.file_work}:null));
  board.replaceChildren(...(cards.length?cards:[styled('p','empty','표시할 토론이 없습니다.')]));
  board.querySelectorAll('details').forEach(el=>{
    el.open=opened.has(el.dataset.key);
    if(focused===el.dataset.key) el.querySelector('summary')?.focus({preventScroll:true});
  });
}
