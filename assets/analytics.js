(function(){'use strict';
 const config=JSON.parse(document.getElementById('brief-config').textContent),C=window.BriefCore,consentKey='aieo-brief-consent-v2';let consent=null,loaded=false,adsLoaded=false;
 try{const saved=JSON.parse(localStorage.getItem(consentKey));if(C.consentValid(saved))consent=saved;}catch{}
 const pageLocation = location.origin + location.pathname.replace(/\/index(?:\.html)?$/, '/');
 // Private, linked UX history remains off until this reader opts in.
 window['ga-disable-'+config.ga4_measurement_id]=!!(config.is_preview||config.is_redirect);
 window.dataLayer=window.dataLayer||[];window.gtag=window.gtag||function(){window.dataLayer.push(arguments);};
 gtag('consent','default',{analytics_storage:'denied',ad_storage:'denied',ad_user_data:'denied',ad_personalization:'denied'});gtag('set','ads_data_redaction',true);
 function analyticsAllowed(){return !!(config.ga4_measurement_id&&!config.is_preview&&!config.is_redirect);}
 function privateAllowed(){return !!(consent?.analytics&&!config.is_preview);}
 function loadGA(){if(navigator.onLine===false||document.visibilityState==='hidden'||!analyticsAllowed()||!config.ga4_measurement_id||loaded)return;loaded=true;const script=document.createElement('script');script.async=true;script.src='https://www.googletagmanager.com/gtag/js?id='+encodeURIComponent(config.ga4_measurement_id);document.head.appendChild(script);gtag('js',new Date());gtag('config',config.ga4_measurement_id,{page_location:pageLocation,page_referrer:'',send_page_view:false,allow_google_signals:false,allow_ad_personalization_signals:false});event('page_view',{});}
 function event(name,props={}){if(name!=='page_view')window.BriefAggregate?.event(name);if(!['page_view','active_reading','qualified_read'].includes(name))window.BriefUX?.track(name,props);if(!analyticsAllowed()||!loaded)return;const allowed={};for(const key of ['story_key','channel','kind','seconds','progress','market','sort','placement'])if(['string','number','boolean'].includes(typeof props[key]))allowed[key]=String(props[key]).slice(0,150);gtag('event',name,{...allowed,page_location:pageLocation,page_referrer:'',page_title:document.title});}
 function clearAnalyticsStorage(){try{for(const name of document.cookie.split(';').map(x=>x.trim().split('=')[0]).filter(x=>/^_ga(?:_|$)|^_gid$|^_gat/.test(x))){document.cookie=name+'=;Max-Age=0;path=/;SameSite=Lax';const domain=location.hostname.split('.');while(domain.length>1){document.cookie=name+'=;Max-Age=0;path=/;domain=.'+domain.join('.')+';SameSite=Lax';domain.shift();}}localStorage.removeItem('aieo-brief-reading-session');}catch{}}
 function choose(allow,research=false){consent={version:1,analytics:allow===true,research:research===true,at:Date.now()};window.BriefUX?.start(consent.analytics,consent.research);try{localStorage.setItem(consentKey,JSON.stringify(consent));}catch{};document.getElementById('analytics-consent').checked=consent.analytics;if(document.getElementById('research-consent'))document.getElementById('research-consent').checked=consent.research;clearAnalyticsStorage();loadGA();window.dispatchEvent(new CustomEvent('brief-consent',{detail:{analytics:allow===true}}));}
 function renderAdUnits(){const c=config.adsense;if((c.mode||'auto')!=='placements')return;
 document.querySelectorAll('[data-ad-slot]').forEach(slot=>{if(slot.querySelector('ins')||!/^\d{1,20}$/.test(slot.dataset.adSlot))return;
 if(slot.dataset.adKind==='rail'&&!window.matchMedia('(min-width:901px)').matches)return;
 slot.hidden=false;const ins=document.createElement('ins');ins.className='adsbygoogle';ins.style.display='block';ins.dataset.adClient=c.publisher_id;ins.dataset.adSlot=slot.dataset.adSlot;ins.dataset.adFormat='auto';ins.dataset.fullWidthResponsive='true';slot.appendChild(ins);(window.adsbygoogle=window.adsbygoogle||[]).push({});});}
 function adRequests(){
 if(config.is_preview||!config.adsense?.enabled||!config.adsense.cmp_enabled||!config.adsense.page_eligible)return;
 window.adsbygoogle=window.adsbygoogle||[];
 window.adsbygoogle.pauseAdRequests=0;
 if(adsLoaded){renderAdUnits();return;}adsLoaded=true;const c=config.adsense;
 const url='https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='+encodeURIComponent(c.publisher_id);
 // Reuse the publisher tag already in the HTML head; never load it twice.
 const exists=Array.from(document.querySelectorAll('script[src]')).some(s=>s.src===url);
 if(!exists){const script=document.createElement('script');script.async=true;script.crossOrigin='anonymous';script.src=url;document.head.appendChild(script);}
 renderAdUnits();
 }
 function initAds(){const ad=config.adsense;if(!ad?.enabled||!ad.cmp_enabled||!ad.page_eligible||config.is_preview)return;const pub=ad.publisher_id.replace(/^ca-/,'');if(!/^pub-\d{16}$/.test(pub))return;
 // Google's Funding Choices message must be published for this site in AdSense.
 // No ad request runs until the CMP supplies its TCF decision.

 window.googlefc=window.googlefc||{};window.googlefc.callbackQueue=window.googlefc.callbackQueue||[];
 const hideAds=()=>{window.adsbygoogle=window.adsbygoogle||[];window.adsbygoogle.pauseAdRequests=1;const hadAds=adsLoaded;document.querySelectorAll('.google-auto-placed').forEach(s=>s.remove());document.querySelectorAll('[data-ad-slot]').forEach(s=>{s.hidden=true;s.querySelectorAll('ins').forEach(x=>x.remove());});adsLoaded=false;if(hadAds)location.reload();};
 window.googlefc.callbackQueue.push({CONSENT_API_READY:()=>{if(typeof window.__tcfapi!=='function')return;window.__tcfapi('addEventListener',2,(data,ok)=>{if(!ok||!data||!['tcloaded','useractioncomplete'].includes(data.eventStatus))return;const allowed=data.gdprApplies===false||(data.gdprApplies===true&&data.tcString&&data.purpose?.consents?.[1]&&data.vendor?.consents?.[755]);if(allowed)adRequests();else hideAds();});}});
 // Consent mode also supplies an explicit inapplicable/granted state outside
 // TCF regions. Google receives the CMP's GPP signals for US-state choices.
 window.googlefc.callbackQueue.push({CONSENT_MODE_DATA_READY:()=>{if(!window.googlefc.getGoogleConsentModeValues)return;const c=window.googlefc.getGoogleConsentModeValues();const keys=['adStoragePurposeConsentStatus','adUserDataPurposeConsentStatus','adPersonalizationPurposeConsentStatus'];if(keys.every(k=>c[k]===1||c[k]===3))adRequests();else if(keys.some(k=>c[k]===2))hideAds();}});
 const script=document.createElement('script');script.async=true;script.src='https://fundingchoicesmessages.google.com/i/'+pub+'?ers=1';document.head.appendChild(script);
 const screen=window.matchMedia('(min-width:901px)');screen.addEventListener?.('change',()=>{if(adsLoaded)renderAdUnits();});
 const button=document.querySelector('[data-action="ad-privacy"]');if(button)button.hidden=false;
 }
 document.addEventListener('click',e=>{const link=e.target.closest?.('[data-support-link]');if(link)event('support_link',{kind:'reader_support',placement:link.dataset.supportLink});});
 document.getElementById('analytics-consent').checked=!!consent?.analytics;
 if(document.getElementById('research-consent'))document.getElementById('research-consent').checked=!!consent?.research;
 clearAnalyticsStorage();
 if(consent)window.BriefUX?.start(consent.analytics,!!consent.research);

 let restoredViewPending = false;
 function recordVisibleView() {
   if (navigator.onLine === false || document.visibilityState === 'hidden') return;
   if (!loaded) {
     restoredViewPending = false;
     loadGA();
   } else if (restoredViewPending) {
     restoredViewPending = false;
     event('page_view', {});
   }
 }
 window.addEventListener('pageshow', event => {
   if (!event.persisted) return;
   restoredViewPending = true;
   recordVisibleView();
 });
 document.addEventListener('visibilitychange', recordVisibleView);
 window.addEventListener('online', recordVisibleView);
 recordVisibleView();initAds();window.BriefAnalytics={allowed:analyticsAllowed,privateAllowed,choose,event,adPrivacy:()=>{if(window.googlefc?.showRevocationMessage){window.googlefc.callbackQueue=window.googlefc.callbackQueue||[];window.googlefc.callbackQueue.push(()=>window.googlefc.showRevocationMessage());}else window.dispatchEvent(new CustomEvent('brief-toast',{detail:'Open the advertising privacy message supplied by Google on this page.'}));}};
})();
