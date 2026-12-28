(function(){'use strict';
 const config=JSON.parse(document.getElementById('brief-config').textContent),C=window.BriefCore,consentKey='aieo-brief-consent-v2';let consent=null,loaded=false,adsLoaded=false;
  // Google Analytics choice is independent of private reading or research consent.
  const googleChoice = (config.is_preview || config.is_redirect) ? { isGranted: () => false, listen: () => {} } : (() => {
    const key = 'aieo-google-analytics-choice-v1';
    let choice = null;
    try { const saved = localStorage.getItem(key); if (saved === 'granted' || saved === 'denied') choice = saved; } catch (_) {}
    let onChange = () => {};
    function clearGoogleCookies() {
      try {
        const names = document.cookie.split(';').map(x => x.trim().split('=')[0]).filter(x => /^_ga(?:_|$)|^_gid$|^_gat/.test(x));
        for (const name of names) {
          document.cookie = name + '=;Max-Age=0;path=/;SameSite=Lax';
          const parts = location.hostname.split('.');
          while (parts.length > 1) { document.cookie = name + '=;Max-Age=0;path=/;domain=.' + parts.join('.') + ';SameSite=Lax'; parts.shift(); }
        }
      } catch (_) {}
    }
    function set(value) {
      const previous = choice;
      choice = value;
      try { localStorage.setItem(key, value); } catch (_) {}
      if (value === 'denied') clearGoogleCookies();
      if (previous !== value) onChange(value);
      panel.hidden = true;
    }
    const style = document.createElement('style');
    style.textContent = '.aieo-ga-choice{position:fixed;z-index:99999;bottom:16px;left:16px;right:16px;max-width:820px;box-sizing:border-box;max-height:calc(100dvh - 32px);overflow:auto;margin:auto;padding:24px;background:#fff;color:#172b3b;border:1px solid #aebcc2;box-shadow:0 4px 20px #0002;font:16px/1.5 Arial,sans-serif}.aieo-ga-choice[hidden]{display:none}.aieo-ga-choice p{margin:0 0 12px;color:inherit}.aieo-ga-choice a{color:inherit;text-decoration:underline}.aieo-ga-choice__actions{display:flex;flex-wrap:wrap;gap:8px}.aieo-ga-choice button{padding:12px 16px;min-height:48px;background:white;color:#172b3b;border:1px solid #52646b;border-radius:4px;font:inherit;cursor:pointer}.aieo-ga-choice button{background:#172b3b;color:#fff;border:2px solid #172b3b;font-weight:700}.aieo-ga-choice button[data-ga-choice="granted"]{background:#076c63;border-color:#076c63;color:#fff}.aieo-ga-choice button:focus-visible,.aieo-ga-choice a:focus-visible{outline:3px solid #08796f;outline-offset:3px}.aieo-ga-settings{background:none;border:0;padding:0;color:inherit;font:inherit;text-decoration:underline;cursor:pointer}';
    document.head.appendChild(style);
    const panel = document.createElement('section');
    panel.className = 'aieo-ga-choice';
    panel.setAttribute('aria-label', 'Google Analytics choice');
    panel.hidden = choice !== null;
    panel.innerHTML = '<p>Would it be too much to ask to use Google Analytics cookies? They help us understand what readers find useful. Either way is fine. If not, Google receives cookieless signals only. You can change your choice anytime. <a href="/privacy/">Privacy notice</a></p><div class="aieo-ga-choice__actions"><button type="button" data-ga-choice="granted">Yes, allow</button><button type="button" data-ga-choice="denied">No, thanks</button></div>';
    panel.addEventListener('click', event => { const button = event.target.closest('[data-ga-choice]'); if (button) set(button.dataset.gaChoice); });
    document.body.appendChild(panel);
    const settings = document.createElement('button');
    settings.type = 'button'; settings.className = 'aieo-ga-settings'; settings.textContent = 'Google Analytics choice';
    settings.addEventListener('click', () => { panel.hidden = false; panel.querySelector('button').focus(); });
    (document.querySelector('footer nav') || document.querySelector('footer') || document.body).appendChild(settings);
    return { isGranted: () => choice === 'granted', listen: fn => { onChange = fn; } };
  })();

 window.AIEOGoogleChoice = googleChoice;
 try{const saved=JSON.parse(localStorage.getItem(consentKey));if(C.consentValid(saved))consent=saved;}catch{}
  function campaignFields() {
    const fields = {};
    if (!location.search) return fields;
    const query = new URL(location.origin + '/' + location.search).searchParams;
    for (const [key, field] of [['utm_source', 'campaign_source'], ['utm_medium', 'campaign_medium'],
                                ['utm_campaign', 'campaign_name'], ['utm_content', 'campaign_content']]) {
      const value = query.get(key);
      if (value && /^[a-z0-9][a-z0-9_.-]{0,79}$/i.test(value)) fields[field] = value;
    }
    return fields;
  }
  function referrerOrigin() {
    try {
      const url = new URL(document.referrer);
      return /^https?:$/.test(url.protocol) ? url.origin : '';
    } catch { return ''; }
  }
 let restoredArrival = false;
 function attributionFields() {
   return googleChoice.isGranted() && !restoredArrival
     ? {page_referrer:referrerOrigin(), ...campaignFields()}
     : {page_referrer:''};
 }
 const pageLocation = location.origin + location.pathname.replace(/\/index(?:\.html)?$/, '/');
 // Private, linked UX history remains off until this reader opts in.
 window['ga-disable-'+config.ga4_measurement_id]=!!(config.is_preview||config.is_redirect);
 window.dataLayer=window.dataLayer||[];window.gtag=window.gtag||function(){window.dataLayer.push(arguments);};
 gtag('consent','default',{analytics_storage:'denied',ad_storage:'denied',ad_user_data:'denied',ad_personalization:'denied'});if(googleChoice.isGranted()&&!config.is_preview&&!config.is_redirect)gtag('consent','update',{analytics_storage:'granted'});gtag('set','ads_data_redaction',true);
 function analyticsAllowed(){return !!(config.ga4_measurement_id&&!config.is_preview&&!config.is_redirect);}
 function privateAllowed(){return !!(consent?.analytics&&!config.is_preview);}
 function loadGA(){if(navigator.onLine===false||document.visibilityState==='hidden'||!analyticsAllowed()||!config.ga4_measurement_id||loaded)return;loaded=true;const script=document.createElement('script');script.async=true;script.src='https://www.googletagmanager.com/gtag/js?id='+encodeURIComponent(config.ga4_measurement_id);document.head.appendChild(script);gtag('js',new Date());gtag('config',config.ga4_measurement_id,{page_location:pageLocation,page_referrer:'',send_page_view:false,allow_google_signals:false,allow_ad_personalization_signals:false});event('page_view',{});}
 function event(name,props={}){if(name!=='page_view')window.BriefAggregate?.event(name);if(!['page_view','active_reading','qualified_read'].includes(name))window.BriefUX?.track(name,props);if(!analyticsAllowed()||!loaded)return;const allowed={};for(const key of ['story_key','channel','kind','seconds','progress','market','sort','placement'])if(['string','number','boolean'].includes(typeof props[key]))allowed[key]=String(props[key]).slice(0,150);gtag('event',name,{...allowed,page_location:pageLocation,...attributionFields(),page_title:document.title});}
 function clearAnalyticsStorage(){try{if(!googleChoice.isGranted())for(const name of document.cookie.split(';').map(x=>x.trim().split('=')[0]).filter(x=>/^_ga(?:_|$)|^_gid$|^_gat/.test(x))){document.cookie=name+'=;Max-Age=0;path=/;SameSite=Lax';const domain=location.hostname.split('.');while(domain.length>1){document.cookie=name+'=;Max-Age=0;path=/;domain=.'+domain.join('.')+';SameSite=Lax';domain.shift();}}localStorage.removeItem('aieo-brief-reading-session');}catch{}}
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
 googleChoice.listen(value=>{gtag('consent','update',{analytics_storage:value});if(value==='granted'&&loaded)event('page_view',{});});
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
   restoredArrival = true;
   restoredViewPending = true;
   recordVisibleView();
 });
 document.addEventListener('visibilitychange', recordVisibleView);
 window.addEventListener('online', recordVisibleView);
 recordVisibleView();initAds();window.BriefAnalytics={allowed:analyticsAllowed,privateAllowed,choose,event,adPrivacy:()=>{if(window.googlefc?.showRevocationMessage){window.googlefc.callbackQueue=window.googlefc.callbackQueue||[];window.googlefc.callbackQueue.push(()=>window.googlefc.showRevocationMessage());}else window.dispatchEvent(new CustomEvent('brief-toast',{detail:'Open the advertising privacy message supplied by Google on this page.'}));}};
})();
