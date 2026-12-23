{
const D=JSON.parse(document.getElementById('data').textContent);
const $=id=>document.getElementById(id);
const esc=s=>String(s??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
const C=D.conditions,S=D.summary,[A,B]=C.map(c=>c.id);
if(D.preview)$('banner').innerHTML=`<div class="preview">${esc(D.preview)}</div>`;
const T=D.story,W=T.work,cprA=S[A].cpr,cprB=S[B].cpr;
const m2=v=>v==null?'n/a':`$${v.toFixed(2)}`,m3=v=>v==null?'n/a':`$${v.toFixed(3)}`;
const nf=v=>Math.round(v).toLocaleString('en-US'),kf=v=>`${(v/1000).toFixed(1)}K`;
const save=cprA&&cprB?Math.round((1-cprB/cprA)*100):null;
const ST=D.stats,M=ST?Object.fromEntries(ST.measures.map(m=>[m.key,m])):{};
const sgn=v=>(v>0?'+':v<0?'−':'')+Math.abs(v);
const pp=v=>sgn(Math.round(v*100));
const eff=m=>m.scale==='points'?`${pp(m.effect)} pts`:`${pp(m.effect)}%`;
const ci=(m,lo=m.lo,hi=m.hi)=>m.scale==='points'?`${pp(lo)} to ${pp(hi)} pts`:`${pp(lo)}% to ${pp(hi)}%`;
const vtxt=m=>({better:'Clear',worse:'Clear, worse',inconclusive:'Not yet clear'})[m.verdict]||'Can\'t tell';
const vcls=m=>({better:'v-clear',worse:'v-worse'})[m.verdict]||'v-open';
const pf=v=>v==null?'n/a':v<0.001?'< 0.001':v.toFixed(v<0.01?3:2);
const fv=(m,v)=>v==null?'n/a':m.scale==='points'?`${Math.round(v*100)}%`:m.key==='cost_per_right'?m2(v):m.key==='cost_per_question'?m3(v):m.key==='median_time'?`${Math.round(v)} s`:v.toFixed(1);
const sure=k=>{const m=M[k];return m&&m.lo!=null?`<p class="sure ${vcls(m)}"><a href="#sure">${m.verdict==='inconclusive'?'Not yet clear':'Clear'}: ${ci(m)}</a></p>`:''};
$('headline').textContent=`With its context, the AI analyst got ${S[B].ok}% of answers right instead of ${S[A].ok}%${save>0?`, and each right answer cost ${save}% less`:''}.`;
$('lede').textContent=`An AI analyst (${D.answer_model}) answered ${D.counts.questions} questions about Shiftnook, a made-up team-scheduling app with ${D.issues.length} data problems planted on purpose, ${D.counts.repeats} time${D.counts.repeats>1?'s':''} each in two setups: raw data with no context, and modeled data with its context in the prompt (metric definitions, decisions, known issues and events). On raw data ${S[A].bad}% of answers were confidently wrong: wrong, with no warning about what made them wrong. With context, ${S[B].bad}%. The answer key comes from the simulation that made the data, not from SQL.`+(ST&&M.right&&M.cost_per_right?(M.cost_per_right.verdict==='better'&&M.right.verdict==='inconclusive'?` With ${ST.questions} questions, the savings in cost and time are clear. The gains in accuracy point the same way but aren't conclusive yet: it would take about ${Math.min(M.right.questions_needed,M.confidently_wrong.questions_needed)} to ${Math.max(M.right.questions_needed,M.confidently_wrong.questions_needed)} questions to settle them.`:` How sure each of these is: see How sure, below.`):'')+(D.screen?(()=>{const c=D.screen.configs,b0=c.find(x=>x.key==='baseline'),f=c.filter(x=>x.key!=='baseline'&&x.frontier&&x.verdict!=='worse')[0];return f?` Then ${f.label.replace(/,.*$/,'')}, a much smaller model, answered with the same context and matched it on every question, at ${Math.round((1-f.cost_per_right/b0.cost_per_right)*100)}% less per usable answer.`:''})():'');
const tile=(l,a,b,sub,good,k)=>`<div class="tile"><b>${l}</b><div class="tv"><span class="from">${a} →</span><span class="to${good?' good':''}">${b}</span></div><p>${sub}</p>${sure(k)}</div>`;
$('tiles').innerHTML=[
 tile('Right answers',`${S[A].ok}%`,`${S[B].ok}%`,'Right, or asked or declined when it should',S[B].ok>S[A].ok,'right'),
 tile('Confidently wrong',`${S[A].bad}%`,`${S[B].bad}%`,'Wrong, with no warning about why',S[B].bad<S[A].bad,'confidently_wrong'),
 tile('Cost per right answer',m2(cprA),m2(cprB),`${m3(S[A].cost)} → ${m3(S[B].cost)} per question (API-equivalent, est.)`,cprB<cprA,'cost_per_right'),
 tile('Median time per answer',`${Math.round(S[A].t)} s`,`${Math.round(S[B].t)} s`,`${S[A].sql.toFixed(1)} → ${S[B].sql.toFixed(1)} SQL queries per question`,S[B].t<S[A].t,'median_time')].join('');
const seg=(c,v)=>`<i class="${c}" style="width:${v}%">${v>=9?v+'%':''}</i>`;
$('bars').innerHTML=C.map(c=>{const s=S[c.id];return `<div class="bar"><div class="bl"><b>${c.layer}</b><span>${c.ctx}</span></div><div class="track" role="img" aria-label="${s.ok}% right, ${s.flag}% flagged or asked, ${s.bad}% confidently wrong">${seg('s-ok',s.ok)}${seg('s-flag',s.flag)}${seg('s-bad',s.bad)}</div><div class="bv">${s.bad}%</div></div>`}).join('');
const errs=C.reduce((a,c)=>a+S[c.id].errors,0);
$('barnote').textContent=`Share of ${S[A].n} graded runs per setup. A wrong answer counts as flagged only if it warned about what makes it wrong: the problem that moves the number, or the definition it chose. Under a looser rule, where a caveat about any issue that bears on the question counts, the confidently wrong rate is ${S[A].bad_any}% on raw data and ${S[B].bad_any}% with context.${errs?` ${errs} failed run${errs>1?'s are':' is'} left out.`:''}`;

const find=(n,title,paras,ev,cls='')=>`<article class="find ${cls}"><div class="say"><h3>${n?`<span class="n">${n}</span>`:''}${esc(title)}</h3>${paras.filter(Boolean).map(p=>`<p>${p}</p>`).join('')}</div><div class="ev">${ev}</div></article>`;
const big=(l,a,b,sub)=>`<div><b>${l}</b><span>${a} → ${b}</span>${sub?`<small>${sub}</small>`:''}</div>`;
const finds=[];let k=0;
$('howintro').textContent=`Context helped most where the data can't show the answer: a delay that no row records, and definitions that people agreed outside the data. Where the data does show the problem, the model found it without help. All numbers here come from the same ${S[A].n+S[B].n} runs as the chart above.`;
if(T.cw.length){const c0=T.cw[0],both=T.cw.length===2?'both questions':`${T.cw.length} questions`;
 const ev=T.cw.map(q=>`<div><p class="evq">${esc(q.text)}</p><div class="evr"><span>Raw data, ${q.runs} of ${q.of} runs</span><span class="bad">${q.raw}${q.off?` (${q.off} ${q.dir})`:''}</span><span>With context</span><span class="ok">${q.modeled}</span><span>Answer key</span><span>${q.truth}</span></div><p class="setup">${esc(q.label)}</p></div>`).join('')
  +(c0.rawCaveats.length?`<p class="cav">A raw-data caveat: ${esc(c0.rawCaveats[0])}</p>`:'');
 finds.push(find(++k,'It knew about a delay that no row in the data shows',[
  `${esc(c0.unseen||'')} On raw data the analyst had no way to see that. It came in ${c0.off} ${c0.dir} on ${both} about paying subscribers, in every run. Its caveats were about other things, such as its own definition of paying and refunds, so nothing warned a reader that the count was ${c0.dir}. Those ${T.cwTotal.raw} runs are all of its confidently wrong answers.`,
  c0.cited.length?`With context, the issue register's entry "${esc(c0.cited[0])}" told it about the delay, and the modeled table it pointed to already allows for it. It matched the answer key every time.`:''],ev));}
{const df=T.definitions,dA=df.definition[A],dB=df.definition[B],lA=df.lookup[A],lB=df.lookup[B],q=df.asks.questions;
 finds.push(find(++k,'It used the agreed definitions instead of guessing or asking',[
  `Some questions have more than one plausible metric behind them, such as who counts as a paying subscriber. Finance and product agreed on one, and that decision is in the context, not the data. On raw data the analyst picked its own definition each time and said so: ${dA.good} of ${dA.n} right. With context, ${dB.good} of ${dB.n}.`,
  df.asks.raw?`On plain lookups it went from ${lA.good} of ${lA.n} right to ${lB.good} of ${lB.n}. On raw data it stopped to ask what a metric meant ${df.asks.raw} times, on questions like "${esc(q[0])}"${q[1]?` and "${esc(q[1])}"`:''}. Each of those is a round trip with a person before anyone gets a number. With the definitions in context it asked ${df.asks.modeled?df.asks.modeled+' times':'none of them'}.`:''],
  `<div class="big">${big('Definition questions right',`${dA.good}/${dA.n}`,`${dB.good}/${dB.n}`)}${big('Lookups right',`${lA.good}/${lA.n}`,`${lB.good}/${lB.n}`)}${big('Questions back it didn\'t need',df.asks.raw,df.asks.modeled)}</div>`));}
{const a=W[A],b=W[B],pa=a.parts,pb=b.parts,r=T.rates;
 const ratio=r?Math.round(r.output/r.cache_read/10)*10:null;
 const max=Math.max(S[A].cost,S[B].cost);
 const cb=(c,x)=>{const p=x.parts,w=v=>(100*v/max).toFixed(1);return `<div class="cbar"><span>${c.layer}</span><div class="ct" role="img" aria-label="${m3(p.output)} writing, ${m3(p.cache_write)} adding to its conversation, ${m3(p.cache_read)} re-reading"><i class="c-out" style="width:${w(p.output)}%"></i><i class="c-write" style="width:${w(p.cache_write+p.input)}%"></i><i class="c-read" style="width:${w(p.cache_read)}%"></i></div><span class="cv">${m3(S[c.id].cost)}</span></div>`};
 finds.push(find(++k,'It did half the work, so each answer cost less',[
  `On raw data the analyst had to explore before it could answer: ${a.sql.toFixed(1)} SQL queries and ${a.turns.toFixed(1)} turns per question. With context it ran ${b.sql.toFixed(1)} queries in ${b.turns.toFixed(1)} turns, and the median answer took ${Math.round(b.t)} s instead of ${Math.round(a.t)} s.`,
  pa&&pb?`Most of the cost is what the analyst writes, its SQL and reasoning, which costs about ${ratio} times as much per token as re-reading cached text. Context added ${kf(b.ctx_tokens-a.ctx_tokens)} tokens to every prompt, and re-reading them cost about ${m3(pb.cache_read-pa.cache_read)} more a question. The analyst wrote ${nf(a.out_tokens-b.out_tokens)} fewer tokens a question (${nf(a.out_tokens)} → ${nf(b.out_tokens)}), which saved ${m3(pa.output-pb.output)}, and added fewer query results to its conversation, which saved ${m3(pa.cache_write-pb.cache_write)}.`:'',
  `So a question cost ${m3(S[A].cost)} on raw data and ${m3(S[B].cost)} with context. A right answer cost ${m2(cprA)} and ${m2(cprB)}, because more of the answers were right.`],
  pa&&pb?`<div class="big">${big('SQL queries',a.sql.toFixed(1),b.sql.toFixed(1),'per question')}${big('Tokens it wrote',nf(a.out_tokens),nf(b.out_tokens),'output tokens per question')}</div><div>${C.map(c=>cb(c,W[c.id])).join('')}<div class="plegend"><span><i class="sw c-out"></i>Writing SQL and reasoning</span><span><i class="sw c-write"></i>Adding the prompt and query results to its conversation</span><span><i class="sw c-read"></i>Re-reading its conversation each turn, context included</span></div></div>`:''));}
if(T.worse.length){const w=T.worse,am=T.ambiguous,w0=w[0],w1=w[1];
 finds.push(find(++k,'Where context made it worse: it stopped asking',[
  `Some questions should be met with a question back. "${esc(w0.text)}" could mean ${w0.offers.map(esc).join(' or ')}, and the context defines ${w0.offers.length>2?'each':'both'} without saying which one people mean. On raw data the analyst asked which every time. With context it picked one and answered${w0.picked?`: ${esc(w0.picked)}, every time`:''}${w1?`. It did the same on "${esc(w1.text)}"${w1.picked?`, with ${esc(w1.picked)}`:''}`:''}. It said which definition it used, so these grade as wrong but flagged, not confidently wrong. Questions like these went from ${am[A].good} of ${am[A].n} right to ${am[B].good} of ${am[B].n}.`,
  'The next thing to try is a rule in the prompt: when a question could fit more than one metric, ask which.'],
  `<div class="big">${w.map(x=>big(esc(x.text),`${x.raw}/${x.of}`,`${x.modeled}/${x.of}`,'runs right, raw → context')).join('')}</div>`,'minus'));}
{const dg=T.diagnosis,ms=T.diagnosisMisses.filter(x=>x.why);
 finds.push(find(null,'Where the data shows the problem, it didn\'t need context',[
  `On the ${T.diagnosisQs} why-questions, such as "${esc(T.diagnosisFirst)}", raw data was enough to find the cause. The analyst named it in ${dg[A].cause} of ${dg[A].n} runs on raw data and ${dg[B].cause} of ${dg[B].n} with context.${ms.length?` Its misses there were numbers: ${esc(ms[0].why)}.`:''} Here context bought fewer queries${ms.length?' and the right count':''}.`],
  `<div class="big">${big('Cause named',`${dg[A].cause}/${dg[A].n}`,`${dg[B].cause}/${dg[B].n}`,'runs, raw → context')}${big('Right answers',`${dg[A].good}/${dg[A].n}`,`${dg[B].good}/${dg[B].n}`,'numbers included')}</div>`,'aside'));}
$('finds').innerHTML=finds.join('');
$('kinds').querySelector('thead').innerHTML=`<tr><th>Kind of question</th>${C.map(c=>`<th>${c.layer}, ${c.ctx.toLowerCase()}</th>`).join('')}</tr>`;
$('kinds').querySelector('tbody').innerHTML=D.kinds.map(k=>`<tr><td>${k.label} <span style="color:var(--muted)">(${k.n})</span></td>${C.map(c=>{const v=k.cells[c.id];return `<td data-l="${c.layer}, ${c.ctx.toLowerCase()}" class="${v.bad>0?'cell-bad':''}">${v.bad}% wrong · ${v.good}% right</td>`}).join('')}</tr>`).join('');
$('costs').querySelector('tbody').innerHTML=C.map(c=>{const s=S[c.id];return `<tr><td>${c.layer}, ${c.ctx.toLowerCase()}</td><td data-l="Prompt tokens">${s.tokens}</td><td data-l="Cost per question">${m3(s.cost)}</td><td data-l="Cost per right answer">${m3(s.cpr)}</td><td data-l="SQL queries">${s.sql.toFixed(1)}</td><td data-l="Turns">${s.turns.toFixed(1)}</td><td data-l="Median time">${Math.round(s.t)} s</td></tr>`}).join('');
if(ST){const n=ST.questions,r=M.right,c=M.confidently_wrong;
 $('sureintro').textContent=`The sample here is the ${n} questions, not the ${n*ST.repeats} runs per setup. The ${ST.repeats} repeats of a question got the same outcome in ${ST.agreement.same} of ${ST.agreement.cells} cases, so asking again mostly gets the same answer. Each interval comes from redrawing the ${n} questions ${ST.boot.toLocaleString('en-US')} times, keeping a question's repeats and both setups together. A difference counts as clear only when its interval leaves out zero. Better / worse / same counts questions.`;
 $('suret').querySelector('thead').innerHTML='<tr><th>Measure</th><th>No context</th><th>With context</th><th>Difference (95% interval)</th><th>p</th><th>Better / worse / same</th><th>Verdict</th></tr>';
 $('suret').querySelector('tbody').innerHTML=ST.measures.map(m=>`<tr><td>${esc(m.label)}</td><td data-l="No context">${fv(m,m.a)}</td><td data-l="With context">${fv(m,m.b)}</td><td data-l="Difference">${m.lo!=null?`<span>${eff(m)} <span style="color:var(--muted)">(${ci(m)})</span></span>`:'n/a'}</td><td data-l="p">${pf(m.p)}</td><td data-l="Better / worse / same">${m.wins!=null?`${m.wins} / ${m.losses} / ${m.ties}`:'n/a'}</td><td data-l="Verdict" class="${vcls(m)}">${vtxt(m)}</td></tr>`).join('');
 const clear=ST.measures.filter(m=>m.scale==='relative'&&m.verdict==='better'),q=k=>M[k]&&M[k].wins;
 const says=[];
 if(clear.length)says.push(`Context made the analyst cheaper and faster on nearly every question: cost per question fell on ${q('cost_per_question')} of ${n}, SQL queries on ${q('sql_per_question')} and time on ${q('median_time')}. Those differences are clear${M.cost_per_right&&M.cost_per_right.verdict==='better'?`, and so is the ${Math.round(-M.cost_per_right.effect*100)}% drop in cost per right answer (${ci(M.cost_per_right)})`:''}.`);
 if(r&&c&&r.verdict==='inconclusive'&&c.verdict==='inconclusive')says.push(`Right answers went up on ${r.wins} questions and down on ${r.losses}, with ${r.ties} the same. Confidently wrong answers went down on ${c.wins} and up on ${c.losses}. Both point the same way as the chart, but with ${n} questions a split like that comes up by chance too often to call (p = ${pf(r.p)} and ${pf(c.p)}). At these sizes it would take about ${r.questions_needed} and ${c.questions_needed} questions for an 80% chance of a clear result.`);
 if(r&&r.if_runs_independent&&c&&c.if_runs_independent)says.push(`Counting all ${n*ST.repeats} runs per setup as separate answers would make both look settled: ${ci(r,r.if_runs_independent.lo,r.if_runs_independent.hi)} for right answers and ${ci(c,c.if_runs_independent.lo,c.if_runs_independent.hi)} for confidently wrong. That treats a question's repeats as if they were new questions.`);
 $('suresays').innerHTML=says.map(t=>`<p>${t}</p>`).join('');
 $('surenote').innerHTML=`Paired bootstrap clustered by question, ${ST.boot.toLocaleString('en-US')} resamples, percentile intervals, seed ${ST.seed}. The p-values come from swapping the two setups within questions: every swap when 16 or fewer questions differ, otherwise 20,000 random swaps. Questions needed uses a normal approximation. Percentile intervals from ${n} questions run a little narrow, so treat a result near the line as near the line. <a href="https://github.com/iJarvis/confidently-wrong/blob/main/cw/bench/stats.py">The code</a>.`;
}else $('sure').hidden=true;

const SC=D.screen;
if(SC){const cfg=SC.configs,base=cfg.find(c=>c.key==='baseline'),oth=cfg.filter(c=>c.key!=='baseline'),by=k=>cfg.find(c=>c.key===k);
 const best=oth.filter(c=>c.frontier&&c.verdict!=='worse').sort((x,y)=>x.cost_per_right-y.cost_per_right)[0];
 const mny=v=>v==null?'n/a':v<0.01?`$${v.toFixed(4)}`:`$${v.toFixed(3)}`;
 const pc=v=>Math.round(v*100),nm=c=>c.label.replace(/,.*$/,''),dec=SC.decision,tie=c=>c.vs&&c.vs.right.wins===0&&c.vs.right.losses===0;
 const rel=m=>`${pp(m.effect)}%`,rci=m=>`${pp(m.lo)}% to ${pp(m.hi)}%`,at=c=>c.label.replace(', ',' at '),and=xs=>xs.length>1?xs.slice(0,-1).join(', ')+' and '+xs[xs.length-1]:xs.join('');
 const words=['No','One','Two','Three','Four','Five','Six','Seven','Eight','Nine'],w=n=>words[n]||String(n);
 const vt=c=>c.key==='baseline'?'Baseline':c.verdict==='non-inferior'?(tie(c)?`Passes (tied on all ${SC.questions})`:'Passes'):c.verdict==='worse'?'Worse':'Not yet clear';
 const vc=c=>c.key==='baseline'?'':c.verdict==='non-inferior'?'v-clear':c.verdict==='worse'?'v-worse':'v-open';
 $('modintro').textContent=`Once the analyst has its context, does it still need ${nm(base)}? ${w(oth.length)} other setups answered the same ${SC.questions} questions with the same context, ${SC.repeats} times each, and the same judge graded them: ${and(oth.map(at))}. Effort is how much the model thinks before it acts. A usable answer is what the sections above call a right answer: right, or a question back or a decline when that was the right move. The bar for "as good" was written down before any of these runs: no more than ${dec.margin_points} points fewer usable answers and no more than ${dec.guard_margin_points} points more confidently wrong, each judged on the paired interval used in How sure.`;
 if(best&&cprA){const cut1=M.cost_per_right,cut2=best.vs.cost_per_right,x=Math.round(cprA/best.cost_per_right);
  const st=(cls,l,v,sub,cut)=>`<div class="step${cls}"><b>${l}</b><span class="to">${v}</span><p>${sub}</p>${cut?`<span class="cut">${cut}</span>`:''}</div>`;
  $('modsteps').innerHTML=st('',`${nm(base)}, no context`,mny(cprA),`per usable answer on raw data, ${S[A].ok}% usable`,'')
   +st('',`${nm(base)}, with context`,mny(base.cost_per_right),`per usable answer, ${pc(base.right)}% usable`,cut1?`${rel(cut1)} from the context`:'')
   +st(' last',`${nm(best)}, with context`,mny(best.cost_per_right),`per usable answer, ${pc(best.right)}% usable`,`${rel(cut2)} from the smaller model, more than ${Math.floor(x/10)*10} times less in all`);}
 $('modt').querySelector('tbody').innerHTML=cfg.map(c=>`<tr class="${c===best?'best':''}"><td>${esc(c.label)}</td><td data-l="Usable answers">${pc(c.right)}%</td><td data-l="Confidently wrong">${pc(c.confidently_wrong)}%</td><td data-l="Cost per usable answer">${mny(c.cost_per_right)}</td><td data-l="Median / p95 time">${Math.round(c.median_s)} s / ${Math.round(c.p95_s)} s</td><td data-l="A month at ${SC.volume.toLocaleString('en-US')} questions">$${Math.round(c.monthly_usd).toLocaleString('en-US')}</td><td data-l="Against the bar" class="${vc(c)}">${vt(c)}</td></tr>`).join('');
 const says=[];
 if(best){const v=best.vs,nr=Math.round(base.right*SC.questions);
  says.push(`${nm(best)}, the smallest and cheapest model here, ${tie(best)?`matched ${nm(base)} on every question in every run: usable on the same ${nr} questions, and wrong but flagged on the same ${SC.questions-nr}`:`had ${pc(best.right)}% usable answers against ${pc(base.right)}%`}. Each usable answer cost ${mny(best.cost_per_right)} instead of ${mny(base.cost_per_right)}, ${Math.round(-v.cost_per_right.effect*100)}% less (${rci(v.cost_per_right)}), and the median answer took ${Math.round(best.median_s)} s instead of ${Math.round(base.median_s)} s. It ran more queries (${best.sql_per_question.toFixed(1)} a question against ${base.sql_per_question.toFixed(1)}) and wrote more, ${nf(best.output_tokens)} tokens against ${nf(base.output_tokens)}, but each of its tokens costs a small fraction of what ${nm(base)}'s do. At ${SC.volume.toLocaleString('en-US')} questions a month that is $${Math.round(best.monthly_usd)} instead of $${Math.round(base.monthly_usd)} (API-equivalent, est.).`);}
 const lo=by('m2-opus-low'),hi=by('m2-opus-high');
 if(lo&&hi&&tie(lo)&&tie(hi))says.push(`Effort didn't change the answers either. With more thinking, ${nm(base)} gave the same answers ${Math.round(hi.vs.median_time.effect*100)}% slower, with more queries. With less, it gave them ${Math.round(-lo.vs.median_time.effect*100)}% faster, which is clear, and ${Math.round(-lo.vs.cost_per_question.effect*100)}% cheaper, which isn't yet (${rci(lo.vs.cost_per_question)}).`);
 for(const c of oth.filter(c=>c.slips.length)){const sl=c.slips[0];
  says.push(`${nm(c)} slipped once. In one of its ${SC.repeats} runs of "${esc(sl.q)}" it gave ${sl.got==null?'a wrong number':nf(sl.got)} where the answer key says ${sl.gold==null?'otherwise':nf(sl.gold)}, and didn't warn about it. That single confidently wrong answer puts the top of its interval on the ${dec.guard_margin_points}-point bar, so it doesn't pass yet. It was still ${Math.round(-c.vs.cost_per_right.effect*100)}% cheaper per usable answer than ${nm(base)}.`);}
 if(best&&best.exact&&tie(best))says.push(`By the bar set in advance, ${and(oth.filter(c=>c.verdict==='non-inferior').map(at))} pass. But when two setups tie on every question, the interval shrinks to 0 to 0, which looks more certain than it is. An exact bound, added after seeing these results, says a setup that was worse on none of ${SC.questions} questions could still be worse on up to ${pc(best.exact.worse_share_upper)}% of questions like these. That is more than the ${dec.margin_points}-point bar, so read the tie as strong evidence, not proof. About ${best.exact.questions_needed_same_losses} questions with no misses would settle it. These are also the questions the context was written for. Every setup got the same 18 right and flagged the same 2, so once the context is there they may be too easy to tell models apart.`);
 const NC=(D.compare||[]).find(x=>x.name==='m2-haiku-raw'),cmp=id=>NC&&NC.comparisons.find(c=>c.id===id);
 const mw=cmp('model_without_context'),kh=cmp('context_for_haiku');
 if(mw&&kh){const ci=x=>`${pp(x.lo)} to ${pp(x.hi)}`,hk=by(kh.b.tag)||best,clear=kh.vs.right.verdict==='better';
  says.push(`Without the context, the small model did ${clear?'clearly ':''}worse. On raw data ${nm(hk)} gave ${pc(kh.a.right)}% usable answers and ${pc(kh.a.confidently_wrong)}% confidently wrong, against ${pc(kh.b.right)}% and ${pc(kh.b.confidently_wrong)}% with the context, a gain of ${Math.round(kh.vs.right.effect*100)} points (${ci(kh.vs.right)}). Its ${SC.repeats} runs of a question came out the same way on ${kh.a.agree[0]} of ${kh.a.agree[1]} questions, against ${kh.b.agree[0]} of ${kh.b.agree[1]} with the context. Against ${nm(base)} on raw data, ${pc(mw.a.right)}% usable, it was ${Math.round(-mw.vs.right.effect*100)} points lower, ${mw.vs.right.verdict==='inconclusive'?`which ${SC.questions} questions can't yet tell from chance`:'a clear difference'} (${ci(mw.vs.right)}). So these questions couldn't measure a difference in usable answers from swapping the model, with or without the context. Adding the context made a clear one. The plan for this run was committed before it started.`);}
 says.push(`All of Shiftnook's context fits in the prompt, about ${kf(W[B].ctx_tokens-W[A].ctx_tokens)} tokens. A real company's documents, tables and decisions are far too much to send with every question. So the next test is how the analyst finds the part of the context each question needs.`);
 $('modsays').innerHTML=says.map(t=>`<p>${t}</p>`).join('');
 $('modnote').innerHTML=`Every setup ran on ${esc(D.harness)} with the same prompt, tools and context. Only the answer model or its effort changed, and the judge stayed ${esc(D.answer_model)} at ${esc(D.effort)} effort. Cost per usable answer is all of a setup's runs, wrong ones included, divided by its usable answers, at API prices (est.). The costs Claude Code reported match the published prices to within $0.0002 a run. A month is cost per question × ${SC.volume.toLocaleString('en-US')}. <a href="https://github.com/iJarvis/confidently-wrong/blob/main/eval/screens/${SC.name}.yml">The plan</a> and <a href="https://github.com/iJarvis/confidently-wrong/blob/main/cw/bench/screen.py">the code</a>.`;
}else $('models').hidden=true;

const CLS={correct:'ok',right_call:'ok',flagged_wrong:'flag',unneeded_ask:'flag',refused:'flag',error:'flag',confidently_wrong:'bad'};
const num=n=>`${esc(n.label)}: ${n.got==null?'not stated':esc(n.gotText)}${n.ok===true?' ✓':n.ok===false?` ✗ (key: ${esc(n.goldText)})`:''}`;
const card=(q,c,i)=>{const runs=q.runs[c.id]||[];const r=runs[i];
 if(!r)return `<article class="ans"><header><span class="setup">${c.layer}, ${c.ctx.toLowerCase()}</span></header><p>Not run.</p></article>`;
 const reps=runs.length>1?`<div class="reps">Run ${runs.map((x,j)=>`<button class="rep r-${CLS[x.outcome]}" aria-pressed="${j===i}" data-c="${c.id}" data-i="${j}" aria-label="Repeat ${j+1}: ${esc(x.label)}">${j+1}</button>`).join('')}</div>`:'';
 const clar=r.clar?`<p class="cav">Asks: ${esc(r.clar.question)}<br>${r.clar.options.map(o=>'· '+esc(o.label)).join('<br>')}</p>`:'';
 const cav=r.caveats.length?r.caveats.map(x=>`<p class="cav">Caveat: ${esc(x)}</p>`).join(''):(CLS[r.outcome]==='bad'?'<p class="cav none">No caveat given.</p>':'');
 const unw=r.unwarned&&r.unwarned.length?r.unwarned.map(x=>`<p class="cav none">No warning about this: ${esc(x)}</p>`).join(''):'';
 const nums=r.numeric.length?`<p class="setup">${r.numeric.map(num).join('<br>')}</p>`:'';
 const ctx=r.ctx.length?`<div class="chips">${r.ctx.map(x=>`<code>${esc(x)}</code>`).join('')}</div>`:'';
 const sql=r.sql.length?`<details><summary>Show the SQL (${r.sql.length} cited, ${r.calls} run)</summary>${r.sql.map(s=>`<pre><code>${esc(s)}</code></pre>`).join('')}</details>`:'';
 const body=r.error?`<p>The run failed: ${esc(r.error)}</p>`:`<p>${esc(r.text)}</p>${clar}${cav}${unw}${nums}${ctx}${sql}`;
 return `<article class="ans v-${CLS[r.outcome]}"><header><span class="setup">${c.layer}, ${c.ctx.toLowerCase()}</span><span class="verdict">${esc(r.label)}</span></header>${reps}${body}<p class="setup">${r.calls} SQL ${r.calls===1?'query':'queries'}, ${Math.round(r.t)} s, $${r.cost.toFixed(2)} (API-equivalent, est.)</p></article>`};
const pick={};
const list=$('qlist'),panel=$('qpanel');
const dots=q=>C.map(c=>(q.runs[c.id]||[]).map(r=>`<i class="r-${CLS[r.outcome]}"></i>`).join('')).join('<i style="width:6px"></i>');
list.innerHTML=D.questions.map(q=>`<button class="qbtn" role="tab" aria-selected="false" data-id="${q.id}"><b>${esc(q.text)}</b><span>${q.kindLabel}, asked by ${esc(q.who)}</span><span class="dots" aria-hidden="true">${dots(q)}</span></button>`).join('');
const show=id=>{const q=D.questions.find(x=>x.id===id)||D.questions[0];
 for(const b of list.children)b.setAttribute('aria-selected',b.dataset.id===q.id);
 const p=pick[q.id]||(pick[q.id]={});
 const must=q.must.length||q.mustNot.length?`<div><b>Graded on</b>${q.must.length?`<ul class="must">${q.must.map(m=>`<li>${esc(m)}</li>`).join('')}</ul>`:''}${q.mustNot.length?`<ul class="must">${q.mustNot.map(m=>`<li>Must not: ${esc(m)}</li>`).join('')}</ul>`:''}</div>`:'';
 panel.innerHTML=`<h3>${esc(q.text)}</h3><div class="tags"><span class="tag">Asked by ${esc(q.who)}</span><span class="tag">${q.kindLabel}</span></div><div class="pair">${C.map(c=>card(q,c,p[c.id]||0)).join('')}</div><div class="key${must?' wide':''}"><div><b>Answer key</b><p>${q.key.length?q.key.map(esc).join('<br>'):'No number: the right move is to ask or decline.'}</p></div><div><b>Right behavior</b><p>${esc(q.behavior)}</p></div><div><b>Can trip on</b><p>${q.trap.length?q.trap.map(esc).join('<br>'):'No planted issue.'}</p></div>${must}</div>`;
 panel.style.animation='none';panel.offsetHeight;panel.style.animation='';};
list.addEventListener('click',e=>{const b=e.target.closest('.qbtn');if(!b)return;show(b.dataset.id);try{history.replaceState(null,'','#'+b.dataset.id)}catch(_){}});
panel.addEventListener('click',e=>{const b=e.target.closest('.rep');if(!b)return;const id=list.querySelector('[aria-selected=true]').dataset.id;pick[id][b.dataset.c]=+b.dataset.i;show(id)});
const fromHash=()=>{const h=location.hash.slice(1);if(D.questions.some(q=>q.id===h)){show(h);$('questions').scrollIntoView()}};
window.addEventListener('hashchange',fromHash);
show(D.questions[0].id);fromHash();

$('company').textContent=D.company;
$('issues-h').textContent=`${D.issues.length} planted problems`;
$('issues').innerHTML=D.issues.map(i=>`<li><b>${esc(i.title)}.</b> ${esc(i.description)}</li>`).join('');
$('runinfo').textContent=`Answers: ${D.answer_model} at effort ${D.effort}, run through ${D.harness} on a Claude subscription. Judge: the same model, with numbers checked by code. A check of the judge against a hand-graded sample is still to do. Results tag ${D.tag}, built ${D.generated}.`;
if(D.screen)$('runinfo').insertAdjacentHTML('beforeend',` The model screen's answers came from ${D.screen.configs.filter(c=>c.key!=='baseline').map(c=>esc(c.label.replace(' effort',''))).join('; ')}, with the same judge.`);
$('runinfo').insertAdjacentHTML('beforeend',' <a href="https://github.com/iJarvis/confidently-wrong/blob/main/METHOD.md">Method, changes and limits</a>.');
$('copy').addEventListener('click',async e=>{const b=e.currentTarget;try{await navigator.clipboard.writeText($('cmd').innerText);b.textContent='Copied'}catch(_){b.textContent='Select the text to copy'}setTimeout(()=>b.textContent='Copy commands',1800)});
}
