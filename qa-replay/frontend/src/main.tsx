import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import './style.css';
import {ReleaseWorkspace} from './ReleaseWorkspace';
import {RequirementVersions} from './RequirementVersions';

type Requirement = {id:string; title:string; description:string; test_case_id:number|null};
type Revision = {id:number; case_id:number; version:number; approved:boolean; scenario:unknown};
type Check = {step:number; field:string; expected:unknown; actual:unknown; present?:boolean; passed:boolean};
type Run = {requirement_version_label:string;change_review_id:number|null;run_id:number; revision_id:number; test_case_version:number; requirement_id:string; test_case_id:number; target_version:string; original_run_id:number|null; executed_at:string; verdict:string; checks:Check[]; system_error:string|null};
type Detail = Requirement & {revisions:Revision[]; runs:Run[]};
async function api<T>(path:string, body?:unknown):Promise<T>{
 const response=await fetch('/api'+path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 const data=await response.json(); if(!response.ok) throw new Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail,null,2)); return data;
}
const show=(value:unknown)=>value===undefined?'필드 없음':JSON.stringify(value);
function App(){
 const [requirements,setRequirements]=useState<Requirement[]>([]), [selected,setSelected]=useState('REQ-002');
 const [detail,setDetail]=useState<Detail|null>(null),[revisionId,setRevisionId]=useState<number|null>(null),[draft,setDraft]=useState('');
 const [error,setError]=useState(''),[notice,setNotice]=useState(''),[busy,setBusy]=useState(false);
 const [left,setLeft]=useState<number|null>(null),[right,setRight]=useState<number|null>(null),[target,setTarget]=useState('v1');
 const [form,setForm]=useState({id:'',title:'',description:''});
 const revision=detail?.revisions.find(r=>r.id===revisionId);
 const dirty=!!revision && draft!==JSON.stringify(revision.scenario,null,2);
 async function refresh(id=selected,preferred?:number){
  const [list,d]=await Promise.all([api<Requirement[]>('/requirements'),api<Detail>('/requirements/'+encodeURIComponent(id))]);
  setRequirements(list);setDetail(d);
  const r=d.revisions.find(v=>v.id===preferred)??d.revisions.at(-1);
  setRevisionId(r?.id??null);setDraft(r?JSON.stringify(r.scenario,null,2):'');
  return d;
 }
 useEffect(()=>{setDetail(null);setLeft(null);setRight(null);setError(''); refresh().catch(e=>setError(e.message));},[selected]);
 async function act(fn:()=>Promise<void>){setBusy(true);setError('');setNotice('');try{await fn();}catch(e){setError(e instanceof Error?e.message:String(e));}finally{setBusy(false);}}
 async function run(original?:Run){
  const id=original?.revision_id??revisionId;
  const result=await api<Run>('/revisions/'+id+'/runs',{target:original?'v2':target,original_run_id:original?.run_id??null});
  await refresh(selected,id!); if(original){setLeft(original.run_id);setRight(result.run_id);}else{setLeft(result.run_id);setRight(null);}
  setNotice(`실행 #${result.run_id} 완료 · ${result.verdict}`);
 }
 function card(run:Run|undefined){return run?<article className="run-card">
  <div className="row"><h3>실행 #{run.run_id} <small>{run.target_version}</small></h3><span className={'badge '+run.verdict}>{run.verdict}</span></div>
  <p className="muted">{run.requirement_id} · 요구사항 {run.requirement_version_label} · 재검토 #{run.change_review_id??'없음'} → TC-{run.test_case_id} / 버전 {run.test_case_version}<br/>{new Date(run.executed_at).toLocaleString('ko-KR')}<br/>원본 실행: {run.original_run_id?'#'+run.original_run_id:'최초 실행'}</p>
  {run.system_error&&<pre className="error">시스템 오류: {run.system_error}</pre>}
  <div className="table-wrap"><table><thead><tr><th>검증 항목</th><th>기대값</th><th>실제값</th><th>판정</th></tr></thead><tbody>{run.checks.map((c,i)=><tr key={i}><td>{c.step}단계 · {c.field}</td><td><code>{show(c.expected)}</code></td><td><code>{c.present===false?'필드 없음':show(c.actual)}</code></td><td className={c.passed?'pass':'fail'}>{c.passed?'통과':'실패'}</td></tr>)}</tbody></table></div>
  <div className="actions"><a href={`/api/runs/${run.run_id}/export?format=json`} download>JSON 증빙 ↓</a><a href={`/api/runs/${run.run_id}/export?format=csv`} download>CSV 증빙 ↓</a><button disabled={busy} onClick={()=>act(()=>runAgain(run))}>동일 승인 버전으로 v2 재시험</button></div>
 </article>:<div className="empty">실행을 선택하면 항목별 검증 결과가 표시됩니다.</div>;}
 async function runAgain(r:Run){await run(r);}
 return <div className="app"><aside><div className="brand"><span className="logo">↻</span> QA Replay</div><p className="aside-label">검증 워크스페이스</p><nav><a href="#requirements" className="active">▤ 요구사항</a><a href="#scenario">▧ 시나리오 상세</a><a href="#runs">◷ 실행 기록</a><a href="#requirement-versions">⇄ 버전·변경 영향</a><a href="#releases">✓ 릴리스·조치·검토</a></nav><div className="aside-bottom"><span className="dot"/> 로컬 데모 모드<br/><small>API 키 없이 전체 흐름을 검증합니다.</small></div></aside>
 <main><header><div><p className="eyebrow">ALFRED / QA REPLAY MVP</p><h1>요구사항에서 검증 증빙까지</h1><p className="muted">초안을 검토하고, 같은 시나리오로 변경 전후의 결과를 확인하세요.</p></div><span className="local">SQLite · 로컬 저장</span></header>
 <div className="flow">01 요구사항 <span>→</span> 02 초안·승인 <span>→</span> 03 실행 <span>→</span> 04 재시험·증빙</div>
 {error&&<pre role="alert" className="error">{error}</pre>}{notice&&<p role="status" className="notice">{notice}</p>}
 <section id="requirements"><div className="section-title"><h2>요구사항 <small>{requirements.length}개</small></h2><button disabled={busy} onClick={()=>act(async()=>{await api('/seed',{});await refresh();setNotice('예시 요구사항 초기화 완료');})}>예시 데이터 초기화</button></div>
 <div className="requirements">{requirements.map(r=><button key={r.id} className={'req '+(selected===r.id?'selected':'')} onClick={()=>setSelected(r.id)}><span>{r.id}<small>{r.test_case_id?'TC-'+r.test_case_id:'초안 대기'}</small></span><strong>{r.title}</strong></button>)}</div>
 <details><summary>+ 새 요구사항 등록</summary><form onSubmit={e=>{e.preventDefault();act(async()=>{await api('/requirements',form);setSelected(form.id);setForm({id:'',title:'',description:''});});}}><div className="form-grid"><input aria-label="고유 ID" placeholder="고유 ID (예: REQ-006)" required value={form.id} onChange={e=>setForm({...form,id:e.target.value})}/><input aria-label="제목" placeholder="요구사항 제목" required value={form.title} onChange={e=>setForm({...form,title:e.target.value})}/></div><textarea aria-label="상세 설명" placeholder="상세 설명" required value={form.description} onChange={e=>setForm({...form,description:e.target.value})}/><button disabled={busy} className="primary">등록</button></form></details></section>
 <RequirementVersions requirementId={selected} onChanged={()=>refresh()}/>
 {detail&&<><section id="scenario"><div className="section-title"><div><p className="eyebrow">{detail.id} · {detail.test_case_id?'TC-'+detail.test_case_id:'테스트 케이스 생성 대기'}</p><h2>{detail.title}</h2></div><button className="primary" disabled={busy} onClick={()=>act(async()=>{const r=await api<Revision>('/requirements/'+selected+'/generate',{});await refresh(selected,r.id);setNotice('템플릿 초안이 생성되었습니다. 내용을 검토한 뒤 승인하세요.');})}>템플릿 초안 생성</button></div><p>{detail.description}</p>
 <div className="row"><label>시나리오 버전 <select value={revisionId??''} onChange={e=>{const r=detail.revisions.find(v=>v.id===Number(e.target.value));setRevisionId(r?.id??null);setDraft(r?JSON.stringify(r.scenario,null,2):'');}}><option value="" disabled>버전 선택</option>{detail.revisions.map(r=><option key={r.id} value={r.id}>v{r.version} · {r.approved?'승인됨':'검토 대기'}</option>)}</select></label>{revision&&<span className={'badge '+(revision.approved?'PASS':'pending')}>{dirty?'편집 중 · 새 버전 저장 필요':revision.approved?'승인 완료':'검토 대기'}</span>}</div>
 <p className="muted">고정 동작: register(등록), get(조회) · expected_json은 점 경로로 필드를 지정합니다. 수정 저장은 새 버전을 생성하며 기존 실행 증빙을 보존합니다.</p>
 <textarea className="editor" aria-label="시나리오 JSON 편집" spellCheck={false} value={draft} placeholder={'{"title":"시나리오 제목","steps":[{"action":"get","input":{"device_id":999},"expected_status":404,"expected_json":{}}]}'} onChange={e=>setDraft(e.target.value)}/>
 <div className="actions"><button disabled={busy||!draft} onClick={()=>act(async()=>{const r=await api<Revision>('/requirements/'+selected+'/revisions',JSON.parse(draft));await refresh(selected,r.id);setNotice('새 버전으로 저장했습니다. 승인 후 실행할 수 있습니다.');})}>새 버전으로 저장</button><button disabled={busy||!revision||dirty||revision.approved} onClick={()=>act(async()=>{await api('/revisions/'+revisionId+'/approve',{});await refresh(selected,revisionId!);setNotice('검토한 버전을 승인했습니다.');})}>검토 완료 · 승인</button><div className="spacer"/><label>대상 <select value={target} onChange={e=>setTarget(e.target.value)}><option value="v1">v1 · 중복 허용 결함</option><option value="v2">v2 · 중복 차단 수정</option><option value="v3">v3 · 오류 코드 포함</option></select></label><button className="primary" disabled={busy||!revision?.approved||dirty} onClick={()=>act(()=>run())}>{busy?'처리 중…':'승인 버전 실행 →'}</button></div></section>
 <section id="runs"><div className="section-title"><div><p className="eyebrow">EXECUTION EVIDENCE</p><h2>실행 기록과 재시험 비교</h2></div><small>FAIL: 검증 불일치 · ERROR: 시스템 오류</small></div>
 <div className="history">{detail.runs.length?detail.runs.map(r=><button key={r.run_id} onClick={()=>{setLeft(r.original_run_id??r.run_id);setRight(r.original_run_id?r.run_id:null);}}><span className={'badge '+r.verdict}>{r.verdict}</span> #{r.run_id} · {r.target_version} · 시나리오 v{r.test_case_version}{r.original_run_id&&` · 원본 #${r.original_run_id}`}</button>):<p className="muted">아직 실행 기록이 없습니다. 초안을 승인한 뒤 v1에서 실행하세요.</p>}</div>
 <div className="comparison"><div><label>첫 실행 <select value={left??''} onChange={e=>setLeft(Number(e.target.value)||null)}><option value="">선택</option>{detail.runs.map(r=><option key={r.run_id} value={r.run_id}>#{r.run_id} · {r.target_version} · v{r.test_case_version}</option>)}</select></label>{card(detail.runs.find(r=>r.run_id===left))}</div><div><label>재시험 <select value={right??''} onChange={e=>setRight(Number(e.target.value)||null)}><option value="">선택</option>{detail.runs.map(r=><option key={r.run_id} value={r.run_id}>#{r.run_id} · {r.target_version} · v{r.test_case_version}</option>)}</select></label>{card(detail.runs.find(r=>r.run_id===right))}</div></div>
 {left&&right&&<p className="muted">{detail.runs.find(r=>r.run_id===left)?.revision_id===detail.runs.find(r=>r.run_id===right)?.revision_id?'동일 시나리오 버전 비교':'주의: 서로 다른 시나리오 버전의 실행입니다.'}</p>}
 </section></>}
 <ReleaseWorkspace onRequirement={setSelected}/>
 <footer>QA Replay · 요구사항 → 실패 실행 → 조치 티켓 → 재시험 → 릴리스 검토 결정</footer></main></div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
