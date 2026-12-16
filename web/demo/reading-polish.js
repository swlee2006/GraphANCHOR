"use strict";
// Content first: familiar selection controls, a single fit action, details on demand.
const displayOptions=el('fieldset',undefined,'reading-display-options');
const displayLegend=el('legend','지도 표시','visually-hidden');displayOptions.append(displayLegend,supportToggle,paperRelationsOption);
eventFit.remove();eventControls.prepend(displayOptions);eventControls.append(supportBack);
supportHint.remove();supportScope.append(eventStatus);
readingCaption.textContent='교재별 색은 설명이 확인된 위치입니다. 면적은 준비도 점수가 아닙니다.';
const compareNavigation=modes.querySelector('[data-focus-view="compare"]');if(compareNavigation)compareNavigation.textContent='교재와 비교';modes.prepend(eventTab);
const shelfHero=document.querySelector('.shelf-heading h1');if(shelfHero)shelfHero.textContent='내가 배운 교재';
const shelfDescription=document.querySelector('.shelf-heading p');if(shelfDescription)shelfDescription.textContent='책장에 교재를 놓아두고, 논문을 읽다가 필요한 부분을 다시 펼쳐보세요.';
const frameActions=document.querySelector('.graph-heading-actions');
if(frameActions){const summary=el('details',undefined,'workspace-file-actions'),label=el('summary');label.title='이미지·분석 파일 저장';label.setAttribute('aria-label','이미지·분석 파일 저장');const i=el('i');i.dataset.lucide='ellipsis';label.append(i);summary.append(label);const menu=el('div');while(frameActions.firstChild)menu.append(frameActions.firstChild);summary.append(menu);frameActions.append(summary);document.addEventListener('pointerdown',event=>{if(!summary.contains(event.target))summary.open=false;});summary.addEventListener('keydown',event=>{if(event.key==='Escape'){summary.open=false;label.focus();}});}
const previousApplyPolish=applyReadingSupport;
applyReadingSupport=function(...args){const result=previousApplyPolish(...args);const labels=eventLegend.querySelectorAll('span');if(labels[0]){labels[0].lastChild.textContent='논문 내용';labels[0].title='붉은 영역은 핵심 문장, 무채색은 논문의 개념과 관계입니다.';}if(labels[1]){labels[1].lastChild.textContent='교재 근거 · 문장 번호 옆 점';labels[1].title='문장 번호 옆 점을 보고 근거가 있는 문장을 찾으세요. 확대하면 교재가 설명하는 위치가 표시됩니다.';}return result;};
// Escape provides a predictable way to leave transient menus, without losing reading context.
document.addEventListener('keydown',event=>{if(event.key==='Escape')document.querySelectorAll('.workspace-file-actions[open]').forEach(menu=>menu.open=false);});
icons();
