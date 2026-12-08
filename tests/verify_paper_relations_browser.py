"""Student tasks: inspect a paper relationship, verify both quotes, return to map."""
import argparse,json,time
from pathlib import Path
from playwright.sync_api import sync_playwright

def main():
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8765');p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True);records=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
        for n in range(1,4):
            page=browser.new_page(viewport=dict(width=1440,height=1050));errors=[];posts=[];page.on('pageerror',lambda e:errors.append(str(e)))
            def guard(route):
                if route.request.method=='POST':posts.append(route.request.url);route.abort()
                else:route.continue_()
            page.route('**/api/**',guard);page.goto(a.url+f'/kg?run=e3062026-1111-4111-8111-{n:012d}')
            page.wait_for_function('readingSupport.value!==null && eventUI.cy?.scratch("readingNavigation")===true')
            page.wait_for_timeout(100)
            assert page.evaluate('eventUI.paperRelationHits.length')==0
            # Inspect a reviewed pair before testing the detail-level label hit target.
            page.evaluate('openPaperRelation(eventUI.result.paper_relations.relations[0].id)')
            page.wait_for_function('eventUI.paperRelationHits.length>0')
            data=page.evaluate('({packing:eventUI.clusterPacking,review:eventUI.result.paper_relations,claims:eventUI.result.claims.map(c=>({id:c.proposition_id,event:c.event_id}))})')
            assert data['packing'].get('relations',0)>0,data['packing']
            assert data['review']['reviewed_pairs']+data['review'].get('unassessed_pairs',0)==len(data['claims'])*(len(data['claims'])-1)//2
            positions=page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            page.locator('#paper-relations-toggle').click();page.wait_for_timeout(80);assert page.evaluate('eventUI.paperRelationHits.length')==0
            assert positions==page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            page.locator('#paper-relations-toggle').click();page.wait_for_timeout(100)
            hit=page.evaluate('eventUI.paperRelationHits.find(h=>eventUI.result.paper_relations.relations.find(r=>r.id===h.id)?.direction!=="none")||eventUI.paperRelationHits[0]')
            box=page.locator('#event-graph').bounding_box();page.mouse.click(box['x']+(hit['x1']+hit['x2'])/2,box['y']+(hit['y1']+hit['y2'])/2)
            page.wait_for_function('(id)=>paperRelationUI.selected===id',arg=hit['id'])
            detail=page.locator(f'[data-paper-relation="{hit["id"]}"]');assert detail.get_attribute('open') is not None
            detail.get_by_role('button',name='지도에서 함께 보기').click();page.wait_for_timeout(100)
            inside=page.evaluate('(()=>{const r=eventUI.result.paper_relations.relations.find(r=>r.id===paperRelationUI.selected);return eventUI.claimAreaRegions.filter(g=>eventUI.result.claims.some(c=>c.event_id===g.claim&&[r.left,r.right].includes(c.proposition_id))).every(g=>g.points.every(p=>p.x>=-1&&p.y>=-1&&p.x<=eventUI.cy.width()+1&&p.y<=eventUI.cy.height()+1));})()')
            assert inside,'Both sentence enclosures should fit'
            assert detail.locator('.paper-relation-evidence blockquote').count()==2
            for row in detail.locator('.paper-relation-evidence').all():
                row.get_by_role('button').click();page.wait_for_selector('#source-pdf-dialog[open] .source-pdf-sheet:not([hidden])')
                assert page.locator('#source-pdf-dialog .source-pdf-highlight').count()>0
                page.get_by_role('button',name='원문 닫기',exact=True).click()
            page.screenshot(path=str(a.output/f'case-{n}-relation.png'),full_page=True)
            page.locator('#reading-support-overview').click();page.wait_for_function('eventUI.focusClaim===null');assert page.evaluate('paperRelationUI.selected') is None
            page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(150);assert not page.evaluate('document.documentElement.scrollWidth>innerWidth+1')
            first=page.locator('#reading-paper-relations summary').first;first.focus();first.press('Enter');assert first.locator('..').get_attribute('open') is not None
            assert not errors and not posts,(errors,posts)
            records.append(dict(case=n,reviewed_pairs=data['review']['reviewed_pairs'],unassessed_pairs=data['review'].get('unassessed_pairs',0),relations=len(data['review']['relations']),packing=data['packing'],toggle_preserves_positions=True,graph_label_click=True,two_source_highlights=True,pair_fits=True,mobile_keyboard=True,page_errors=errors,model_requests=posts));print(json.dumps(records[-1],ensure_ascii=False),flush=True);page.close()
        browser.close()
    (a.output/'evaluation.json').write_text(json.dumps(dict(method='Developer-simulated tasks, not participants or validated semantic accuracy.',cases=records),ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
