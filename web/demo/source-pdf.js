"use strict";

(() => {

const pdfDialog=el("dialog",undefined,"source-pdf-dialog");pdfDialog.id="source-pdf-dialog";
const pdfHeader=el("header"),pdfTitle=el("h2","PDF 원문"),pdfClose=el("button",undefined,"icon-button");
const closeIcon=el("i");closeIcon.dataset.lucide="x";pdfClose.append(closeIcon);pdfClose.title="원문 닫기";pdfClose.setAttribute("aria-label","원문 닫기");pdfClose.onclick=()=>pdfDialog.close();
pdfHeader.append(pdfTitle,pdfClose);
const pdfToolbar=el("div",undefined,"source-pdf-toolbar");
function pdfTool(icon,title,action){const button=el("button",undefined,"icon-button"),i=el("i");i.dataset.lucide=icon;button.append(i);button.title=title;button.setAttribute("aria-label",title);button.onclick=action;return button;}
const pdfState={request:0,run:null,event:null,page:1,total:0,zoom:1,book:null};
const pdfPrevious=pdfTool("chevron-left","이전 페이지",()=>loadSourcePage(pdfState.page-1));
const pdfNext=pdfTool("chevron-right","다음 페이지",()=>loadSourcePage(pdfState.page+1));
const pdfPage=el("input");pdfPage.type="number";pdfPage.min=1;pdfPage.setAttribute("aria-label","PDF 페이지");
pdfPage.onchange=()=>{const page=Number(pdfPage.value);if(Number.isInteger(page)&&page>=1&&page<=(pdfState.book?.pages||pdfState.total))loadSourcePage(page+(pdfState.book?.offset||0));else pdfPage.value=pdfState.book?pdfState.page-pdfState.book.offset:pdfState.page;};
const pdfTotal=el("span"),pdfOriginal=el("a","원본 PDF");pdfOriginal.target="_blank";pdfOriginal.rel="noopener";
const pdfReturn=pdfTool("locate-fixed","선택 문장으로 돌아가기",()=>loadSourcePage(pdfState.event.pdf_page));
pdfToolbar.append(pdfPrevious,pdfPage,pdfTotal,pdfNext,pdfReturn,
  pdfTool("zoom-out","축소",()=>{pdfState.zoom=Math.max(.5,pdfState.zoom-.2);sizeSourcePage();}),
  pdfTool("zoom-in","확대",()=>{pdfState.zoom=Math.min(3,pdfState.zoom+.2);sizeSourcePage();}),pdfOriginal);
const pdfStatus=el("p",undefined,"source-pdf-status");pdfStatus.setAttribute("role","status");
const pdfQuote=el("blockquote",undefined,"source-pdf-quote");
const pdfViewport=el("div",undefined,"source-pdf-viewport"),pdfSheet=el("div",undefined,"source-pdf-sheet"),pdfImage=el("img");
pdfImage.alt="선택한 원문 PDF 페이지";pdfSheet.append(pdfImage);pdfViewport.append(pdfSheet);
pdfDialog.append(pdfHeader,pdfToolbar,pdfStatus,pdfQuote,pdfViewport);document.body.append(pdfDialog);
pdfDialog.addEventListener("close",()=>{pdfState.request++;pdfImage.removeAttribute("src");});

function sizeSourcePage(){pdfSheet.style.width=Math.max(240,(pdfViewport.clientWidth-32)*pdfState.zoom)+"px";}
async function openSourcePdf(event){
  pdfState.run=state.run;pdfState.event=event;pdfState.zoom=1;pdfState.book=null;
  pdfTitle.textContent=(event.source==="base"?"교과서":"논문")+" · 원문 근거";
  pdfQuote.textContent=event.quote;pdfOriginal.href=`/api/runs/${pdfState.run}/source-pdf?source=${event.source}#page=${event.pdf_page}`;
  if(!pdfDialog.open)pdfDialog.showModal();icons();await loadSourcePage(event.pdf_page);
}
async function loadSourcePage(page){
  page=Number(page);
  const request=++pdfState.request,run=pdfState.run,event=pdfState.event;
  pdfStatus.textContent="원문 페이지 확인 중…";pdfSheet.hidden=true;pdfPrevious.disabled=true;pdfNext.disabled=true;
  const params=new URLSearchParams({source:event.source,page});
  if(page===Number(event.pdf_page)){
    if(event.event_id)params.set("event_id",event.event_id);
    else if(event.knowledge_id)params.set("knowledge_id",event.knowledge_id);
  }
  try{
    const meta=await api(`/api/runs/${run}/source-page?${params}`);
    if(request!==pdfState.request||!pdfDialog.open)return;
    pdfState.page=page;pdfState.total=meta.page_count;pdfPage.max=meta.page_count;pdfPage.value=page;pdfTotal.textContent="/ "+meta.page_count;
    pdfState.book=meta.textbook||null;
    if(meta.textbook&&page===Number(event.pdf_page)&&typeof rememberLibrarySource==='function')rememberLibrarySource(event,meta.textbook);
    if(meta.textbook){const book=meta.textbook;pdfTitle.textContent=book.title+' · 책장에서 다시 펼치기';pdfPage.max=book.pages;pdfPage.value=book.page;pdfTotal.textContent='/ '+book.pages;pdfOriginal.href='/api/library/books/'+book.id+'/pdf#page='+book.page;pdfPrevious.disabled=book.page<=1;pdfNext.disabled=book.page>=book.pages;}
    else{pdfPrevious.disabled=page<=1;pdfNext.disabled=page>=meta.page_count;}
    pdfSheet.querySelectorAll(".source-pdf-highlight").forEach(n=>n.remove());
    for(const rect of meta.highlights){
      const mark=el("span",undefined,"source-pdf-highlight");
      Object.assign(mark.style,{left:rect.x*100+"%",top:rect.y*100+"%",width:rect.width*100+"%",height:rect.height*100+"%"});pdfSheet.append(mark);
    }
    pdfStatus.textContent=meta.match_status==="matched"?"선택한 문장을 원문에서 확인했습니다.":
      meta.match_status==="page_only"?"주변 페이지입니다. 선택 문장 위치로 돌아갈 수 있습니다.":
      "원문 페이지는 찾았지만 문장 위치를 정확히 대응하지 못했습니다. 강조 없이 원문을 표시합니다.";
    pdfSheet.dataset.matchStatus=meta.match_status;
    pdfImage.onload=()=>{if(request!==pdfState.request||!pdfDialog.open)return;pdfSheet.hidden=false;sizeSourcePage();pdfViewport.scrollTop=0;
      const highlight=pdfSheet.querySelector(".source-pdf-highlight");if(highlight)pdfViewport.scrollTop=Math.max(0,highlight.offsetTop-80);};
    pdfImage.onerror=()=>{if(request===pdfState.request)pdfStatus.textContent="PDF 페이지 이미지를 불러오지 못했습니다. 원본 PDF 링크로 확인해 주세요.";};
    pdfImage.src=`/api/runs/${run}/source-page/image?source=${event.source}&page=${page}`;
  }catch(error){if(request===pdfState.request)pdfStatus.textContent="원문을 열 수 없습니다: "+error.message;}
}
new ResizeObserver(()=>{if(pdfDialog.open)sizeSourcePage();}).observe(pdfViewport);
window.openSourcePdf=openSourcePdf;
})();
