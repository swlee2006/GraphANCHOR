"""Task-based simulated student walkthrough; never presented as a human study."""
import argparse
import json
from pathlib import Path
import time
from playwright.sync_api import sync_playwright
from stable_qwen import atomic_json
ROOT=Path(__file__).resolve().parents[1]
CASES=[('psychology_testing',1,'delayed tests','지연 검사에서 시험 효과를 이해하려는 심리학 입문 수강생'),('biology_cas9',2,'HNH','DNA·RNA를 배웠지만 Cas9 가닥별 절단을 처음 읽는 생물학 수강생'),('psychology_caffeine',3,'We conclude','카페인에 익숙하지만 기억 공고화는 처음인 학부생')]


def inspect(page):
    return page.evaluate('''(()=>{
      const regions=eventUI.claimAreaRegions,pairs=[];
      for(let i=0;i<regions.length;i++)for(let j=0;j<i;j++){
        const shared=regions[i].nodeIds.some(id=>regions[j].nodeIds.includes(id));
        if(!shared&&GraphAnchorReadingOverlay.intersects(regions[i].points,regions[j].points))pairs.push([i+1,j+1]);
      }
      const cy=eventUI.cy,labels=cy.nodes().filter(n=>n.data('label'));
      return {unrelated_cluster_overlaps:pairs.length,overlapping_pairs:pairs,core_claims:eventUI.result.claims.length,
        regions:eventUI.supportAreaHits.length,filled_regions:eventUI.supportAreaHits.filter(h=>h.filled).length,
        background_reviewed:readingSupport.projection.reviewed,background_pending:readingSupport.projection.pending,
        minimum_label_font_px:Math.min(...labels.map(n=>parseFloat(n.style('font-size'))*cy.zoom())),
        full_assertions_colored:readingSupport.projection.wholeEvents.size,
        question_intents:(readingSupport.value.knowledge||[]).flatMap(u=>u.preparation||[]).reduce((a,r)=>(a[r.intent||'legacy_definition']=(a[r.intent||'legacy_definition']||0)+1,a),{}),
        supported_knowledge_types:(readingSupport.value.knowledge||[]).flatMap(u=>u.preparation||[]).filter(r=>['confirmed','partial'].includes(r.status)).reduce((a,r)=>(a[r.knowledge_type]=(a[r.knowledge_type]||0)+1,a),{}),
        grounded_adaptive_immunity:(()=>{const n=eventUI.result.nodes.find(n=>n.kind==='concept'&&n.label.toLowerCase()==='adaptive immunity');return !!n&&(readingSupport.projection.nodeIds.has(n.id)||readingSupport.projection.facetNodeIds?.has(n.id)||readingSupport.projection.parts.some(p=>p.conceptIds.includes(n.id)));})(),
        prepared_bubbles:eventUI.supportAreaHits.filter(h=>h.bubble&&h.part.preparationId).length,
        bubble_collisions:eventUI.supportAreaHits.filter(h=>h.bubble).filter((a,i,all)=>all.slice(0,i).some(b=>Math.min(a.box.x2,b.box.x2)>Math.max(a.box.x1,b.box.x1)&&Math.min(a.box.y2,b.box.y2)>Math.max(a.box.y1,b.box.y1))).length,
        bubble_node_overlaps:eventUI.supportAreaHits.filter(h=>h.bubble).filter(a=>cy.nodes().filter(n=>n.data('kind')!=='support-space').some(n=>{const b=n.renderedBoundingBox({includeLabels:true});return Math.min(a.box.x2,b.x2)>Math.max(a.box.x1,b.x1)&&Math.min(a.box.y2,b.y2)>Math.max(a.box.y1,b.y1);})).length};
    })()''')


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--before-url',default='http://127.0.0.1:8765');parser.add_argument('--after-url',default='http://127.0.0.1:8766')
    parser.add_argument('--preserve-baseline-ui',action='store_true',help='Compare the actual saved baseline UI');parser.add_argument('--output',type=Path,default=ROOT/'outputs/readiness_refinement_v2/scenario_evaluation');parser.add_argument('--chrome',default='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True);records=[]
    module=(ROOT/'web/demo/paper-readiness-map.js').read_text();baseline=module.replace('packClusters,intersects','packClusters:()=>({policy:"previous_node_only_layout"}),intersects')
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chrome,headless=True)
        for name,n,phrase,scenario in CASES:
            record=dict(case=name,scenario=scenario,method='Simulated tasks by the developer, not participants. Sentence selection uses visible text, not a known evidence ID.')
            folder=args.output/name;folder.mkdir(exist_ok=True)
            for label,base in [('before',args.before_url),('after',args.after_url)]:
                page=browser.new_page(viewport=dict(width=1440,height=1000));errors=[];posts=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                def guard(route):
                    if route.request.method=='POST':posts.append(route.request.url);route.abort()
                    else:route.continue_()
                page.route('**/api/**',guard)
                if label=='before' and not args.preserve_baseline_ui:
                    page.route('**/assets/paper-readiness-map.js',lambda route:route.fulfill(body=baseline,content_type='application/javascript'))
                    old_regions=(ROOT/'web/demo/reading-workspace.js').read_text().replace('const pad=Math.min(16,4+12*cy.zoom()),all=[];','const pad=16,all=[];')
                    page.route('**/assets/reading-workspace.js',lambda route:route.fulfill(body=old_regions,content_type='application/javascript'))
                started=time.perf_counter();page.goto(base+f'/kg?run=e3062026-1111-4111-8111-{n:012d}');page.wait_for_function('readingSupport.value!==null && eventUI.claimAreaRegions?.length===eventUI.result.claims.length');page.wait_for_timeout(150)
                overview=inspect(page);overview['load_seconds']=round(time.perf_counter()-started,3)
                page.screenshot(path=str(folder/(label+'-overview.png')),full_page=True)
                # Student selects an important result/method from its visible wording.
                choice=page.locator('.workspace-core-item').filter(has_text=phrase).first
                task=dict(sentence_discoverable=choice.count()>0)
                if choice.count():
                    choice.hover();task['hover_maps_sentence']=page.evaluate('eventUI.previewClaim!==null');choice.click()
                    card=page.locator('#reading-support-evidence');task['selection_opens_evidence']=card.count()>0
                    task['selected_font_px']=round(inspect(page)['minimum_label_font_px'],2)
                    if card.count():
                        task['prepared_backgrounds']=card.locator('[data-confirmed=true]').count();task['status']=card.get_attribute('data-status');task['explained_spans']=page.locator('#concept-selected-sentence [data-support=covered]').count()
                        task['limitations_visible']=card.locator('.readiness-limitation').count()>0
                        task['source_to_target_bridges']=card.locator('.readiness-bridge').count()
                        evidence=card.locator('[data-confirmed=true] details, details').first
                        task['textbook_evidence_available']=evidence.count()>0
                        if evidence.count():
                            evidence.locator('summary').click()
                            quotes=evidence.locator('blockquote');task['source_quote_count']=quotes.count();task['source_quote_visible']=quotes.count()>0 and all(quotes.nth(i).is_visible() for i in range(quotes.count()))
                            task['pdf_link_available']=evidence.get_by_role('link',name='교과서 원문 확인').count()>0
                            task['clicks_to_textbook_quote']=2
                        page.screenshot(path=str(folder/(label+'-selected-evidence.png')),full_page=True)
                    task['background_expansion_stays_in_map']=page.locator('#event-workspace').is_visible()
                task['unexpected_model_requests']=len(posts);task['page_errors']=errors
                page.locator('#reading-support-overview').click();page.wait_for_timeout(100)
                positions=page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])');page.locator('#reading-support-overlay').click();page.locator('#reading-support-overlay').click()
                task['overlay_preserves_positions']=positions==page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
                if label=='after':
                    page.evaluate('async()=>{eventUI.coreLimit=12;eventUI.target="";await loadEvents();}')
                    page.wait_for_timeout(100)
                    task['expanded_twelve_claims']=inspect(page)
                    assert task['expanded_twelve_claims']['unrelated_cluster_overlaps']==0
                    page.locator('#reading-support-overview').click()
                    page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(300)
                    task['mobile_horizontal_overflow']=page.evaluate('document.documentElement.scrollWidth>innerWidth+1')
                    button=page.locator('.workspace-core-item').filter(has_text=phrase).first
                    if button.count():button.focus();button.press('Enter');task['mobile_keyboard_selection']=page.locator('#concept-selected-sentence').count()>0
                    page.screenshot(path=str(folder/'after-mobile.png'),full_page=True)
                record[label]=dict(overview=overview,task=task)
                page.close()
            records.append(record);print(json.dumps(record,ensure_ascii=False),flush=True)
        browser.close()
    atomic_json(args.output/'comparison.json',dict(method='Simulated student scenarios; not a user study or an accuracy benchmark.',cases=records))


if __name__=='__main__':main()
