const $=id=>document.getElementById(id); let lang='en', page=1, total=0, activeQuery='', controller;
function translate(){document.documentElement.lang=lang;document.documentElement.dir=lang==='ar'?'rtl':'ltr';document.querySelectorAll('[data-en]').forEach(e=>e.textContent=e.dataset[lang]);$('locale').textContent=lang==='en'?'العربية':'English';$('query').placeholder=lang==='ar'?'عن ماذا تبحث؟':'What are you curious about?';$('query').setAttribute('aria-label',lang==='ar'?'بحث':'Search')}
$('locale').onclick=()=>{lang=lang==='en'?'ar':'en';translate();if(activeQuery) run()};
$('form').onsubmit=e=>{e.preventDefault();activeQuery=$('query').value.trim();if(!activeQuery)return;page=1;suggestionRequest++;clearTimeout(timer);$('suggestions').replaceChildren();run()};
$('filter').onchange=$('type').onchange=()=>{if(activeQuery){page=1;run()}};
$('prev').onclick=()=>{if(page>1){page--;run()}};$('next').onclick=()=>{if(page*10<total){page++;run()}};
async function run(){if(controller)controller.abort();controller=new AbortController();$('results').hidden=false;$('state').textContent=lang==='ar'?'جارٍ البحث…':'Searching…';$('list').replaceChildren();$('prev').disabled=$('next').disabled=true;try{let params=new URLSearchParams({q:activeQuery,page,language:$('filter').value,result_type:$('type').value});let response=await fetch('/api/search?'+params,{signal:controller.signal});if(!response.ok)throw Error();let data=await response.json();total=data.total;$('state').textContent=total?(lang==='ar'?`${total} نتيجة`:`${total} results`):(lang==='ar'?'لا توجد نتائج في الفهرس.':'No results in the index.');for(const r of data.results){let card=document.createElement('article');card.className='result';let a=document.createElement('a');try{let u=new URL(r.url);if(!['http:','https:'].includes(u.protocol)||u.username||u.password)continue;a.href=u.href}catch{continue}a.textContent=r.title;a.rel='noopener noreferrer';let u=document.createElement('div');u.className='url';u.textContent=r.url;let p=document.createElement('p');highlight(p,r.snippet,r.matches||[]);card.append(a,u,p);$('list').append(card)}$('page').textContent=String(page);$('prev').disabled=page<=1;$('next').disabled=page*10>=total}catch(e){if(e.name!=='AbortError')$('state').textContent=lang==='ar'?'تعذر إتمام البحث. حاول مجدداً.':'Search unavailable. Please try again.'}}
let timer, suggestionRequest=0;$('query').oninput=()=>{clearTimeout(timer);const input=$('query').value, id=++suggestionRequest;$('suggestions').replaceChildren();if(input.trim().length<2)return;timer=setTimeout(async()=>{try{let response=await fetch('/api/suggest?'+new URLSearchParams({q:input}));let data=await response.json();if(id!==suggestionRequest)return;for(let word of data.suggestions){let b=document.createElement('button');b.type='button';b.textContent=word;b.onclick=()=>{$('query').value=input.replace(/[^\s]+$/,word);$('suggestions').replaceChildren();$('form').requestSubmit()};$('suggestions').append(b)}}catch{}},200)};

// Address-bar integrations pass plain query text; never inject it as markup.
const initial = new URLSearchParams(location.search);
if (initial.get('lang') === 'ar') { lang = 'ar'; translate(); }
const initialQuery = initial.get('q');
if (initialQuery && Array.from(initialQuery).length <= 500) {
  $('query').value = initialQuery;
  $('form').requestSubmit();
}

function highlight(node,text,spans){const chars=Array.from(text);let at=0;for(const [start,end] of spans){if(start<at||end>chars.length||end<=start)continue;node.append(document.createTextNode(chars.slice(at,start).join('')));let mark=document.createElement('mark');mark.textContent=chars.slice(start,end).join('');node.append(mark);at=end}node.append(document.createTextNode(chars.slice(at).join('')))}
