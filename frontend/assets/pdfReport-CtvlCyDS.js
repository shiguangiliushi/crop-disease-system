const __vite__mapDeps=(i,m=__vite__mapDeps,d=(m.f||(m.f=["assets/jspdf.es.min-DGdDvtbQ.js","assets/vendor-DWIzPVCW.js","assets/rolldown-runtime-Cc8iRM53.js","assets/vendor-D1qjjtEe.css","assets/pdf-CkmNJv2J.js","assets/index-ReN7DHr-.js","assets/element-plus-DQjq8_Ph.js","assets/element-plus-BC_xxeKK.css","assets/index-DKb0aXQN.css","assets/icons-CqN5JKXL.css","assets/bootstrap-nZwnviYo.css","assets/html2canvas.esm-D-mI0sQv.js"])))=>i.map(i=>d[i]);
import{L as e,aa as t,d as n}from"./index-ReN7DHr-.js";const r=794,i=210,a=297,o=12,s={AGRICULTURAL:`prevent.agricultural`,CHEMICAL:`prevent.chemical`,ECOLOGICAL:`prevent.ecological`,PHYSICAL:`prevent.physical`,MONITORING:`prevent.monitoring`},c=e=>s[e]?t(s[e]):t(`reportPdf.generalAdvice`),l=2,u=e=>e==null?``:String(e).replace(/&/g,`&amp;`).replace(/</g,`&lt;`).replace(/>/g,`&gt;`).replace(/"/g,`&quot;`).replace(/'/g,`&#39;`),d=(e,t=2)=>String(e).padStart(t,`0`),f=e=>{if(!e)return t(`reportPdf.unknown`);let n=new Date(e);return Number.isNaN(n.getTime())?String(e):`${n.getFullYear()}-${d(n.getMonth()+1)}-${d(n.getDate())} ${d(n.getHours())}:${d(n.getMinutes())}:${d(n.getSeconds())}`},p=(e=new Date)=>{let t=e instanceof Date?e:new Date(e);return Number.isNaN(t.getTime())?p(new Date):`${t.getFullYear()}${d(t.getMonth()+1)}${d(t.getDate())}`},m=e=>String(e||t(`reportPdf.unknownDisease`)).replace(/[\\/:*?"<>|\r\n\t]/g,`_`).trim().slice(0,40)||t(`reportPdf.unknownDisease`),h=async e=>{if(!e)return null;if(e.startsWith(`data:`))return e;try{let t=await fetch(e);if(!t.ok)throw Error(`HTTP ${t.status}`);let n=await t.blob();return await new Promise((e,t)=>{let r=new FileReader;r.onloadend=()=>e(r.result),r.onerror=t,r.readAsDataURL(n)})}catch(n){return console.warn(`[PDF] ${t(`reportPdf.imageFailed`)}`,e,n),null}},g=(n={})=>{let r=n.pest_info||{},i=typeof n.confidence==`number`?n.confidence:null,a=Array.isArray(r.prevention_methods)?r.prevention_methods.map(t=>({category:c(t?.category),measure:e(t,`measure`)||``})).filter(e=>e.measure&&e.measure.trim()):[],o=r.prevention||n.prevention||r.prevention_measures||n.prevention_measures||``;return{id:n.id??`—`,diseaseName:e(r,`name`)||n.disease_name||n.detection_result||t(`reportPdf.unknownDisease`),cropType:e(r,`crop_type`)||t(`reportPdf.noCrop`),englishIdentifier:r.english_identifier||`—`,confidenceText:i===null?`N/A`:`${(i*100).toFixed(2)}%`,confidencePercent:i===null?0:Math.max(0,Math.min(100,i*100)),detectionTime:f(n.timestamp||n.timestamp_formatted),symptoms:e(r,`symptoms`)||e(r,`description`)||n.symptoms||n.description||n.suggestion||t(`reportPdf.noSymptoms`),methods:a,fallbackPrevention:o}},_=(e,n,i)=>{let a=`RPT-${d(e.id,4)}-${p()}`,o=f(new Date),s=[];n.original&&s.push(`
      <figure class="rpt-figure">
        <img class="rpt-img" src="${n.original}" alt="${u(t(`reportPdf.altOriginal`))}" />
        <figcaption>${u(t(`reportPdf.figOriginal`))}</figcaption>
      </figure>`),n.annotated&&s.push(`
      <figure class="rpt-figure">
        <img class="rpt-img" src="${n.annotated}" alt="${u(t(`reportPdf.altAnnotated`))}" />
        <figcaption>${u(t(`reportPdf.figAnnotated`))}</figcaption>
      </figure>`);let c=e.methods.length?e.methods.map((e,t)=>`
        <div class="rpt-method">
          <div class="rpt-method-head">
            <span class="rpt-method-index">${t+1}</span>
            <span class="rpt-method-category">${u(e.category)}</span>
          </div>
          <p class="rpt-method-text">${u(e.measure)}</p>
        </div>`).join(``):`<p class="rpt-paragraph">${u(e.fallbackPrevention||t(`reportPdf.fallbackPrevention`))}</p>`;return`
  <div class="rpt-root" style="width:${r}px;background:#ffffff;font-family:'Microsoft YaHei','PingFang SC','Hiragino Sans GB',SimSun,sans-serif;color:#22312b;">
    <style>
      .rpt-root { padding: 40px 40px 28px; box-sizing: border-box; font-size: 13px; line-height: 1.75; }
      .rpt-root * { box-sizing: border-box; }
      .rpt-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 20px; }
      .rpt-logo { width: 54px; height: 54px; object-fit: contain; margin-right: 14px; }
      .rpt-head-main { display: flex; align-items: center; }
      .rpt-title { margin: 0; font-size: 25px; font-weight: 700; letter-spacing: 1px; color: #1a5f3e; }
      .rpt-title-en { margin: 4px 0 0; font-size: 11px; letter-spacing: 2px; color: #8b9c95; text-transform: uppercase; }
      .rpt-meta { text-align: right; font-size: 11.5px; color: #66756e; line-height: 1.9; }
      .rpt-meta b { color: #22312b; font-weight: 600; }
      .rpt-rule { height: 3px; margin: 16px 0 26px; background: linear-gradient(90deg,#1a5f3e 0%,#4caf50 42%,#e6efe9 42%,#e6efe9 100%); border-radius: 2px; }
      .rpt-section { margin-bottom: 24px; }
      .rpt-h2 { display: flex; align-items: center; margin: 0 0 14px; font-size: 15px; font-weight: 700; color: #1a5f3e; }
      .rpt-h2::before { content: ''; display: inline-block; width: 4px; height: 15px; margin-right: 9px; border-radius: 2px; background: #4caf50; }
      .rpt-h2::after { content: ''; flex: 1; height: 1px; margin-left: 12px; background: #e6efe9; }
      .rpt-table { width: 100%; border-collapse: collapse; border: 1px solid #dbe6e0; }
      .rpt-table th, .rpt-table td { border: 1px solid #dbe6e0; padding: 9px 12px; font-size: 12.5px; vertical-align: middle; }
      .rpt-table th { width: 108px; background: #f2f8f4; color: #40564c; font-weight: 600; text-align: left; }
      .rpt-table td { color: #22312b; }
      .rpt-highlight { font-weight: 700; color: #1a5f3e; }
      .rpt-bar { position: relative; height: 12px; margin-top: 6px; border-radius: 6px; background: #eef2f0; overflow: hidden; }
      .rpt-bar-inner { height: 100%; border-radius: 6px; background: linear-gradient(90deg,#4caf50,#2a7f53); }
      .rpt-images { display: flex; align-items: flex-start; gap: 18px; }
      .rpt-figure { margin: 0; flex: 1 1 0; border: 1px solid #dbe6e0; border-radius: 6px; overflow: hidden; background: #fbfdfc; }
      .rpt-img { display: block; width: 100%; height: auto; }
      .rpt-figure figcaption { padding: 8px 10px; border-top: 1px solid #e6efe9; background: #f2f8f4; font-size: 11.5px; color: #4a5c54; text-align: center; }
      .rpt-paragraph { margin: 0; font-size: 12.5px; line-height: 1.95; color: #33443c; text-align: justify; }
      .rpt-method { margin-bottom: 12px; padding: 11px 14px; border-left: 3px solid #4caf50; background: #f7fbf8; border-radius: 0 6px 6px 0; }
      .rpt-method:last-child { margin-bottom: 0; }
      .rpt-method-head { display: flex; align-items: center; gap: 8px; margin-bottom: 4px; }
      .rpt-method-index { display: inline-flex; align-items: center; justify-content: center; width: 18px; height: 18px; border-radius: 50%; background: #2a7f53; color: #ffffff; font-size: 11px; font-weight: 700; }
      .rpt-method-category { font-size: 12.5px; font-weight: 700; color: #1a5f3e; }
      .rpt-method-text { margin: 0; font-size: 12.5px; line-height: 1.9; color: #33443c; text-align: justify; }
      .rpt-foot { margin-top: 26px; padding-top: 14px; border-top: 1px solid #e6efe9; font-size: 11px; color: #8b9c95; line-height: 1.8; }
      .rpt-foot-sign { display: flex; justify-content: space-between; margin-top: 6px; color: #66756e; }
    </style>

    <div class="rpt-head">
      <div class="rpt-head-main">
        ${i?`<img class="rpt-logo" src="${i}" alt="${u(t(`reportPdf.altLogo`))}" />`:``}
        <div>
          <h1 class="rpt-title">${u(t(`reportPdf.title`))}</h1>
          <p class="rpt-title-en">Crop Leaf Disease Recognition Report</p>
        </div>
      </div>
      <div class="rpt-meta">
        <div>${u(t(`reportPdf.reportNo`))}<b>${a}</b></div>
        <div>${u(t(`reportPdf.generatedAt`))}<b>${o}</b></div>
      </div>
    </div>

    <div class="rpt-rule"></div>

    <div class="rpt-section">
      <h2 class="rpt-h2">${u(t(`reportPdf.secOverview`))}</h2>
      <table class="rpt-table">
        <tr>
          <th>${u(t(`reportPdf.colDisease`))}</th>
          <td class="rpt-highlight">${u(e.diseaseName)}</td>
          <th>${u(t(`reportPdf.colCrop`))}</th>
          <td>${u(e.cropType)}</td>
        </tr>
        <tr>
          <th>${u(t(`reportPdf.colConfidence`))}</th>
          <td colspan="3">
            <span class="rpt-highlight">${e.confidenceText}</span>
            <div class="rpt-bar"><div class="rpt-bar-inner" style="width:${e.confidencePercent}%"></div></div>
          </td>
        </tr>
        <tr>
          <th>${u(t(`reportPdf.colDetectedAt`))}</th>
          <td>${u(e.detectionTime)}</td>
          <th>${u(t(`reportPdf.colRecordId`))}</th>
          <td>#${u(e.id)}</td>
        </tr>
        <tr>
          <th>${u(t(`reportPdf.colIdentifier`))}</th>
          <td colspan="3">${u(e.englishIdentifier)}</td>
        </tr>
      </table>
    </div>

    ${s.length?`<div class="rpt-section">
      <h2 class="rpt-h2">${u(t(`reportPdf.secImages`))}</h2>
      <div class="rpt-images">${s.join(``)}</div>
    </div>`:``}

    <div class="rpt-section">
      <h2 class="rpt-h2">${u(t(`reportPdf.secSymptoms`))}</h2>
      <p class="rpt-paragraph">${u(e.symptoms)}</p>
    </div>

    <div class="rpt-section">
      <h2 class="rpt-h2">${u(t(`reportPdf.secPrevention`))}</h2>
      ${c}
    </div>

    <div class="rpt-foot">
      <div>${u(t(`reportPdf.disclaimer`))}</div>
      <div class="rpt-foot-sign">
        <span>${u(t(`reportPdf.generatedBy`))}</span>
        <span>${u(t(`reportPdf.generatedAt`))}${o}</span>
      </div>
    </div>
  </div>`},v=async e=>{let t=Array.from(e.querySelectorAll(`img`));if(await Promise.all(t.map(e=>e.complete&&e.naturalWidth>0?Promise.resolve():new Promise(t=>{e.onload=()=>t(),e.onerror=()=>t(),setTimeout(t,8e3)}))),document.fonts&&document.fonts.ready)try{await document.fonts.ready}catch{}},y=e=>{let t=e.getContext(`2d`),{data:n}=t.getImageData(0,0,e.width,e.height),r=Math.max(1,Math.floor(e.width/160));return t=>{let i=t*e.width*4;for(let t=0;t<e.width;t+=r){let e=i+t*4;if(n[e]<247||n[e+1]<247||n[e+2]<247)return!1}return!0}},b=e=>{let t=Math.floor(e.width*((a-o)/i)),n=Math.floor(t*.55),r=y(e),s=[],c=0;for(;c<e.height;){let i=Math.min(c+t,e.height);if(i<e.height){for(let e=i;e>c+n;--e)if(r(e)){i=e;break}}s.push([c,i]),c=i}return s};async function x(e,o={}){if(!e)throw Error(t(`reportPdf.missingRecord`));let s=g(e),[c,u,d,f]=await Promise.all([h(o.imageUrl),h(o.annotatedImageUrl),n(()=>import(`./jspdf.es.min-DGdDvtbQ.js`),__vite__mapDeps([0,1,2,3,4,5,6,7,8,9,10])),n(()=>import(`./html2canvas.esm-D-mI0sQv.js`),__vite__mapDeps([11,4,5,1,2,3,6,7,8,9,10]))]),{jsPDF:y}=d,x=f.default||f,S=document.createElement(`div`);S.setAttribute(`data-pdf-report-host`,`true`),S.style.cssText=`position:absolute;left:-10000px;top:0;width:${r}px;background:#ffffff;`,S.innerHTML=_(s,{original:c,annotated:u},o.logoUrl||``),document.body.appendChild(S);try{await v(S);let e=await x(S.firstElementChild,{scale:l,backgroundColor:`#ffffff`,useCORS:!0,logging:!1,width:r,windowWidth:r}),n=new y({orientation:`portrait`,unit:`mm`,format:`a4`,compress:!0}),o=b(e),c=document.createElement(`canvas`),u=c.getContext(`2d`);o.forEach(([t,r],s)=>{let l=r-t;c.width=e.width,c.height=l,u.fillStyle=`#ffffff`,u.fillRect(0,0,c.width,l),u.drawImage(e,0,t,e.width,l,0,0,e.width,l);let d=c.toDataURL(`image/jpeg`,.96),f=l*i/e.width;s>0&&n.addPage(),n.addImage(d,`JPEG`,0,0,i,f,void 0,`FAST`),n.setFontSize(9),n.setTextColor(150,160,155),n.text(`${s+1} / ${o.length}`,i-8,a-5,{align:`right`})});let d=`${t(`reportPdf.fileName`)}_${m(s.diseaseName)}_${p()}.pdf`;return n.save(d),d}finally{S.remove()}}export{x as b};
//# sourceMappingURL=pdfReport-CtvlCyDS.js.map