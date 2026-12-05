'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'..');
const Core=require('../assets/core.js');
for(const value of [0,1,2,undefined,null,-1,NaN,Infinity,2.5,'3',true,{},Number.MAX_SAFE_INTEGER+1]){
 test('hide non-public count '+String(value),()=>assert.equal(Core.publicMetricNumber(value),null));
}
for(const value of [3,4,25,1234]){
 test('publish actual count '+value,()=>assert.equal(Core.publicMetricNumber(value),value));
}
test('weekly sharing points to the selected reading',()=>{
 const url=Core.publicURL({site_url:'https://brief.example.test'},{
  path:'week-from-above/2026-w42/index.html',anchor:'research-compass'
 });
 assert.equal(url,'https://brief.example.test/week-from-above/2026-w42/#research-compass');
});
function makeRow(key){
 const viewMetric=key.startsWith('weekly:')?'views':'page_views';
 const names=[viewMetric,'likes','dislikes','comments','shares','saves','reads'];
 const nodes=names.map(metric=>({dataset:{metric},textContent:'',parentElement:{hidden:true}}));
 return {dataset:{publicMetrics:key},hidden:true,nodes,querySelectorAll:()=>nodes};
}
function engagementHarness(key='event:00000000-0000-0000-0000-000000000000'){
 const row=makeRow(key),handlers={},intervals=[];
 let result={},fail=false,calls=[];
 const window={BriefCore:Core,BriefAnalytics:{allowed:()=>false},BriefCommunity:{enabled:true,
 metrics:async keys=>{calls.push(keys);if(fail)throw new Error('unavailable');return result;},rpc:()=>{throw new Error('No engagement writes in display tests');}},
 addEventListener:(n,f)=>(handlers[n]||=[]).push(f),dispatchEvent:e=>(handlers[e.type]||[]).forEach(f=>f(e))};
 const document={hidden:false,body:{dataset:{}},querySelectorAll:()=>[row],addEventListener:()=>{}};
 const context={window,document,Intl,Number,Set,Date,crypto:{randomUUID:()=>key},setInterval:f=>intervals.push(f),
 CustomEvent:function(type,options){this.type=type;this.detail=options.detail;}};
 vm.runInNewContext(fs.readFileSync(path.join(root,'assets/engagement.js'),'utf8'),context);
 return {key,row,window,handlers,calls,set:value=>{result=value;},fail:()=>{fail=true;},tick:()=>new Promise(r=>setImmediate(r))};
}
test('each statistic is independently hidden; no empty strip or info link',async()=>{
 const h=engagementHarness();await h.tick();
 h.window.dispatchEvent({type:'brief-metrics',detail:{[h.key]:{views:2,page_views:20,likes:2,dislikes:6,comments:0,shares:3,saves:6,reads:2}}});
 assert.equal(h.row.hidden,false);
 assert.deepEqual(h.row.nodes.map(n=>!n.parentElement.hidden),[true,false,true,false,false,true,false]);
 assert.deepEqual(h.row.nodes.map(n=>n.textContent),['20','','6','','','6','']);
 h.window.dispatchEvent({type:'brief-metrics',detail:{[h.key]:{views:30,page_views:2,shares:2}}});
 assert.equal(h.row.hidden,true);
 assert.ok(h.row.nodes.every(n=>n.textContent===''&&n.parentElement.hidden));
});
test('polling announces updated metrics to both display renderers',async()=>{
 const h=engagementHarness();await h.tick();h.set({[h.key]:{page_views:3}});
 await h.window.BriefEngagement.refresh();assert.equal(h.row.nodes[0].textContent,'3');
 assert.equal(h.row.hidden,false);
});
test('weekly readings use the same public count baseline',async()=>{
 const h=engagementHarness('weekly:2026-W42:markets');await h.tick();
 h.window.dispatchEvent({type:'brief-metrics',detail:{[h.key]:{views:2,page_views:12,likes:6}}});
 assert.equal(h.row.nodes[0].parentElement.hidden,true);
 assert.equal(h.row.nodes[1].textContent,'6');
 assert.equal(h.row.hidden,false);
});
test('unavailable metrics do not fabricate zero counts',async()=>{
 const h=engagementHarness();await h.tick();h.fail();await h.window.BriefEngagement.refresh();
 assert.equal(h.row.hidden,true);assert.ok(h.row.nodes.every(n=>n.textContent===''));
});
test('display does not mutate stored values or start a measurement',async()=>{
 const h=engagementHarness();await h.tick();const m=Object.freeze({views:2,likes:3});
 h.window.dispatchEvent({type:'brief-metrics',detail:Object.freeze({[h.key]:m})});
 assert.equal(m.views,2);assert.equal(m.likes,3);
});
const app=fs.readFileSync(path.join(root,'assets/app.js'),'utf8');
function badgeHarness(m){
 const key='test',read={dataset:{readCount:key},textContent:'',hidden:true},like={dataset:{likeCount:key}},comment={dataset:{commentCount:key}};
 const buttons=[{dataset:{key},setAttribute:()=>{}}];
 const document={querySelectorAll:s=>s==='[data-read-count]'?[read]:s==='[data-like-count]'?[like]:s==='[data-comment-count]'?[comment]:s==='[data-dislike-count]'?[]:buttons};
 const context={document,Core,metrics:{[key]:m},isSaved:()=>false,deviceLikes:()=>new Set(),deviceDislikes:()=>new Set()};
 const line=app.split('\n').find(s=>s.startsWith(' function refreshButtons(){'));
 assert.ok(line);vm.runInNewContext(line+';refreshButtons();',context);return {read,like,comment};
}
test('Like, Discuss and duplicate read labels share the threshold',()=>{
 const low=badgeHarness({reads:2,likes:1,comments:0});
 assert.ok(Object.values(low).every(n=>n.hidden&&n.textContent===''));
 const high=badgeHarness({reads:3,likes:6,comments:5});
 assert.equal(high.read.textContent,'3 reads this week');assert.equal(high.like.textContent,'6');assert.equal(high.comment.textContent,'5');
 assert.ok(Object.values(high).every(n=>!n.hidden));
});
test('public comments and popularity also use the same threshold',()=>{
 assert.ok(app.includes('Core.publicMetricNumber(rows.length)!==null'));
 assert.ok(app.includes('Core.mostViewed(feedItems,metrics)'));
 assert.ok(app.includes("window.addEventListener('brief-metrics',"));
});
test('shared template hides initial placeholders without hiding action buttons',()=>{
 const t=fs.readFileSync(path.join(root,'templates/components.html'),'utf8');
 assert.match(t,/data-public-metrics="\{\{ item.key \}\}"[^>]+hidden>/);
 assert.equal((t.match(/<span hidden><strong data-metric=/g)||[]).length,8);
 assert.match(t,/data-like-count="\{\{ item.key \}\}" hidden/);
 assert.match(t,/data-comment-count="\{\{ item.key \}\}" hidden/);
 for(const action of ['like','dislike','share','save'])assert.match(t,new RegExp('<button[^>]+data-action="'+action+'"'));
 assert.match(t,/data-metric="page_views"><\/strong> <svg class="view-icon" aria-hidden="true"[\s\S]*?<span class="sr-only"> page views<\/span>/);
 assert.match(t,/data-metric="views"><\/strong> <svg class="view-icon" aria-hidden="true"[\s\S]*?<span class="sr-only"> reading views/);
 assert.ok(t.includes('Discuss'));assert.ok(!t.includes('>—</strong>'));
});

test('engagement counts appear only above five',()=>{for(const field of ['likes','dislikes','shares','saves']){assert.equal(Core.publicCount(5,field),null);assert.equal(Core.publicCount(6,field),6);}assert.equal(Core.publicCount(3,'page_views'),3);});

test('dislike uses a monochrome outline icon',()=>{
 const t=fs.readFileSync(path.join(root,'templates/components.html'),'utf8');
 assert.match(t,/<svg class="dislike-icon" aria-hidden="true"[^>]+stroke="currentColor"/);
 assert.ok(!t.includes('👎'));
});


test('home ranking uses 30-day page views and survives partial metric refreshes',()=>{
 const list={children:[],replaceChildren(){this.children=[]},appendChild(n){this.children.push(n)}};
 const empty={hidden:false};
 const feedItems=[{key:'a',headline:'Alpha',path:'a/',date:'2026-12-01'},{key:'b',headline:'Beta',path:'b/',date:'2026-12-02'},{key:'c',headline:'Gamma',path:'c/',date:'2026-12-03'}];
 const nodes={'popular-list':list,'popular-empty':empty};let handler;
 const context={Core,feedItems,metrics:{},byId:id=>nodes[id],rootURL:'https://brief.example/',URL,Intl,
  el:(tag,text,cls)=>({tag,textContent:text,className:cls,children:[],append(...xs){this.children.push(...xs)},setAttribute(name,value){this[name]=value}}),
  refreshButtons:()=>{},pagePopular:()=>{},window:{addEventListener:(name,fn)=>{if(name==='brief-metrics')handler=fn}}};
 const viewCount=app.split('\n').find(line=>line.startsWith(' function viewCount('));
 const popular=app.split('\n').find(line=>line.startsWith(' function popular(){'));
 const listener=app.split('\n').find(line=>line.startsWith(" window.addEventListener('brief-metrics',"));
 vm.runInNewContext(viewCount+'\n'+popular+'\n'+listener,context);
 handler({detail:{a:{page_views:9},b:{page_views:15},c:{page_views:2}}});
 assert.deepEqual(list.children.map(n=>n.children[0].textContent),['Beta','Alpha']);
 assert.equal(list.children[0].children[1].textContent,'15 ');assert.equal(list.children[0].children[1].children[0]['aria-hidden'],'true');assert.match(list.children[0].children[1].children[0].innerHTML,/class="view-icon"/);assert.equal(empty.hidden,true);
 handler({detail:{a:{page_views:10}}});
 assert.deepEqual(list.children.map(n=>n.children[0].textContent),['Beta','Alpha']);
 handler({detail:{a:{page_views:1},b:{page_views:1}}});
 assert.equal(list.children.length,0);assert.equal(empty.hidden,false);
});


test('government ranking uses government stories and their page-view totals',()=>{
 const list={children:[],replaceChildren(){this.children=[]},appendChild(n){this.children.push(n)}};
 const empty={hidden:false};
 const stories=[{key:'gov1',headline:'First',path:'first/',date:'2026-12-01'},{key:'gov2',headline:'Second',path:'second/',date:'2026-12-02'}];
 const index=new Map(stories.map(item=>[item.key,item]));
 const context={page:'governments',Core,index,feedItems:[{key:'news',headline:'Unrelated',path:'news/'}],metrics:{gov1:{page_views:4},gov2:{page_views:9},news:{page_views:99}},
  document:{querySelectorAll:()=>[{dataset:{key:'gov1'}},{dataset:{key:'gov2'}}]},byId:id=>id==='governments-popular-list'?list:empty,rootURL:'https://brief.example/',URL,Intl,
  el:(tag,text,cls)=>({tag,textContent:text,className:cls,children:[],append(...xs){this.children.push(...xs)},setAttribute(name,value){this[name]=value}})};
 const renderer=app.split('\n').find(line=>line.startsWith(' function pagePopular(){'));
 const viewCount=app.split('\n').find(line=>line.startsWith(' function viewCount('));
 vm.runInNewContext(viewCount+'\n'+renderer+'\npagePopular();',context);
 assert.deepEqual(list.children.map(n=>n.children[0].textContent),['Second','First']);
 assert.equal(list.children[0].children[1].textContent,'9 ');assert.equal(list.children[0].children[1].children[1].textContent,' views');assert.equal(empty.hidden,true);
});
