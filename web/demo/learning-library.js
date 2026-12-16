"use strict";
// A local bookshelf is the student's reference collection, not a mastery estimate.
const learningLibrary={books:[],runBooks:[],request:0,preflight:null,preflightFile:null};
const shelf=el('section',undefined,'learning-library');shelf.id='learning-library';
const shelfHeading=el('div',undefined,'shelf-heading');
const shelfIntro=el('div');shelfIntro.append(el('div','MY BOOKSHELF','eyebrow'),el('h1','배운 교재를 쌓고, 다음 논문을 펼쳐보세요.'),el('p','공부한 교재를 한 번 추가해 두세요. 논문을 읽다가 필요한 부분을 다시 펼쳐볼 수 있습니다.'));
const addBook=el('button','교재 추가','primary');addBook.type='button';const addIcon=el('i');addIcon.dataset.lucide='book-plus';addBook.prepend(addIcon);shelfHeading.append(shelfIntro,addBook);
const shelfBooks=el('div',undefined,'shelf-books');shelfBooks.setAttribute('aria-label','내가 배운 교재');
const shelfStatus=el('p',undefined,'shelf-status');shelfStatus.setAttribute('role','status');
const archivedShelf=el('details',undefined,'shelf-archived');archivedShelf.append(el('summary','책장에서 뺀 교재'));const archivedBooks=el('div');archivedShelf.append(archivedBooks);archivedShelf.hidden=true;shelf.append(shelfHeading,shelfBooks,shelfStatus,archivedShelf);$('upload-form').before(shelf);
document.querySelector('#upload-screen > .page-heading').hidden=true;
$('textbook-drop').hidden=true;$('textbook-drop').setAttribute('aria-hidden','true');
$('upload-form').classList.add('library-paper-form');
const readHeading=el('h2','이제 읽을 논문');$('upload-form').prepend(readHeading);
const scope=el('p',undefined,'library-paper-scope');readHeading.after(scope);
$('generate-label').textContent='교재 관련성 살펴보기';$('new-run').hidden=true;
const homeLayout=el('div',undefined,'library-home-layout'),paperLaunch=el('section',undefined,'library-paper-launch');
shelf.before(homeLayout);homeLayout.append(shelf,paperLaunch);paperLaunch.append($('upload-form'),$('upload-error'));
const recentReading=document.querySelector('#upload-screen .history');if(recentReading)paperLaunch.append(recentReading);
const preflightPanel=el('section',undefined,'library-preflight');preflightPanel.hidden=true;readHeading.after(preflightPanel);
function clearBookHints(){learningLibrary.preflight=null;learningLibrary.preflightFile=null;preflightPanel.hidden=true;shelfBooks.querySelectorAll('[data-search-state]').forEach(n=>delete n.dataset.searchState);}
function showBookHints(value){
 learningLibrary.preflight=value;learningLibrary.preflightFile=state.files.paper;preflightPanel.replaceChildren();preflightPanel.hidden=false;
 preflightPanel.append(el('h3','다시 펼쳐볼 교재'),el('p','논문의 표현으로 각 교재를 따로 검색했습니다. 후보가 있어도 설명이 확인된 것은 아닙니다. 약한 관련성의 교재도 선택해 검토할 수 있습니다.','preflight-note'));
 for(const row of value.books){
  const book=learningLibrary.books.find(b=>b.id===row.book_id),item=el('div',undefined,'preflight-book'),label=el('label',undefined,'book-layer-switch');
  item.style.setProperty('--book-color',book?.color||'#3578ad');const check=el('input');check.type='checkbox';check.checked=true;check.setAttribute('role','switch');check.dataset.bookId=row.book_id;check.setAttribute('aria-label',row.title+' 분석에 포함');
  const track=el('span',undefined,'switch-track');track.setAttribute('aria-hidden','true');label.append(check,track,el('strong',row.title));
  const status=row.state==='candidates_found'?'관련 후보를 찾았어요':row.state==='limited_candidates'?'일부 관련 표현을 찾았어요':row.state==='unavailable'?'검색을 완료하지 못했어요':'관련성을 아직 확인하지 못했어요';
  item.append(label,el('small',status,'preflight-state'));
  if(row.previews?.length){const details=el('details');details.append(el('summary','후보 위치 확인'));for(const preview of row.previews)details.append(el('p',(preview.heading||'본문')+' · PDF '+preview.page+'쪽'),el('blockquote',preview.excerpt));item.append(details);}
  preflightPanel.append(item);const cover=shelfBooks.querySelector('[data-book-id="'+row.book_id+'"]');if(cover)cover.dataset.searchState=row.state;
 }
 $('generate-label').textContent='선택한 교재로 읽기 지도 만들기';
}
const shelfHome=el('button','내 책장','secondary');shelfHome.type='button';shelfHome.id='library-home';shelfHome.onclick=()=>{toUpload();loadLibrary();};
document.querySelector('.header-actions').prepend(shelfHome);
document.querySelector('.brand').onclick=e=>{e.preventDefault();shelfHome.click();};
const addDialog=el('dialog',undefined,'shelf-dialog');addDialog.id='add-book-dialog';
const form=el('form');const heading=el('h2','배운 교재 추가');const help=el('p','교재는 현재 GraphANCHOR 책장에 보관됩니다. 이후 논문마다 다시 올리지 않아도 됩니다.');
function field(text,input){const label=el('label',text);label.append(input);return label;}
const bookFile=el('input');bookFile.type='file';bookFile.accept='.pdf,application/pdf';bookFile.required=true;
const bookTitle=el('input');bookTitle.maxLength=180;bookTitle.placeholder='예: Campbell Biology, 12th ed.';
const bookCourse=el('input');bookCourse.maxLength=120;bookCourse.placeholder='예: 일반생물학';
const addError=el('p',undefined,'error');addError.setAttribute('role','alert');
const saveBook=el('button','책장에 쌓기','primary');saveBook.type='submit';
const cancelBook=el('button','닫기','secondary');cancelBook.type='button';cancelBook.onclick=()=>addDialog.close();
const actions=el('div',undefined,'shelf-actions');actions.append(cancelBook,saveBook);
form.append(heading,help,field('교재 PDF',bookFile),field('교재 이름 · 선택',bookTitle),field('수강 과목 · 선택',bookCourse),addError,actions);addDialog.append(form);document.body.append(addDialog);
addBook.onclick=()=>{addError.textContent='';addDialog.showModal();};
form.onsubmit=async e=>{e.preventDefault();if(!bookFile.files[0])return;saveBook.disabled=true;saveBook.textContent='교재 보관 중…';addError.textContent='';
 try{const data=new FormData();data.append('pdf',bookFile.files[0]);data.append('title',bookTitle.value);data.append('course',bookCourse.value);
 const saved=await api('/api/library/books',{method:'POST',body:data});addDialog.close();form.reset();clearBookHints();await loadLibrary();toast(saved.already_registered?'이미 책장에 있는 교재입니다.':'교재를 책장에 추가했습니다. 이제 논문만 올려보세요.');}
 catch(error){addError.textContent=error.message;}finally{saveBook.disabled=false;saveBook.textContent='책장에 쌓기';}};
const bookDialog=el('dialog',undefined,'shelf-dialog shelf-book-dialog');bookDialog.id='shelf-book-dialog';document.body.append(bookDialog);
function libraryBookmarks(){try{return JSON.parse(localStorage.getItem('graphanchor.bookmarks.v1')||'{}');}catch{return {};}}
function rememberLibrarySource(source,book){
 try{const saved=libraryBookmarks();saved[book.id]={run:state.run,source,bookPage:book.page,paperName:state.runInfo?.paper_name,claim:typeof eventUI!=='undefined'?eventUI.focusClaim:null};localStorage.setItem('graphanchor.bookmarks.v1',JSON.stringify(saved));}catch{/* Private browsing can disable local storage; reading still works. */}
}
function openShelfBook(book){
 bookDialog.replaceChildren();const close=el('button','닫기','secondary');close.onclick=()=>bookDialog.close();
 const title=el('h2',book.title),course=el('p',book.course||'수강 과목 미등록'),image=el('img');image.src='/api/library/books/'+book.id+'/cover';image.alt=book.title+' 첫 페이지';image.className='shelf-book-preview';
 const open=el('a','교재 원본 펼치기','primary');open.href='/api/library/books/'+book.id+'/pdf';open.target='_blank';open.rel='noopener';
 const edit=el('details'),summary=el('summary','교재 이름·과목 수정'),editForm=el('form'),titleInput=el('input'),courseInput=el('input'),save=el('button','저장','secondary');titleInput.value=book.title;titleInput.required=true;courseInput.value=book.course;save.type='submit';
 editForm.append(field('교재 이름',titleInput),field('수강 과목',courseInput),save);edit.append(summary,editForm);
 editForm.onsubmit=async e=>{e.preventDefault();save.disabled=true;try{const data=new FormData();data.append('title',titleInput.value);data.append('course',courseInput.value);const updated=await api('/api/library/books/'+book.id,{method:'POST',body:data});await loadLibrary();title.textContent=updated.title;course.textContent=updated.course||'수강 과목 미등록';toast('교재 정보를 수정했습니다.');}catch(error){toast(error.message);}finally{save.disabled=false;}};
 bookDialog.append(title,course,image);
 const mark=libraryBookmarks()[book.id];
 if(mark){const last=el('p','최근 펼친 곳 · PDF '+mark.bookPage+'쪽','library-last-place');bookDialog.append(last);open.href+='#page='+mark.bookPage;
 if(mark.run===state.run){const resume=el('button','방금 확인한 근거 다시 펼치기','secondary');resume.type='button';resume.onclick=()=>{bookDialog.close();openSourcePdf(mark.source);};bookDialog.append(resume);}}
 const remove=el('button','책장에서 빼기','secondary');remove.type='button';remove.classList.add('shelf-remove');remove.onclick=async()=>{const data=new FormData();data.append('title',book.title);data.append('course',book.course);data.append('archived','true');remove.disabled=true;try{await api('/api/library/books/'+book.id,{method:'POST',body:data});bookDialog.close();await loadLibrary();toast('책장에서 뺐습니다. 기존 논문의 근거와 원문은 보존됩니다.');if(state.run)await renderLibraryContext();}catch(error){toast(error.message);remove.disabled=false;}};
 bookDialog.append(open,edit,remove,close);bookDialog.showModal();
}
async function loadLibrary(){
 try{const all=(await api('/api/library/books?include_archived=true')).books;learningLibrary.books=all.filter(b=>!b.archived);shelfBooks.replaceChildren();archivedBooks.replaceChildren();archivedShelf.hidden=!all.some(b=>b.archived);
 for(const book of all.filter(b=>b.archived)){const restore=el('button',book.title+' · 책장에 다시 놓기','secondary');restore.onclick=async()=>{const data=new FormData();data.append('title',book.title);data.append('course',book.course);data.append('archived','false');try{await api('/api/library/books/'+book.id,{method:'POST',body:data});await loadLibrary();toast('교재를 책장에 다시 놓았습니다.');}catch(error){toast(error.message);}};archivedBooks.append(restore);}
 for(const [i,book] of learningLibrary.books.entries()){
 const item=el('button',undefined,'shelf-book');item.type='button';item.dataset.bookId=book.id;item.style.setProperty('--book-color',book.color||'#3578ad');item.setAttribute('aria-label',book.title+' · 교재 정보');
 const cover=el('span',undefined,'shelf-book-cover'),icon=el('i');icon.dataset.lucide='book-open';const thumb=el('img');thumb.src='/api/library/books/'+book.id+'/cover';thumb.alt='';thumb.loading='lazy';cover.append(thumb,icon,el('strong',book.title),el('small',book.course||'배운 교재'));
 item.append(cover,el('span',book.title,'shelf-book-title'),el('small',book.course||'교재 PDF · '+book.pages+'쪽'));item.onclick=()=>openShelfBook(book);shelfBooks.append(item);if(learningLibrary.preflight){const hint=learningLibrary.preflight.books.find(r=>r.book_id===book.id);if(hint)item.dataset.searchState=hint.state;}
 }
 if(!learningLibrary.books.length){const empty=el('div',undefined,'shelf-empty'),icon=el('i');icon.dataset.lucide='library-big';empty.append(icon,el('strong','처음 배운 교재부터 놓아보세요.'),el('p','수업에서 사용했거나 스스로 공부한 교재를 추가할 수 있습니다.'));const first=el('button','첫 교재 추가','secondary');first.onclick=()=>addBook.click();empty.append(first);shelfBooks.append(empty);}
 scope.textContent=learningLibrary.books.length?'책장에 쌓인 교재 '+learningLibrary.books.length+'권을 함께 살펴봅니다. 논문 PDF만 추가하세요.':'먼저 배운 교재를 추가해 주세요.';
 shelfStatus.textContent=learningLibrary.books.length?'교재 '+learningLibrary.books.length+'권 · 이 책장의 교재를 논문을 읽는 배경으로 사용합니다.':'';icons();
 }catch(error){shelfStatus.textContent='책장을 불러오지 못했습니다. '+error.message;}}
$('upload-form').addEventListener('submit',async e=>{
 e.preventDefault();e.stopImmediatePropagation();if(!state.files.paper)return;
 if(!learningLibrary.books.length){showError('upload-error','배운 교재를 먼저 책장에 추가해 주세요.');addBook.click();return;}
 const button=$('generate');button.disabled=true;button.setAttribute('aria-busy','true');showError('upload-error','');
 try{
  if(!learningLibrary.preflight||learningLibrary.preflightFile!==state.files.paper){
   clearBookHints();$('generate-label').textContent='교재에서 관련 후보를 찾는 중…';scope.textContent='처음 살펴보는 교재는 준비에 조금 더 걸릴 수 있어요.';
   const data=new FormData();data.append('paper',state.files.paper);data.append('library_books',JSON.stringify(learningLibrary.books.map(b=>b.id)));
   const result=await api('/api/library/relevance',{method:'POST',body:data});showBookHints(result);scope.textContent='교재별 후보를 확인한 뒤 읽기 지도 분석을 시작하세요.';return;
  }
  const selected=[...preflightPanel.querySelectorAll('input:checked')].map(n=>n.dataset.bookId);if(!selected.length)throw new Error('함께 살펴볼 교재를 하나 이상 선택해 주세요.');
  const data=new FormData();data.append('paper',state.files.paper);data.append('library_books',JSON.stringify(selected));data.append('preflight_id',learningLibrary.preflight.preflight_id);data.append('seed_limit',$('seed-limit').value);data.append('scope_units',$('scope-units').value);data.append('knowledge_provider',$('upload-provider').value);
  $('generate-label').textContent='읽기 지도 분석을 시작합니다…';
  const result=await api('/api/runs',{method:'POST',body:data});await openRun({run_id:result.run_id,paper_name:state.files.paper.name,textbook_name:learningLibrary.books.filter(b=>selected.includes(b.id)).map(b=>b.title).join(' · ')});
 }catch(error){showError('upload-error',error.message);}finally{button.disabled=!state.files.paper;button.setAttribute('aria-busy','false');$('generate-label').textContent=learningLibrary.preflight?'선택한 교재로 읽기 지도 만들기':'교재 관련성 살펴보기';}
},true);
$('upload-form').addEventListener('change',e=>{if(e.target.type==='file'&&learningLibrary.preflightFile!==e.target.files?.[0]){clearBookHints();$('generate-label').textContent='교재 관련성 살펴보기';}});
const context=el('div',undefined,'library-reading-context');context.id='library-reading-context';document.querySelector('.graph-heading').after(context);
async function renderLibraryContext(){
 const run=state.run,request=++learningLibrary.request;if(!run)return;context.replaceChildren();
 try{const data=await api('/api/runs/'+run+'/library');if(state.run!==run||request!==learningLibrary.request)return;learningLibrary.runBooks=data.books;GraphAnchorBookLayers.setBooks(data.books);if(data.books.length)$('graph-documents').textContent='이 논문은 아래 교재 '+data.books.length+'권을 기준으로 분석했습니다.';
 const title=el('strong','이 논문과 함께 펼칠 교재');context.append(title);
 if(data.books.length){for(const book of data.books){
 const group=el('div',undefined,'library-book-layer');group.style.setProperty('--book-color',book.color||'#3578ad');
 const label=el('label',undefined,'book-layer-switch'),toggle=el('input'),track=el('span',undefined,'switch-track');toggle.type='checkbox';toggle.setAttribute('role','switch');toggle.checked=!GraphAnchorBookLayers.hidden.has(book.id);toggle.setAttribute('aria-label',book.title+' 설명 표시');track.setAttribute('aria-hidden','true');label.append(toggle,track,el('span',book.title));
 toggle.onchange=()=>{if(toggle.checked)GraphAnchorBookLayers.hidden.delete(book.id);else GraphAnchorBookLayers.hidden.add(book.id);renderConceptInspector();eventUI.paintClaimAreas?.();};
 const result=data.book_states?.find(s=>s.book_id===book.id);
 if(result){
   const count=(result.counts?.confirmed||0)+(result.counts?.partial||0);
   const incomplete=result.status==='failed'||result.status==='partial_review';
   const status=count?(incomplete?'확인된 설명 있음 · 일부 미완료':'확인된 설명 있음'):(incomplete?'분석 미완료':'설명 미확인');
   group.title=incomplete?'완료된 교재 근거를 표시했습니다. 일부 질문은 검토를 완료하지 못했습니다.':count?'이 교재에서 질문 '+count+'개의 설명을 확인했습니다.':'검토 후보에서 설명을 확인하지 못했습니다. 교재 전체에 없다는 뜻은 아닙니다.';
   label.querySelector('span:last-child')?.append(el('small',status,'book-layer-status'));
 }
 const info=el('button','ⓘ','book-layer-info');info.type='button';info.setAttribute('aria-label',book.title+' 교재 정보');info.onclick=()=>openShelfBook(learningLibrary.books.find(b=>b.id===book.id)||book);group.append(label,info);context.append(group);
 }const back=el('button','책장으로','secondary');back.type='button';back.onclick=()=>shelfHome.click();context.append(back);
 const used=new Set(data.books.map(b=>b.id));const extra=learningLibrary.books.filter(b=>!used.has(b.id));
 const removed=data.books.filter(b=>!learningLibrary.books.some(l=>l.id===b.id));if(extra.length||removed.length){const note=el('p',removed.length?'이 지도에서 사용한 교재 중 책장에서 보관한 교재가 있습니다. 분석 당시의 근거는 보존됩니다.':'이 지도는 위에 표시한 교재를 기준으로 합니다. 책장의 다른 교재도 함께 비교할 수 있습니다.','library-context-note');const again=el('button','책장의 모든 교재로 비교','secondary');again.type='button';again.disabled=!learningLibrary.books.length;again.onclick=async()=>{again.disabled=true;try{const next=await api('/api/runs/'+run+'/read-with-library',{method:'POST'});await openRun({run_id:next.run_id,paper_name:state.runInfo.paper_name,textbook_name:learningLibrary.books.map(b=>b.title).join(' · ')});}catch(error){toast(error.message);again.disabled=false;}};context.append(note,again);}
 }
 else if(data.legacy_textbook){const add=el('button','이 논문의 교재를 내 책장에 추가','secondary');add.onclick=async()=>{add.disabled=true;try{await api('/api/runs/'+run+'/library',{method:'POST'});await loadLibrary();await renderLibraryContext();if(typeof readingSupport!=='undefined'){readingSupport.value=await api('/api/runs/'+run+'/paper-readiness');applyReadingSupport();renderConceptInspector();}}catch(error){toast(error.message);add.disabled=false;}};context.append(add);}
 else context.append(el('span','이 분석에는 교재가 연결되어 있지 않습니다.'));
 applyReadingSupport();eventUI.paintClaimAreas?.();
 }catch(error){context.append(el('small','연결된 교재를 확인하지 못했습니다. '+error.message));}}
const libraryBeforeExplore=openGraph;
openGraph=async function(...args){const result=await libraryBeforeExplore(...args);document.title=($('graph-title').textContent||'읽기 지도')+' | GraphANCHOR';await loadLibrary();await renderLibraryContext();return result;};
const libraryBeforeUpload=toUpload;
toUpload=function(...args){const result=libraryBeforeUpload(...args);document.title='GraphANCHOR | 내 책장';loadLibrary();return result;};
loadLibrary();

if(!new URL(location.href).searchParams.get('run'))document.title='GraphANCHOR | 내 책장';
