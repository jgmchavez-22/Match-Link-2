// MatchLink 2 — Fervent Lot Cleaner engine.
// From contact-lot-cleaner (github.com/jgmchavez-22/contact-lot-cleaner,
// contact_lot_cleaner.html, commit d720dc5), copied unchanged so the rules stay
// the same: Upload/Result Code, name split, phones to digits with country code
// (max 3, target countries only), Region, excluded titles, sort, column order,
// and the deleted-number log with restore.
// Needs the global `libphonenumber` (static/vendor/libphonenumber-max.js).
(function (root) {
"use strict";
/* ============================ DATA MAPS ============================ */
const COUNTRY_REGION = {
 "Afghanistan":"MEA","Algeria":"Africa","Angola":"Africa","Argentina":"SA","Australia":"ANZ","Austria":"DACH",
 "Azerbaijan":"FSE","Bahrain":"MEA","Bangladesh":"South Asia","Belgium":"BAN","Benin":"Africa",
 "Bosnia and Herzegovina":"FSE","Botswana":"Africa","Brazil":"SA","Bulgaria":"FSE","Burkina Faso":"Africa",
 "Cambodia":"SEA","Cameroon":"Africa","Canada":"NA","Cape Verde":"Africa","Chad":"Africa","Chile":"SA",
 "China":"East Asia","Colombia":"SA","Congo":"Africa","Côte d'Ivoire":"Africa","Cuba":"SA","Czech Republic":"FSE",
 "Democratic Republic of the Congo":"Africa","Denmark":"BAN","Dominican Republic":"SA","Egypt":"MEA","Estonia":"FSE",
 "Ethiopia":"Africa","Faroe Islands":"BAN","Finland":"BAN","France":"FSE","Gabon":"Africa","Germany":"DACH",
 "Ghana":"Africa","Greece":"FSE","Guinea":"Africa","Hong Kong":"East Asia","Hungary":"FSE","Iceland":"UKI",
 "India":"South Asia","Indonesia":"SEA","Iran":"MEA","Iraq":"MEA","Ireland":"UKI","Isle of Man":"UKI",
 "Israel":"MEA","Italy":"FSE","Japan":"East Asia","Jordan":"MEA","Kenya":"Africa","Kuwait":"MEA","Lebanon":"MEA",
 "Lesotho":"Africa","Liberia":"Africa","Libya":"Africa","Lithuania":"FSE","Luxembourg":"BAN","Macedonia":"FSE",
 "Madagascar":"Africa","Malawi":"Africa","Malaysia":"SEA","Maldives":"South Asia","Mali":"Africa","Mauritius":"Africa",
 "Mexico":"SA","Mongolia":"East Asia","Morocco":"Africa","Mozambique":"Africa","Myanmar":"South Asia",
 "Namibia":"Africa","Netherlands":"BAN","New Zealand":"ANZ","Nigeria":"Africa","Norway":"BAN","Oman":"MEA",
 "Pakistan":"West Asia","Palestine":"MEA","Philippines":"SEA","Poland":"FSE","Portugal":"FSE","Qatar":"MEA",
 "Réunion":"Africa","Romania":"FSE","Russia":"North Asia","Rwanda":"Africa","Saudi Arabia":"MEA","Senegal":"Africa",
 "Serbia":"FSE","Sierra Leone":"Africa","Singapore":"SEA","Slovakia":"FSE","Slovenia":"FSE","South Africa":"Africa",
 "South Korea":"East Asia","South Sudan":"Africa","Spain":"FSE","Sri Lanka":"South Asia","Sudan":"Africa",
 "Sweden":"BAN","Switzerland":"DACH","Syria":"MEA","Taiwan":"East Asia","Tanzania":"Africa","Thailand":"SEA",
 "Tunisia":"Africa","Turkey":"MEA","UAE":"MEA","Uganda":"Africa","Ukraine":"FSE","United Arab Emirates":"MEA",
 "United Kingdom":"UKI","United States":"NA","USA":"NA","Uzbekistan":"Central Asia","Venezuela":"SA","Vietnam":"SEA",
 "Yemen":"Africa","Zambia":"Africa","Zimbabwe":"Africa","Monaco":"FSE","Albania":"FSE","Malta":"FSE","Bhutan":"Asia",
 "Nepal":"Asia","Saudia Arabia":"MEA","Niger":"Africa","Cyprus":"MEA","Latvia":"FSE","Burundi":"Africa",
 "Cote d’Ivoire":"Africa","Equatorial Guinea":"Africa","Seychelles":"Africa","Croatia":"FSE","Somalia":"Africa",
 "Montenegro":"FSE"
};
const COUNTRY_ALIASES = {
 "u.s.":"United States","u.s.a.":"United States","us":"United States","usa":"United States",
 "united states of america":"United States","uk":"United Kingdom","u.k.":"United Kingdom",
 "great britain":"United Kingdom","england":"United Kingdom","uae":"United Arab Emirates","korea":"South Korea",
 "republic of korea":"South Korea","russian federation":"Russia","czechia":"Czech Republic",
 "ivory coast":"Côte d'Ivoire","cote d'ivoire":"Côte d'Ivoire","viet nam":"Vietnam",
 "the netherlands":"Netherlands","holland":"Netherlands"
};
const NAME_TO_ISO2 = {
 "afghanistan":"AF","algeria":"DZ","angola":"AO","argentina":"AR","australia":"AU","austria":"AT","azerbaijan":"AZ",
 "bahrain":"BH","bangladesh":"BD","belgium":"BE","benin":"BJ","bosnia and herzegovina":"BA","botswana":"BW",
 "brazil":"BR","bulgaria":"BG","burkina faso":"BF","cambodia":"KH","cameroon":"CM","canada":"CA","cape verde":"CV",
 "chad":"TD","chile":"CL","china":"CN","colombia":"CO","congo":"CG","côte d'ivoire":"CI","cote d'ivoire":"CI",
 "cote d’ivoire":"CI","cuba":"CU","czech republic":"CZ","czechia":"CZ","democratic republic of the congo":"CD",
 "denmark":"DK","dominican republic":"DO","egypt":"EG","estonia":"EE","ethiopia":"ET","faroe islands":"FO",
 "finland":"FI","france":"FR","gabon":"GA","germany":"DE","ghana":"GH","greece":"GR","guinea":"GN","hong kong":"HK",
 "hungary":"HU","iceland":"IS","india":"IN","indonesia":"ID","iran":"IR","iraq":"IQ","ireland":"IE","isle of man":"IM",
 "israel":"IL","italy":"IT","japan":"JP","jordan":"JO","kenya":"KE","kuwait":"KW","lebanon":"LB","lesotho":"LS",
 "liberia":"LR","libya":"LY","lithuania":"LT","luxembourg":"LU","macedonia":"MK","madagascar":"MG","malawi":"MW",
 "malaysia":"MY","maldives":"MV","mali":"ML","mauritius":"MU","mexico":"MX","mongolia":"MN","morocco":"MA",
 "mozambique":"MZ","myanmar":"MM","namibia":"NA","netherlands":"NL","new zealand":"NZ","nigeria":"NG","norway":"NO",
 "oman":"OM","pakistan":"PK","palestine":"PS","philippines":"PH","poland":"PL","portugal":"PT","qatar":"QA",
 "réunion":"RE","reunion":"RE","romania":"RO","russia":"RU","russian federation":"RU","rwanda":"RW",
 "saudi arabia":"SA","saudia arabia":"SA","senegal":"SN","serbia":"RS","sierra leone":"SL","singapore":"SG",
 "slovakia":"SK","slovenia":"SI","south africa":"ZA","south korea":"KR","korea":"KR","south sudan":"SS","spain":"ES",
 "sri lanka":"LK","sudan":"SD","sweden":"SE","switzerland":"CH","syria":"SY","taiwan":"TW","tanzania":"TZ",
 "thailand":"TH","tunisia":"TN","turkey":"TR","uae":"AE","united arab emirates":"AE","uganda":"UG","ukraine":"UA",
 "united kingdom":"GB","uk":"GB","england":"GB","great britain":"GB","united states":"US","usa":"US","us":"US",
 "uzbekistan":"UZ","venezuela":"VE","vietnam":"VN","viet nam":"VN","yemen":"YE","zambia":"ZM","zimbabwe":"ZW",
 "monaco":"MC","albania":"AL","malta":"MT","bhutan":"BT","nepal":"NP","niger":"NE","cyprus":"CY","latvia":"LV",
 "burundi":"BI","equatorial guinea":"GQ","seychelles":"SC","croatia":"HR","somalia":"SO","montenegro":"ME"
};
// reverse map: ISO2 -> a canonical country name present in COUNTRY_REGION (first-seen wins)
const ISO2_TO_COUNTRY = {};
Object.keys(COUNTRY_REGION).forEach(c=>{
  const i = NAME_TO_ISO2[c.trim().replace(/\s+/g," ").toLowerCase()];
  if(i && !ISO2_TO_COUNTRY[i]) ISO2_TO_COUNTRY[i] = c;
});
const FINAL_ORDER = ["Upload","Result Code","Country","Region","Phone","Phone 2","Phone3","LinkedIn URL",
 "Company Name","First Name","Last Name","Full Name","Email","Addl Email","Job Title","Employee Size",
 "Turnover","Industry"];
const TAG_OUTSIDE = "Number outside specified country";
const TAG_DNC_TITLE = "DNC - Not Target Job Title";
const TAG_NO_NUMBER = "No Number";
const PHONE_HINTS = ["phone","mobile","tel","contact","cell","direct","number","hq","fax"];

/* ============================ HELPERS ============================ */
const norm = s => String(s==null?"":s).trim().replace(/\s+/g," ").toLowerCase();
const isBlank = v => v==null || String(v).trim()==="" || String(v).trim().toLowerCase()==="nan";
function canonicalCountry(raw){
  if(isBlank(raw)) return null;
  const n=norm(raw);
  if(COUNTRY_ALIASES[n]) return COUNTRY_ALIASES[n];
  for(const k in COUNTRY_REGION){ if(norm(k)===n) return k; }
  return null;
}
function countryToIso2(raw){
  if(isBlank(raw)) return null;
  const n=norm(raw);
  if(NAME_TO_ISO2[n]) return NAME_TO_ISO2[n];
  const c=canonicalCountry(raw);
  if(c && NAME_TO_ISO2[norm(c)]) return NAME_TO_ISO2[norm(c)];
  return null;
}
function regionForCountry(raw){ const c=canonicalCountry(raw); return c?(COUNTRY_REGION[c]||""):""; }
function findCol(cols, ...kws){
  const lc=cols.map(c=>[c,norm(c)]);
  for(const kw of kws){ for(const [c,n] of lc){ if(n.includes(kw)) return c; } }
  return null;
}
// First column with "name" in its header that is not a company/account name.
const NON_PERSON_NAME_HINTS=["company","account","organi","business"];
function findPersonNameCol(cols){
  return cols.find(c=>{ const n=norm(c); return n.includes("name") && !NON_PERSON_NAME_HINTS.some(h=>n.includes(h)); }) || null;
}
const PHONE_EXCLUDES = ["email","employee","headcount","staff","size","revenue","turnover"];
// Matched at a word start so "Account Phone" (count) and "Mobile (Valid)" (id) stay phone columns,
// while "Contact Name", "Contact Title" and "Contact ID" do not become phone numbers.
const PHONE_EXCLUDE_WORDS = /(^|[^a-z0-9])(count|name|title)|(^|[^a-z0-9])id([^a-z0-9]|$)/;
function detectPhoneCols(cols){
  return cols.filter(c=>{
    const n=norm(c);
    return PHONE_HINTS.some(h=>n.includes(h)) && !PHONE_EXCLUDES.some(ex=>n.includes(ex)) && !PHONE_EXCLUDE_WORDS.test(n);
  });
}
function splitName(full){
  full=String(full==null?"":full).trim();
  if(!full) return ["",""];
  const p=full.split(/\s+/);
  if(p.length===1) return [p[0],""];
  return [p[0], p.slice(1).join(" ")];
}
function titleExcluded(title, list){
  if(isBlank(title)||!list.length) return false;
  const t=norm(title);
  // Whole words/phrases only, so "intern" does not match "International" or "Internal Audit".
  return list.some(ex=>new RegExp("(^|[^\\p{L}\\p{N}_])"+ex.replace(/[.*+?^${}()|[\]\\]/g,"\\$&")+"(?=$|[^\\p{L}\\p{N}_])","u").test(t));
}
const get = (row,col)=> (col==null||isBlank(row[col]))?"":String(row[col]).trim();

/* ============================ PHONE (normalised with libphonenumber-max.js, as in the CLI) ============================ */
// A number already written as e.g. "6.39159E+11" (common in CSVs saved from Excel) has lost its
// trailing digits in the file itself. It cannot be recovered, so it is never turned into a number.
function isSciNotation(s){ return /^-?\d+(\.\d+)?[eE][+\-]?\d+$/.test(String(s).trim()); }
// Same rules as the CLI's detect_number_iso2: a number without "+" is read in the row's country, then
// each target country, and only then as an international number whose "+" was lost. Returns
// {number, iso2}: digits with country code and the number's country, or the bare digits and null
// when no reading is valid; null when there are no digits at all.
function detectNumber(raw, rowIso2, targetIso2){
  const s=String(raw).trim(), digits=s.replace(/\D/g,"");
  if(!digits) return null;
  const tries=s.includes("+") ? [] : [rowIso2, ...[...targetIso2].sort()].filter(Boolean).map(c=>[digits,c]);
  tries.push(["+"+digits]);
  for(const [text,country] of tries){
    const pn=libphonenumber.parsePhoneNumberFromString(text,country);
    if(pn && pn.isValid()) return {number:pn.number.slice(1), iso2:pn.country||null};
  }
  return {number:digits, iso2:null};
}
// Rows are keyed by header, so a repeated header (two "Phone" columns) would overwrite the earlier
// column's values. Rename repeats like pandas does in the CLI: "Phone", "Phone.1", … Blank headers
// are left alone; those columns are not carried to the output.
function uniqueHeaders(headers){
  const all=new Set(headers), used=new Set();
  return headers.map(h=>{
    if(h==="" || !used.has(h)){ used.add(h); return h; }
    let n=1, name;
    do{ name=h+"."+(n++); }while(all.has(name)||used.has(name));
    used.add(name); return name;
  });
}
// SheetJS renders integers of 12+ digits in "General" format as e.g. "6.39159E+11", which keeps only
// 6 significant digits, and the rest cannot be recovered from that text. The cell still holds the exact value,
// so use it as the display text for those cells before the sheet is converted to rows.
function keepFullIntegers(wb){
  wb.SheetNames.forEach(name=>{
    const ws=wb.Sheets[name];
    for(const addr in ws){
      const cell=ws[addr];
      if(addr[0]!=="!" && cell && cell.t==="n" && Number.isSafeInteger(cell.v) && /e/i.test(String(cell.w||""))) cell.w=String(cell.v);
    }
  });
}
/* ============================ MAIN CLEAN ============================ */
function cleanData(rows, cols, targetCountries, excluded){
  const targetIso2=[...new Set(targetCountries.map(countryToIso2).filter(Boolean))];
  let fullNameCol=findCol(cols,"full name"), firstCol=null, lastCol=null;
  if(!fullNameCol){
    // No full-name column: use separate first/last columns, else any other person-name column.
    firstCol=findCol(cols,"first name","firstname","given name");
    lastCol=findCol(cols,"last name","lastname","surname","family name");
    if(!firstCol && !lastCol) fullNameCol=findPersonNameCol(cols);
  }
  const companyCol=findCol(cols,"company");
  const countryCol=findCol(cols,"country");
  const jobCol=findCol(cols,"job title","title","designation");
  const phoneCols=detectPhoneCols(cols);
  const linkedinCol=findCol(cols,"linkedin");
  const emailCol=findCol(cols,"email");
  const addlEmailCol=findCol(cols,"addl email","additional email","alt email","secondary email","email 2");
  const sizeCol=findCol(cols,"employee","company size","headcount","size");
  const turnoverCol=findCol(cols,"turnover","revenue");
  const industryCol=findCol(cols,"industry","sector");

  // Any input column not mapped to a standard field is "extra" — keep it at the far right
  const consumed=new Set([fullNameCol,firstCol,lastCol,companyCol,countryCol,jobCol,linkedinCol,emailCol,addlEmailCol,sizeCol,turnoverCol,industryCol,...phoneCols].filter(Boolean));
  const extraCols=cols.filter(c=>!consumed.has(c) && String(c).trim()!=="");
  const extraOut=extraCols.map(c=>FINAL_ORDER.includes(c)?c+" (original)":c);

  const deletedPhones=[];
  let rowIdx=0;
  const out=rows.map(row=>{
    rowIdx++;
    const rec={};
    rec["Country"]=get(row,countryCol);
    rec["Region"]=rec["Country"]?regionForCountry(rec["Country"]):"";
    rec["LinkedIn URL"]=get(row,linkedinCol);
    rec["Company Name"]=get(row,companyCol);
    rec["Full Name"]=get(row,fullNameCol);
    rec["Email"]=get(row,emailCol);
    rec["Addl Email"]=get(row,addlEmailCol);
    rec["Job Title"]=get(row,jobCol);
    rec["Employee Size"]=get(row,sizeCol);
    rec["Turnover"]=get(row,turnoverCol);
    rec["Industry"]=get(row,industryCol);
    if(firstCol||lastCol){
      rec["First Name"]=get(row,firstCol); rec["Last Name"]=get(row,lastCol);
      rec["Full Name"]=[rec["First Name"],rec["Last Name"]].filter(Boolean).join(" ");
    } else { const [fn,ln]=splitName(rec["Full Name"]); rec["First Name"]=fn; rec["Last Name"]=ln; }

    // Steps 3 & 4, as in the CLI: normalise each number to digits with country code, keep up to 3 in the
    // target countries, and log every number left out in the Deleted panel with the reason.
    const rowIso2=countryToIso2(rec["Country"]);
    const logDeleted=(number,reason)=>deletedPhones.push({rowIdx, name:rec["Full Name"]||"", company:rec["Company Name"]||"", number, reason});
    const parsed=[];
    for(const col of phoneCols){
      const val=row[col];
      if(isBlank(val)) continue;
      for(const piece of String(val).split(/[;\/]|\bor\b/i)){
        const t=piece.trim();
        if(!t) continue;
        if(isSciNotation(t)){ logDeleted(t,"Digits lost in source file"); continue; }
        const p=detectNumber(t,rowIso2,targetIso2);
        if(!p) continue;
        if(parsed.some(q=>q.number===p.number)) logDeleted(p.number,"Duplicate number");
        else parsed.push(p);
      }
    }
    let kept=parsed, outside=null;
    if(targetIso2.length){
      kept=parsed.filter(p=>targetIso2.includes(p.iso2));
      // No number in a target country: keep the first one and tag the contact as outside.
      if(!kept.length && parsed.length){ outside=parsed[0]; kept=[outside]; }
      parsed.filter(p=>!kept.includes(p)).forEach(p=>logDeleted(p.number, p.iso2?"Outside target country":"Invalid number"));
    }
    kept.slice(3).forEach(p=>logDeleted(p.number,"Exceeds 3-phone limit"));
    rec["Phone"]=kept[0]?kept[0].number:""; rec["Phone 2"]=kept[1]?kept[1].number:""; rec["Phone3"]=kept[2]?kept[2].number:"";
    rec["__rowIdx"]=rowIdx;
    const hasPhone=kept.length>0;
    // When the only number kept is outside the targets, take Country/Region from that number.
    if(outside && outside.iso2 && ISO2_TO_COUNTRY[outside.iso2]){
      rec["Country"]=ISO2_TO_COUNTRY[outside.iso2]; rec["Region"]=regionForCountry(rec["Country"]);
    }

    rec["Upload"]="Yes";
    let codes;
    if(titleExcluded(rec["Job Title"],excluded)) codes=[TAG_DNC_TITLE];
    else if(!hasPhone) codes=[TAG_NO_NUMBER];
    else if(outside) codes=[TAG_OUTSIDE];
    else codes=["New"];
    rec["Result Code"]=codes.join("; ");

    // carry leftover original columns to the right end
    extraCols.forEach((c,i)=>{ rec[extraOut[i]]=isBlank(row[c])?"":String(row[c]).trim(); });
    return rec;
  });

  // Step 7: sort A-Z by Phone, Phone 2, Phone3, Company Name, Country; No Number rows last
  const keys=["Phone","Phone 2","Phone3","Company Name","Country"];
  out.sort((a,b)=>{
    const ab=a["Result Code"]===TAG_NO_NUMBER?1:0, bb=b["Result Code"]===TAG_NO_NUMBER?1:0;
    if(ab!==bb) return ab-bb;
    for(const k of keys){
      const x=String(a[k]||"").toLowerCase(), y=String(b[k]||"").toLowerCase();
      if(x<y) return -1; if(x>y) return 1;
    }
    return 0;
  });
  return {rows: out, columns: FINAL_ORDER.concat(extraOut), deletedPhones};
}

// Put a deleted number back on its contact row. Uses the first empty phone slot; when all 3 are full
// (always the case for "Exceeds 3-phone limit"), it takes Phone3 and the number it replaces is
// returned as a new deleted entry so it can be swapped back. Returns null when nothing was swapped out.
const TAG_SWAPPED = "Swapped out by restore";
function restorePhone(row, entry){
  for(const slot of ["Phone","Phone 2","Phone3"]){
    if(!row[slot]){ row[slot]=entry.number; return null; }
  }
  const swapped={rowIdx:row["__rowIdx"], name:row["Full Name"]||"", company:row["Company Name"]||"", number:row["Phone3"], reason:TAG_SWAPPED};
  row["Phone3"]=entry.number;
  return swapped;
}

root.FerventEngine = {
  COUNTRY_REGION, COUNTRY_ALIASES, NAME_TO_ISO2, ISO2_TO_COUNTRY, FINAL_ORDER,
  TAG_OUTSIDE, TAG_DNC_TITLE, TAG_NO_NUMBER, TAG_SWAPPED,
  norm, isBlank, canonicalCountry, countryToIso2, regionForCountry, findCol,
  findPersonNameCol, detectPhoneCols, splitName, titleExcluded, isSciNotation,
  detectNumber, uniqueHeaders, keepFullIntegers, cleanData, restorePhone,
};
})(typeof globalThis !== "undefined" ? globalThis : this);
