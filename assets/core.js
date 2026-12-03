(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.BriefCore=api;})(typeof globalThis!=='undefined'?globalThis:this,function(){
 'use strict';
 const safeNumber=x=>Number.isFinite(Number(x))&&Number(x)>=0?Number(x):0;
 // Presentation only. Never alter stored counts or fabricate a minimum.
 const MIN_PUBLIC_METRIC=3;
 function publicMetricNumber(value){return typeof value==='number'&&Number.isSafeInteger(value)&&value>=MIN_PUBLIC_METRIC?value:null;}
 function publicCount(value,field){return ['likes','dislikes','shares','saves'].includes(field)?(typeof value==='number'&&Number.isSafeInteger(value)&&value>5?value:null):publicMetricNumber(value);}
 function filterItems(items,query={}){const search=String(query.search||'').trim().toLocaleLowerCase();return items.filter(i=>(!query.edition||query.edition==='all'||(query.edition==='current'?i.edition===query.currentEdition:i.edition!==query.currentEdition))&&(!query.market||query.market==='all'||(i.markets||[]).includes(query.market))&&(!query.topic||query.topic==='all'||i.topic===query.topic)&&(!query.direction||query.direction==='all'||i.human_direction===query.direction)&&(!search||[i.headline,i.deck,i.publisher,i.creator,i.creator_origin].join(' ').toLocaleLowerCase().includes(search)));}
 function sortItems(items,order='latest',metrics={}){return [...items].sort((a,b)=>{if(order==='daily'){const d=safeNumber(a.daily_rank)-safeNumber(b.daily_rank);if(d)return d;}if(['reads','likes','comments'].includes(order)){const d=safeNumber(metrics[b.key]?.[order])-safeNumber(metrics[a.key]?.[order]);if(d)return d;}return String(b.date).localeCompare(String(a.date))||a.key.localeCompare(b.key);});}
 function mostViewed(items,metrics={},limit=5){return items.filter(i=>publicMetricNumber(metrics[i.key]?.page_views)!==null).sort((a,b)=>metrics[b.key].page_views-metrics[a.key].page_views||String(b.date).localeCompare(String(a.date))||a.key.localeCompare(b.key)).slice(0,limit);}
 function rotationPosition(anchor,timeZone,now=new Date()){
  const parts=new Intl.DateTimeFormat('en-GB',{timeZone,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',hourCycle:'h23'}).formatToParts(now);
  const part=n=>parts.find(p=>p.type===n).value;
  const day=part('year')+'-'+part('month')+'-'+part('day');
  const daySlot=((Math.round((Date.parse(day)-Date.parse(anchor))/86400000)%7)+7)%7;
  return {day,daySlot,featureSlot:Math.min(Math.floor(Number(part('hour'))/5),4)};
 }
 function shareLinks(url,title){const u=encodeURIComponent(url),t=encodeURIComponent(title);return {whatsapp:'https://wa.me/?text='+t+'%20'+u,linkedin:'https://www.linkedin.com/sharing/share-offsite/?url='+u,facebook:'https://www.facebook.com/sharer/sharer.php?u='+u,bluesky:'https://bsky.app/intent/compose?text='+t+'%20'+u,x:'https://twitter.com/intent/tweet?url='+u+'&text='+t,reddit:'https://www.reddit.com/submit?url='+u+'&title='+t,telegram:'https://t.me/share/url?url='+u+'&text='+t,email:'mailto:?subject='+t+'&body='+u};}
 function consentValid(c,now=Date.now()){return !!c&&c.version===1&&typeof c.analytics==='boolean'&&Number.isFinite(c.at)&&now-c.at<180*86400000&&c.at<=now;}
 function qualifiedRead(seconds,progress,consent){return consent===true&&seconds>=20&&seconds<=3600&&progress>=.5&&progress<=1;}
 function publicURL(config={},item={},locationHref=''){if(!item.path||!config||config.is_preview)return null;const path=item.path.replace(/index\.html$/,'');const u=config.site_url?new URL(config.site_url.replace(/\/$/,'')+'/'+path):/^https?:/.test(locationHref)?new URL(path,locationHref):null;if(!u||(config.site_url&&u.protocol!=='https:'))return null;if(item.anchor)u.hash=item.anchor;return u.href;}
 return {filterItems,sortItems,mostViewed,rotationPosition,shareLinks,consentValid,qualifiedRead,publicURL,safeNumber,publicMetricNumber,publicCount,MIN_PUBLIC_METRIC};
});
