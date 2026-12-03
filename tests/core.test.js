const {test}=require('node:test');const assert=require('node:assert/strict');const C=require('../assets/core.js');
const items=[{key:'a',headline:'AI in school',publisher:'Journal',deck:'Learning',markets:['CA','FR'],topic:'work',human_direction:'mixed',date:'2026-09-01'},{key:'b',headline:'Satellite research',publisher:'PNAS',deck:'Methane',markets:['US'],topic:'research',human_direction:'gain',date:'2026-09-02'}];
test('filters combine actual markets, topic and search',()=>{assert.deepEqual(C.filterItems(items,{market:'FR',search:'school',topic:'work',direction:'mixed'}).map(x=>x.key),['a']);assert.equal(C.filterItems(items,{market:'GB'}).length,0);});
test('default current edition retains all 85 records and excludes 66 older articles',()=>{const current=Array.from({length:85},(_,i)=>({...items[0],key:'current-'+i,edition:'2026-W47'})),earlier=Array.from({length:66},(_,i)=>({...items[1],key:'earlier-'+i,edition:'2026-W46'})),rows=[...earlier,...current];assert.deepEqual(C.filterItems(rows,{edition:'current',currentEdition:'2026-W47'}).map(x=>x.key),current.map(x=>x.key));assert.equal(C.filterItems(rows,{edition:'earlier',currentEdition:'2026-W47'}).length,66);assert.equal(C.filterItems(rows,{edition:'all',currentEdition:'2026-W47'}).length,151);});
test('most read is derived from measured counts; ties keep latest',()=>{assert.equal(C.sortItems(items,'reads',{a:{reads:10},b:{reads:2}})[0].key,'a');assert.equal(C.sortItems(items,'reads',{})[0].key,'b');});
test('qualified reading requires consent, time and progress',()=>{assert.equal(C.qualifiedRead(20,.5,true),true);assert.equal(C.qualifiedRead(20,.5,false),false);assert.equal(C.qualifiedRead(19,1,true),false);assert.equal(C.qualifiedRead(99,.49,true),false);});
test('share URLs encode title and canonical destination',()=>{const links=C.shareLinks('https://example.test/story/a/?x=1&y=2','AI & people');assert.match(links.whatsapp,/https%3A%2F%2Fexample/);assert.match(links.linkedin,/linkedin/);assert.match(links.email,/mailto:/);});
test('public URL does not share a local filesystem path',()=>{assert.equal(C.publicURL({},{path:'story/a/index.html'},'file:///preview/'),null);});
test('daily order and newest reporting remain independent',()=>{const rows=items.map((x,i)=>({...x,daily_rank:i}));assert.deepEqual(C.sortItems(rows,'daily',{}).map(x=>x.key),['a','b']);assert.deepEqual(C.sortItems(rows,'latest',{}).map(x=>x.key),['b','a']);assert.deepEqual(rows.map(x=>x.date),['2026-09-01','2026-09-02']);});
test('cultural search includes the creator and cultural origin',()=>{const rows=[{...items[0],creator:'Kakuzō Okakura',creator_origin:'Japanese'}];assert.equal(C.filterItems(rows,{search:'Japanese'}).length,1);assert.equal(C.filterItems(rows,{search:'Okakura'}).length,1);});

test('culture ranking orders measured page views and hides low or missing counts',()=>{
 const items=[{key:'a',date:'2026-12-01'},{key:'b',date:'2026-12-02'},{key:'c',date:'2026-12-03'},{key:'d',date:'2026-12-04'}];
 const metrics={a:{page_views:9},b:{page_views:12},c:{page_views:2},d:{}};
 assert.deepEqual(C.mostViewed(items,metrics).map(x=>x.key),['b','a']);
 assert.deepEqual(C.mostViewed(items,metrics,1).map(x=>x.key),['b']);
});

test('headline rotation follows Amsterdam local time, including midnight and daylight saving',()=>{
 const p=iso=>C.rotationPosition('2026-11-30','Europe/Amsterdam',new Date(iso));
 assert.deepEqual(p('2026-12-03T03:59:59Z'),{day:'2026-12-03',daySlot:3,featureSlot:0});
 assert.equal(p('2026-12-03T04:00:00Z').featureSlot,1);
 assert.equal(p('2026-12-03T09:00:00Z').featureSlot,2);
 assert.equal(p('2026-12-03T14:00:00Z').featureSlot,3);
 assert.equal(p('2026-12-03T19:00:00Z').featureSlot,4);
 assert.deepEqual(p('2026-12-03T23:00:00Z'),{day:'2026-12-04',daySlot:4,featureSlot:0});
 assert.equal(p('2026-07-01T03:00:00Z').featureSlot,1);
});

test('opening news updates across the five daily selections without replacing focused links',()=>{
 const fs=require('node:fs'),vm=require('node:vm');
 const source=fs.readFileSync('assets/app.js','utf8');
 const section=source.slice(source.indexOf(" const planNode=byId('daily-rotation');"),source.indexOf(' function renderFeed'));
 assert.ok(section.includes('setInterval(updateOpening,60000)'));
 let position={day:'2026-12-03',daySlot:0,featureSlot:0},timer;
 const items=Array.from({length:15},(_,i)=>({key:'s'+i,headline:'Story '+i,path:'story/'+i+'/',deck:'Deck '+i,publisher:'Publisher',display_date:'1 Dec 2026',topic_label:'News',reading_minutes:1,market_label:'UK'}));
 const rotations=Array.from({length:5},(_,i)=>({lead:'s'+i*3,highlights:['s'+(i*3+1),'s'+(i*3+2)]}));
 const plan={anchor:'2026-11-30',timezone:'Europe/Amsterdam',layouts:[{order:items.map(x=>x.key),feature_rotations:rotations}]};
 const link=()=>({href:'',textContent:'',children:{span:{},h2:{}},querySelector(t){return this.children[t]},append(){}});
 const leadLink=link(),readLink=link(),leadText={},leadSource={},labels=[{},{},{}],headlineLinks=[link(),link()];
 const box={querySelectorAll:s=>s==='h1 a,.read-link'?[leadLink,readLink]:labels,querySelector:s=>s==='h1 a'?leadLink:s===':scope > p'?leadText:leadSource};
 const highlights={querySelectorAll:()=>headlineLinks,appendChild(){}};
 const ctx={Core:{rotationPosition:()=>position},byId:()=>({textContent:JSON.stringify(plan)}),index:new Map(items.map(x=>[x.key,x])),feedItems:items,document:{querySelector:s=>s==='[data-reading-date]'?{}:s==='.lead-story'?box:highlights,addEventListener(){}},rootURL:'https://brief.example/',URL,Date,Intl,setInterval:fn=>{timer=fn},renderFeed(){},el:link};
 vm.runInNewContext(section,ctx);
 for(let i=0;i<5;i++){position={...position,featureSlot:i};timer();assert.equal(leadLink.textContent,'Story '+i*3);assert.equal(headlineLinks[0].children.h2.textContent,'Story '+(i*3+1));assert.equal(headlineLinks[1].children.h2.textContent,'Story '+(i*3+2));assert.equal(leadSource.textContent,'Publisher · Reported 1 Dec 2026');}
});
