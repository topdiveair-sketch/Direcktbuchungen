"use strict";
function createGuestPreviewCore() {
  function parseCSV(raw) {
    const s=String(raw).replace(/^\uFEFF/,""); const first=s.split(/\r?\n/,1)[0];
    const delim=first.includes("\t")?"\t":first.includes(";")&&!first.includes(",")?";":",";
    const rows=[];let row=[],cell="",quoted=false;
    for(let i=0;i<s.length;i++){
      const c=s[i];
      if(c==='"'){if(quoted&&s[i+1]==='"'){cell+='"';i++;}else if(quoted||cell===""){quoted=!quoted;}else{cell+=c;}}
      else if(c===delim&&!quoted){row.push(cell);cell="";}
      else if((c==="\n"||c==="\r")&&!quoted){if(c==="\r"&&s[i+1]==="\n")i++;row.push(cell);if(row.some(v=>v.trim()))rows.push(row);row=[];cell="";}
      else cell+=c;
    }
    if(quoted)throw new Error("CSV-Datei enthält ein nicht geschlossenes Anführungszeichen.");
    row.push(cell);if(row.some(v=>v.trim()))rows.push(row);return rows;
  }
  function parseName(value){
    const m=String(value||"").trim().match(/^(\d{4})(\d{2})(\d{2})\s+(.+)$/);
    if(!m)return null;
    const [y,mo,d]=m.slice(1,4).map(Number);
    if(y<1900||y>2199)return null;
    const dt=new Date(Date.UTC(y,mo-1,d));
    if(dt.getUTCFullYear()!==y||dt.getUTCMonth()!==mo-1||dt.getUTCDate()!==d)return null;
    return {year:y,date:m[1]+m[2]+m[3],name:m[4].trim()};
  }
  function phone(value){
    let s=String(value||"").trim().replace(/[\s().-]/g,"");
    if(s.startsWith("00"))s="+"+s.slice(2);
    return /^\+[1-9]\d{7,14}$/.test(s)?s.slice(1):null;
  }
  function load(raw){
    const rows=parseCSV(raw);
    if(!rows.length)throw new Error("Keine Kontakte in der Datei.");
    const h=rows.shift().map(x=>x.trim().toLowerCase());
    const idx=(...names)=>h.findIndex(x=>names.includes(x));
    const full=idx("name","full name","display name","anzeigename","vollständiger name");
    const first=idx("first name","given name","vorname"),middle=idx("middle name","additional name","zweiter vorname"),last=idx("last name","family name","nachname");
    const phoneIndexes=h.map((x,i)=>/^(phone\s*\d*\s*-\s*value|phone|phone number|telefon|telefonnummer|telefon\s*\d+\s*-\s*(wert|nummer)|mobiltelefon|mobile phone)$/.test(x)?i:-1).filter(i=>i>=0);
    const stopIndex=idx("whatsapp-sperre","whatsapp block","do not contact","nicht anschreiben");
    if((full<0&&first<0&&last<0)||!phoneIndexes.length)throw new Error("Namens- oder Telefonnummernspalten fehlen. Bitte Google-Kontakte-CSV exportieren.");
    const contacts=[],blocked=new Set();let unmatched=0,ambiguous=0,excluded=0;
    for(const row of rows){
      const composed=[first,middle,last].filter(i=>i>=0).map(i=>String(row[i]||"").trim()).filter(Boolean).join(" ");
      const person=parseName(full>=0?(row[full]||composed):composed);
      const numbers=[...new Set(phoneIndexes.map(i=>phone(row[i])).filter(Boolean))];
      if(stopIndex>=0&&/^(ja|yes|true|1|gesperrt|x)$/i.test(String(row[stopIndex]||"").trim())){numbers.forEach(n=>blocked.add(n));excluded++;continue;}
      if(!person){unmatched++;continue;}
      if(numbers.length!==1){ambiguous++;continue;}
      contacts.push({...person,phone:numbers[0]});
    }
    return {contacts:contacts.filter(c=>!blocked.has(c.phone)),unmatched,ambiguous,excluded,blockedCount:blocked.size};
  }
  function select(contacts,year,older,today,skip=new Set()){
    const sorted=contacts.filter(c=>c.date<=today&&(older?c.year<=year:c.year===year)).sort((a,b)=>b.date.localeCompare(a.date)||a.name.localeCompare(b.name));
    const seen=new Set(skip),result=[];
    for(const c of sorted){if(seen.has(c.phone))continue;seen.add(c.phone);result.push(c);}
    return result;
  }
  function message(template,c){return String(template).split("{name}").join(c.name);}
  function link(c,template){return "https://wa.me/"+c.phone+"?text="+encodeURIComponent(message(template,c));}
  return {parseCSV,parseName,phone,load,select,message,link};
}
function mountGuestPreview(){
  "use strict";
  const core=createGuestPreviewCore(), root=document.getElementById("guest-whatsapp-preview");
  if(!root)return;
  const get=id=>root.querySelector("#"+id),file=get("gw-file"),year=get("gw-year"),older=get("gw-older"),msg=get("gw-message"),status=get("gw-status"),list=get("gw-results");
  let loaded=null;const opened=new Set(),skipped=new Set();
  function today(){const d=new Date();return String(d.getFullYear())+String(d.getMonth()+1).padStart(2,"0")+String(d.getDate()).padStart(2,"0");}
  function render(){
    list.replaceChildren();if(!loaded)return;
    const chosen=core.select(loaded.contacts,Number(year.value),older.checked,today(),new Set([...opened,...skipped]));
    const all=core.select(loaded.contacts,Number(year.value),older.checked,today());
    status.textContent=`${chosen.length} noch zu prüfen · ${all.length} eindeutige Kontakte der Auswahl · ${loaded.unmatched} ohne gültigen Datum-Namen · ${loaded.ambiguous} ohne eindeutige internationale Telefonnummer · ${loaded.excluded} ausdrücklich ausgeschlossene Zeilen. Nur lokale Vorschau; kein Versandnachweis.`;
    const body=msg.value.trim();
    for(const c of chosen){
      const row=document.createElement("div");row.style.cssText="padding:12px 0;border-bottom:1px solid #bbb;";
      const title=document.createElement("strong");title.textContent=c.date+" "+c.name+" · …"+c.phone.slice(-4);
      const pre=document.createElement("p");pre.style.whiteSpace="pre-wrap";pre.textContent=core.message(body,c);
      const check=document.createElement("input");check.type="checkbox";
      const label=document.createElement("label");label.append(check,document.createTextNode(" Kontakt darf diese Nachricht erhalten "));
      const open=document.createElement("button");open.type="button";open.textContent="WhatsApp öffnen";open.disabled=true;
      check.addEventListener("change",()=>{open.disabled=!check.checked||!body;});
      open.addEventListener("click",()=>{if(!check.checked||!body)return;const a=document.createElement("a");a.href=core.link(c,body);a.target="_blank";a.rel="noopener noreferrer";a.click();opened.add(c.phone);render();});
      const skip=document.createElement("button");skip.type="button";skip.textContent="Überspringen";skip.addEventListener("click",()=>{skipped.add(c.phone);render();});
      row.append(title,pre,label,open,document.createTextNode(" "),skip);list.append(row);
    }
  }
  file.addEventListener("change",async()=>{
    loaded=null;list.replaceChildren();year.replaceChildren();status.textContent="Datei wird lokal gelesen.";
    const f=file.files&&file.files[0];if(!f){status.textContent="Keine Datei ausgewählt.";return;}
    try{
      if(f.size>3*1024*1024)throw new Error("Datei zu groß (maximal 3 MB).");
      loaded=core.load(await f.text());
      const years=[...new Set(loaded.contacts.filter(c=>c.date<=today()).map(c=>c.year))].sort((a,b)=>b-a);
      for(const y of years){const o=document.createElement("option");o.value=String(y);o.textContent=String(y);year.append(o);}
      render();
    }catch(e){status.textContent=String(e.message||e);loaded=null;}
  });
  year.addEventListener("change",render);older.addEventListener("change",render);msg.addEventListener("change",render);
  get("gw-clear").addEventListener("click",()=>{file.value="";loaded=null;year.replaceChildren();list.replaceChildren();opened.clear();skipped.clear();status.textContent="Lokale Auswahl gelöscht.";});
}
mountGuestPreview();
