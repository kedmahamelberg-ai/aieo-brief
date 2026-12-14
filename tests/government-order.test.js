const test = require('node:test');
const assert = require('node:assert/strict');
const order = require('../assets/government-order.js');
test('Weekly overview includes the entire current week and preserves publication dates', () => {
  const items = [{key:'old',date:'2026-11-08'},{key:'monday',date:'2026-11-09'},{key:'today',date:'2026-11-13'},{key:'future',date:'2026-11-14'}];
  const result = order.week(items,'2026-11-13');
  assert.equal(result.current,true);
  assert.deepEqual(result.items.map(x=>x.key),['monday','today']);
  assert.equal(items[1].date,'2026-11-09');
});
test('A quiet new week retains the latest available week without relabelling it current', () => {
  const result = order.week([{key:'a',date:'2026-11-13'},{key:'b',date:'2026-11-06'}],'2026-11-16');
  assert.equal(result.current,false);
  assert.deepEqual(result.items.map(x=>x.key),['a']);
});
test('A new entrance changes repeated order without dropping or duplicating stories', () => {
  const items = [{key:'a'},{key:'b'},{key:'c'}];
  const result = order.shuffle(items,['a','b','c'],()=>.999);
  assert.notDeepEqual(result.map(x=>x.key),['a','b','c']);
  assert.deepEqual(result.map(x=>x.key).sort(),['a','b','c']);
  assert.deepEqual(items.map(x=>x.key),['a','b','c']);
});
test('Empty and single-story weeks remain valid', () => {
  assert.deepEqual(order.week([],'2026-11-13').items,[]);
  assert.deepEqual(order.shuffle([{key:'a'}],['a']),[{key:'a'}]);
});

const fs = require('node:fs');
const vm = require('node:vm');
function overview(rows, search = '?view=day', now = '2026-11-16T12:00:00Z') {
  const makeNode = () => ({children:[],hidden:false,dataset:{},events:{},
    append(...nodes) {this.children.push(...nodes);},
    setAttribute(name,value) {this[name]=value;},
    addEventListener(name,handler) {this.events[name]=handler;}});
  const cards = rows.map(row => {
    const card = makeNode(); card.dataset = {...row,displayDate:row.date};
    const heading = makeNode();
    card.photo = row.photoSha || row.photoSrc ? makeNode() : null;
    if (card.photo) card.photo.querySelector = selector => selector === 'img' ? {
      getAttribute: name => name === 'src' ? row.photoSrc || `/assets/${row.photoSha}.jpg` : null,
    } : null;
    card.querySelector = selector => selector === 'h3' ? heading :
      selector === '.government-photo' ? card.photo : null;
    return card;
  });
  const feed = makeNode();
  feed.querySelectorAll = () => cards;
  feed.replaceChildren = fragment => {feed.children = fragment.children;};
  const country = makeNode(); country.value='all';
  country.options = ['all',...new Set(rows.map(row=>row.country))].map(value=>({value}));
  const buttons = ['day','older'].map(view=>({...makeNode(),dataset:{governmentView:view}}));
  const status = makeNode(), controls = makeNode(), countryControl = makeNode();
  Object.defineProperty(status,'innerHTML',{set(value){this.html=value;this.textContent=value.replace(/<[^>]*>/g,'');}});
  const document = {
    getElementById: id => ({'government-feed':feed,'government-country':country,'government-status':status})[id],
    querySelectorAll: () => buttons,
    querySelector: selector => selector==='[data-country-control]' ? countryControl : controls,
    createDocumentFragment: makeNode,
    createElement: makeNode,
  };
  const stored = new Map();
  vm.runInNewContext(fs.readFileSync(require.resolve('../assets/governments.js'),'utf8'), {
    document, window:{BriefGovernmentOrder:order}, URLSearchParams,
    Date:class extends Date {constructor(...args) {super(...(args.length ? args : [now]));}},
    location:{search,pathname:'/governments-say/',hash:''}, history:{replaceState(){}},
    localStorage:{getItem:key=>stored.get(key),setItem:(key,value)=>stored.set(key,value)},
    crypto:{getRandomValues:array=>{array[0]=1;return array;}},
  });
  return {cards,feed,country,buttons,status,visible:()=>cards.filter(card=>!card.hidden)};
}
test('Monday imports keep the preceding six days visible and every older card accessible', () => {
  const rows = [
    {key:'september',date:'2026-09-30',country:'ES',countryName:'Spain'},
    {key:'outside',date:'2026-11-09',country:'GB',countryName:'United Kingdom'},
    {key:'boundary',date:'2026-11-10',country:'GB',countryName:'United Kingdom'},
    {key:'sunday',date:'2026-11-15',country:'EE',countryName:'Estonia'},
    {key:'monday-mt',date:'2026-11-16',country:'MT',countryName:'Malta'},
    {key:'monday-sk',date:'2026-11-16',country:'SK',countryName:'Slovakia'},
  ];
  const page = overview(rows);
  assert.deepEqual(page.visible().map(card=>card.dataset.key),rows.slice(2).map(row=>row.key));
  assert.deepEqual(page.feed.children.filter(group=>!group.hidden).map(group=>group.children[0].textContent),['2026-11-16','2026-11-15','2026-11-10']);
  assert.match(page.status.textContent,/4 in the last 7 days/);
  page.buttons[1].events.click();
  assert.deepEqual(page.visible(),page.cards.slice(0,2));
  assert.match(page.status.textContent,/2 older announcements/);
  const displayed = page.feed.children.flatMap(group=>group.children.slice(1));
  assert.equal(new Set(displayed).size,6);
  assert.ok(page.cards.every(card=>displayed.includes(card)));
  assert.equal(overview(rows,'?view=older').visible().length,2);
});
test('Switching date filters keeps every article identity and restores the latest seven days', () => {
  const page = overview([
    {key:'old-malta',date:'2026-10-01',country:'MT',countryName:'Malta'},
    {key:'new-malta',date:'2026-11-16',country:'MT',countryName:'Malta'},
    {key:'slovakia',date:'2026-11-16',country:'SK',countryName:'Slovakia'},
  ]);
  const original = [...page.cards];
  page.buttons[1].events.click();
  assert.deepEqual(page.visible(),original.slice(0,1));
  page.buttons[0].events.click();
  assert.deepEqual(page.visible(),original.slice(1));
  const displayed = page.feed.children.flatMap(group=>group.children.slice(1));
  assert.equal(new Set(displayed).size,original.length);
  assert.ok(original.every(card=>displayed.includes(card)));
});
test('The seven-day boundary follows Amsterdam midnight across daylight saving and month changes', () => {
  for (const [now,first,today] of [
    ['2026-11-15T23:30:00Z','2026-11-10','2026-11-16'],
    ['2026-10-25T23:30:00Z','2026-10-20','2026-10-26'],
    ['2026-03-29T22:30:00Z','2026-03-24','2026-03-30'],
    ['2027-01-01T00:30:00Z','2026-12-26','2027-01-01'],
  ]) {
    const before = new Date(first+'T00:00:00Z'); before.setUTCDate(before.getUTCDate()-1);
    const after = new Date(today+'T00:00:00Z'); after.setUTCDate(after.getUTCDate()+1);
    const page = overview([before.toISOString().slice(0,10),first,today,after.toISOString().slice(0,10)].map((date,i)=>({key:String(i),date,country:'MT',countryName:'Malta'})),'?view=day',now);
    assert.deepEqual(page.visible().map(card=>card.dataset.date),[first,today]);
  }
});
test('Quiet periods keep older announcements available with an explicit archive prompt', () => {
  const page = overview([{key:'old',date:'2026-11-01',country:'MT',countryName:'Malta'}]);
  assert.equal(page.visible().length,0);
  assert.match(page.status.textContent,/Select Older/);
  page.buttons[1].events.click();
  assert.deepEqual(page.visible(),page.cards);
});

test('government Monitor links stay inline within sentences', () => {
  const css = fs.readFileSync(require('node:path').join(__dirname, '../assets/site.css'), 'utf8');
  assert.match(css, /\.government-page p \.text-link\{display:inline;margin:0;/);
});

test('Seven-day cards show a photograph once across dates and prefer the newest announcement', () => {
  const page = overview([
    {key:'ca-older',date:'2026-11-15',photoSha:'quebec'},
    {key:'cn-older',date:'2026-11-14',photoSha:'xi'},
    {key:'ca-new',date:'2026-11-16',photoSha:'quebec'},
    {key:'cn-new',date:'2026-11-16',photoSha:'xi'},
    {key:'cn-skyline',date:'2026-11-13',photoSha:'beijing'},
    {key:'text-only',date:'2026-11-16'},
  ]);
  const shown = page.visible().filter(card => card.photo && !card.photo.hidden);
  assert.deepEqual(shown.map(card=>card.dataset.key).sort(),['ca-new','cn-new','cn-skyline']);
  assert.equal(page.visible().length,6);
});

test('Photo reuse resets for Older and back without hiding an archive image or article', () => {
  const page = overview([
    {key:'old-ca',date:'2026-10-23',photoSha:'quebec'},
    {key:'old-cn',date:'2026-10-23',photoSha:'xi'},
    {key:'older-ca',date:'2026-10-22',photoSha:'quebec'},
    {key:'new-ca',date:'2026-11-16',photoSha:'quebec'},
    {key:'new-cn',date:'2026-11-16',photoSha:'xi'},
  ]);
  const shown = () => page.visible().filter(card=>card.photo && !card.photo.hidden).map(card=>card.dataset.key).sort();
  assert.deepEqual(shown(),['new-ca','new-cn']);
  page.buttons[1].events.click();
  assert.deepEqual(shown(),['old-ca','old-cn']);
  assert.equal(page.visible().length,3);
  page.buttons[0].events.click();
  assert.deepEqual(shown(),['new-ca','new-cn']);
  assert.equal(new Set(page.feed.children.flatMap(group=>group.children.slice(1))).size,5);
});

test('Photo hashes identify duplicate files and legacy cached markup still deduplicates URLs', () => {
  const page = overview([
    {key:'original',date:'2026-11-16',photoSha:'same-image-bytes',photoSrc:'/assets/original.jpg'},
    {key:'copy',date:'2026-11-15',photoSha:'same-image-bytes',photoSrc:'/assets/copy.jpg'},
    {key:'legacy-a',date:'2026-11-16',photoSrc:'/assets/legacy.jpg'},
    {key:'legacy-b',date:'2026-11-15',photoSrc:'/assets/legacy.jpg'},
  ]);
  assert.deepEqual(page.visible().filter(card=>card.photo && !card.photo.hidden).map(card=>card.dataset.key).sort(),['legacy-a','original']);
});
