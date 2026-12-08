"""Student reading tasks on three saved cases; no model requests or participant claims."""
import argparse
import json
from pathlib import Path
import time
from playwright.sync_api import sync_playwright

SCENARIOS=[(1,'The situation was different','지연 검사 결과를 읽고 인출·기억 유지의 배경과 실제 실험 조건을 확인한다.'),(2,'HNH nuclease','가닥별 절단 결과를 읽고 일반적인 서열 인식 원리와 실제 돌연변이·절단 실험을 확인한다.'),(3,'We conclude','카페인의 기억 공고화 결론을 읽고 기억 과정과 학습 후 투여·측정 조건을 구분한다.')]


def main():
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8765');p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    records=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
        for n,phrase,scenario in SCENARIOS:
            page=browser.new_page(viewport=dict(width=1440,height=1050));errors=[];posts=[];popups=[]
            page.on('pageerror',lambda e:errors.append(str(e)));page.on('popup',lambda popup:popups.append(popup.url))
            def guard(route):
                if route.request.method=='POST':posts.append(route.request.url);route.abort()
                else:route.continue_()
            page.route('**/api/**',guard);started=time.perf_counter()
            page.goto(a.url+f'/kg?run=e3062026-1111-4111-8111-{n:012d}')
            page.wait_for_function('readingSupport.value!==null && eventUI.claimAreaRegions?.length===eventUI.result.claims.length')
            page.wait_for_timeout(150)
            geometry=page.evaluate('''(()=>{const rs=eventUI.claimAreaRegions;const contains=(poly,p)=>{let yes=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a.y>p.y)!==(b.y>p.y)&&p.x<(b.x-a.x)*(p.y-a.y)/(b.y-a.y)+a.x)yes=!yes;}return yes;};let overlaps=0,outside=0;for(const [i,a] of rs.entries()){for(const b of rs.slice(0,i))if(!a.nodeIds.some(id=>b.nodeIds.includes(id))&&GraphAnchorReadingOverlay.intersects(a.points,b.points))overlaps++;for(const id of a.nodeIds){const b=eventUI.cy.getElementById(id).renderedBoundingBox({includeLabels:true});for(const p of [{x:b.x1,y:b.y1},{x:b.x2,y:b.y1},{x:b.x2,y:b.y2},{x:b.x1,y:b.y2}])if(!contains(a.points,p))outside++;}}return {claims:rs.length,minimum_contour_points:Math.min(...rs.map(r=>r.points.length)),unrelated_overlaps:overlaps,label_corners_outside:outside,all_regions_in_view:rs.every(r=>r.points.every(p=>p.x>=-1&&p.y>=-1&&p.x<=eventUI.cy.width()+1&&p.y<=eventUI.cy.height()+1))};})()''')
            assert geometry['minimum_contour_points']==64,geometry
            assert geometry['unrelated_overlaps']==0 and geometry['label_corners_outside']==0 and geometry['all_regions_in_view'],geometry
            assert '명제' not in page.locator('body').inner_text()
            roles=page.evaluate('eventUI.result.claims.map(c=>c.selection_basis?.content_role?.primary)')
            assert all(roles) and 'method' in roles and 'result' in roles,roles
            assert page.locator('.reading-role-heading').count()>=3
            assert page.evaluate('eventUI.result.selection_summary.method')=='paper_content_role_reviewed_selection'
            record=dict(case=n,scenario=scenario,content_roles=roles,load_seconds=round(time.perf_counter()-started,3),geometry=geometry)
            import io
            from PIL import Image
            positions=page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            def blue(raw):return sum(b-r>25 and b-g>4 and b>100 for r,g,b in Image.open(io.BytesIO(raw)).convert('RGB').getdata())
            on=blue(page.locator('#event-graph').screenshot());page.locator('#reading-support-overlay').click();page.wait_for_timeout(100)
            off=blue(page.locator('#event-graph').screenshot());page.locator('#reading-support-overlay').click();page.wait_for_timeout(100)
            record['blue_explanation_pixels_added']=on-off;assert on-off>100
            assert positions==page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            page.screenshot(path=str(a.output/f'case-{n}-overview.png'),full_page=True)
            page.locator('.workspace-core-item').filter(has_text=phrase).first.click();page.wait_for_selector('#reading-support-evidence')
            selected=page.evaluate('eventUI.focusClaim');panel=page.locator('#reading-support-evidence')
            page.wait_for_timeout(100)
            assert page.evaluate('(()=>{const r=eventUI.claimAreaRegions.find(r=>r.claim===eventUI.focusClaim);return r.points.every(p=>p.x>=-1&&p.y>=-1&&p.x<=eventUI.cy.width()+1&&p.y<=eventUI.cy.height()+1);})()'),'Selected enclosure should fit without clipping'
            linked=panel.locator('.reading-figure-button')
            expected_figures=page.evaluate("(()=>{const c=eventUI.result.claims.find(c=>c.event_id===eventUI.focusClaim);return readingSupport.value.knowledge.find(u=>u.id===c.proposition_id).figures.map(f=>f.id)})()")
            actual_figures=[b.get_attribute('data-figure-id') for b in linked.all()]
            assert actual_figures==expected_figures,(actual_figures,expected_figures)
            record['selection_figure_source_highlight']=False
            if linked.count():
                linked.first.click();page.wait_for_selector('#source-pdf-dialog[open] .source-pdf-sheet:not([hidden])')
                assert page.locator('#source-pdf-dialog .source-pdf-highlight').count()>0
                page.get_by_role('button',name='원문 닫기',exact=True).click();record['selection_figure_source_highlight']=True
            record['visible_questions']=sum(x.is_visible() for x in panel.locator('.readiness-preparation-item').all())
            assert 1<=record['visible_questions']<=3
            assert panel.locator('.readiness-additional[open]').count()==0
            record['foundation_questions']=panel.locator('.readiness-preparation-item h5').all_text_contents()
            first=panel.locator('.readiness-preparation-item[data-confirmed=true]').first
            first.locator('.readiness-highlight').first.click();page.wait_for_selector('#source-pdf-dialog[open] .source-pdf-sheet:not([hidden])')
            assert page.locator('#source-pdf-dialog .source-pdf-sheet').get_attribute('data-match-status')=='matched'
            assert page.locator('#source-pdf-dialog .source-pdf-highlight').count()>0
            record['textbook_highlight']=True;page.get_by_role('button',name='원문 닫기',exact=True).click()
            page.locator('#reading-paper-support>summary').click();support=page.locator('.readiness-paper-support-item');assert support.count()>0
            record['paper_roles']=support.locator('.readiness-paper-role').all_text_contents();record['paper_support_count']=support.count()
            support_highlights=[]
            for item in support.all():
                item.locator('.readiness-highlight').click();page.wait_for_selector('#source-pdf-dialog[open] .source-pdf-sheet:not([hidden])')
                status=page.locator('#source-pdf-dialog .source-pdf-sheet').get_attribute('data-match-status');count=page.locator('#source-pdf-dialog .source-pdf-highlight').count()
                support_highlights.append(dict(match=status,rectangles=count));assert status=='matched' and count>0,support_highlights
                page.get_by_role('button',name='원문 닫기',exact=True).click();assert page.evaluate('eventUI.focusClaim')==selected
            record['paper_highlights']=support_highlights
            page.screenshot(path=str(a.output/f'case-{n}-support.png'),full_page=True)
            page.locator('#reading-evidence-compare').click();page.wait_for_function('!eventUI.active && sourceUI.result!==null');assert page.evaluate('sourceUI.reading.params.target')==selected
            page.locator('#comparison-foundation-sources>summary').click()
            compared=page.locator('#comparison-foundation-sources>details').first;compared.locator('summary').click()
            assert compared.locator('.readiness-source blockquote').first.is_visible()
            compared.locator('.readiness-highlight').first.click();page.wait_for_selector('#source-pdf-dialog[open] .source-pdf-sheet:not([hidden])')
            assert page.locator('#source-pdf-dialog .source-pdf-highlight').count()>0
            page.get_by_role('button',name='원문 닫기',exact=True).click();record['new_evidence_in_comparison']=True
            page.locator('#reading-return-context').click();page.wait_for_function('eventUI.active && eventUI.focusClaim!==null');assert page.evaluate('eventUI.focusClaim')==selected
            record['comparison_return']=True
            page.locator('#reading-evidence-propositions').click();page.wait_for_function('propositionUI.active && propositionUI.result!==null');page.locator('#reading-return-context').click();page.wait_for_function('eventUI.active && eventUI.focusClaim!==null');assert page.evaluate('eventUI.focusClaim')==selected
            record['original_return']=True
            page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(200)
            assert not page.evaluate('document.documentElement.scrollWidth>innerWidth+1')
            page.locator('#reading-paper-support>summary').focus();page.locator('#reading-paper-support>summary').press('Enter');assert page.locator('#reading-paper-support').get_attribute('open') is not None
            page.screenshot(path=str(a.output/f'case-{n}-mobile.png'),full_page=True);record['mobile_keyboard']=True
            assert not errors and not posts and not popups,(errors,posts,popups)
            record.update(page_errors=errors,model_requests=posts,new_windows=popups);records.append(record);print(json.dumps(record,ensure_ascii=False),flush=True);page.close()
        browser.close()
    (a.output/'evaluation.json').write_text(json.dumps(dict(method='Developer simulated student reading tasks; not a participant study or independent accuracy benchmark.',cases=records),ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':main()
