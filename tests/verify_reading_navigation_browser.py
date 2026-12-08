"""Three saved-case navigation tasks; developer simulation, no model calls."""
import argparse
import io
import json
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright

SCENARIOS=[(1,'The situation was different'),(2,'HNH nuclease'),(3,'We conclude')]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--url',default='http://127.0.0.1:8765')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    records=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
        for case,phrase in SCENARIOS:
            page=browser.new_page(viewport=dict(width=1440,height=1050));errors=[];posts=[];popups=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('popup',lambda popup:popups.append(popup.url))
            def guard(route):
                if route.request.method=='POST':posts.append(route.request.url);route.abort()
                else:route.continue_()
            page.route('**/api/**',guard)
            page.goto(args.url+f'/kg?run=e3062026-1111-4111-8111-{case:012d}')
            page.wait_for_function('readingSupport.value!==null&&eventUI.cy?.scratch("readingNavigation")===true')
            page.wait_for_timeout(150)
            overview=page.evaluate('({details:eventUI.cy.scratch("readingDetailsVisible"),hidden:eventUI.cy.elements().every(n=>!n.data("label")||Number(n.style("text-opacity"))===0),labels:eventUI.claimLabelHits.length,claims:eventUI.result.claims.length,relationLabels:eventUI.paperRelationHits.length,mini:!document.querySelector(".reading-minimap").hidden})')
            assert not overview['details'] and overview['hidden'] and not overview['relationLabels'] and not overview['mini'],overview
            assert overview['labels']==overview['claims'],overview
            assert '더 알아보기' not in page.locator('body').inner_text()
            roles=page.evaluate('eventUI.result.claims.map(c=>c.selection_basis?.content_role?.primary)')
            first_result=roles.index('result')
            assert all(role=='result' for role in roles[first_result:]),roles
            positions=page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            page.evaluate('window.navigationCy=eventUI.cy')
            page.screenshot(path=str(args.output/f'case-{case}-overview.png'),full_page=True)
            page.locator('.workspace-core-item').filter(has_text=phrase).first.click();page.wait_for_timeout(200)
            assert page.evaluate('eventUI.cy.scratch("readingDetailsVisible")'),case
            mini=page.locator('.reading-minimap canvas');assert mini.is_visible()
            pan=page.evaluate('eventUI.cy.pan()');mini.focus();mini.press('ArrowRight');page.wait_for_timeout(80)
            assert pan!=page.evaluate('eventUI.cy.pan()')
            viewport=page.evaluate('JSON.parse(document.querySelector(".reading-minimap").dataset.viewport)')
            assert abs(viewport['x']-page.evaluate('eventUI.cy.extent().x1'))<.01
            mini.press('Enter');page.wait_for_timeout(100);assert not mini.is_visible()
            page.locator('.workspace-core-item').filter(has_text=phrase).first.click();page.wait_for_timeout(100)
            selected=page.evaluate('eventUI.focusClaim')
            page.locator('#reading-evidence-compare').click()
            page.wait_for_function('sharedReadingComparison.active&&sourceUI.result!==null');page.wait_for_timeout(350)
            assert page.evaluate('eventUI.cy===navigationCy&&eventCanvas.parentNode.id==="focus-paper"')
            assert positions==page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            # A live renderer must contain actual graph pixels, not just our enclosure overlay.
            pixels=page.evaluate('([...eventCanvas.querySelectorAll("canvas[data-id]")].reduce((sum,c)=>sum+[...c.getContext("2d").getImageData(0,0,c.width,c.height).data].filter((v,i)=>i%4===3&&v>0).length,0))')
            assert pixels>500,pixels
            sources=page.locator('#comparison-reading-sources .comparison-reading-source');assert sources.count()>0
            def blue():
                raw=page.locator('#event-graph').screenshot()
                return sum(b-r>25 and b-g>4 and b>100 for r,g,b in Image.open(io.BytesIO(raw)).convert('RGB').getdata())
            on=blue();page.locator('#comparison-paper-overlay').click();page.wait_for_timeout(100);off=blue()
            page.locator('#comparison-paper-overlay').click();assert on-off>100,(on,off)
            assert positions==page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            group=page.locator('#comparison-reading-sources>details').first
            if group.get_attribute('open') is None:group.locator('summary').click()
            page.locator('#comparison-reading-sources .comparison-source-location').first.click();page.wait_for_timeout(100)
            assert page.locator('#focus-base .textbook-map-context').first.inner_text().startswith('선택한 내용의 원문 근거')
            # Re-open if the source group collapsed when moving to a chapter.
            group=page.locator('#comparison-reading-sources>details').first
            if group.get_attribute('open') is None:group.locator('summary').click()
            group.locator('.readiness-highlight').first.click();page.wait_for_selector('#source-pdf-dialog[open] .source-pdf-highlight')
            assert page.locator('#source-pdf-dialog .source-pdf-sheet').get_attribute('data-match-status')=='matched'
            page.get_by_role('button',name='원문 닫기',exact=True).click()
            page.screenshot(path=str(args.output/f'case-{case}-comparison.png'),full_page=True)
            page.locator('#reading-return-context').click();page.wait_for_timeout(200)
            assert page.evaluate('eventUI.active&&eventUI.cy===navigationCy')
            assert page.evaluate('eventUI.focusClaim')==selected
            assert positions==page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            assert page.evaluate('eventUI.cy.renderer().destroyed') is not True
            page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(200)
            assert not page.evaluate('document.documentElement.scrollWidth>innerWidth+1')
            page.locator('#reading-evidence-compare').click();page.wait_for_function('sharedReadingComparison.active');page.wait_for_timeout(250)
            assert not page.evaluate('document.documentElement.scrollWidth>innerWidth+1')
            page.screenshot(path=str(args.output/f'case-{case}-mobile.png'),full_page=True)
            assert not errors and not posts and not popups,(errors,posts,popups)
            record=dict(case=case,content_role_order=roles,overview=overview,same_graph_and_positions=True,live_graph_pixels=pixels,blue_pixels_added=on-off,minimap_keyboard=True,chapter_navigation=True,source_highlight=True,return_to_selection=True,mobile_no_overflow=True,page_errors=errors,model_requests=posts,new_windows=popups)
            records.append(record);print(json.dumps(record,ensure_ascii=False),flush=True);page.close()
        # Open comparison directly, select a sentence through the actual canvas,
        # and return while an outstanding comparison refresh is resolving.
        page=browser.new_page(viewport=dict(width=1440,height=1050));errors=[]
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(args.url+'/kg?run=e3062026-1111-4111-8111-000000000002&view=compare')
        page.wait_for_function('sharedReadingComparison.active&&readingSupport.value!==null')
        page.wait_for_timeout(150)
        page.locator('#focus-paper').locator('..').locator('header button').click();page.wait_for_timeout(150)
        hit=page.evaluate('eventUI.claimLabelHits[0]');box=page.locator('#event-graph').bounding_box()
        page.mouse.click(box['x']+(hit['x1']+hit['x2'])/2,box['y']+(hit['y1']+hit['y2'])/2)
        page.wait_for_function('(id)=>eventUI.focusClaim===id&&sourceUI.reading.params.target===id',arg=hit['claim'])
        assert page.locator('.comparison-selected-sentence').count()==1
        page.evaluate('loadSourceComparison();returnToSharedReading()');page.wait_for_timeout(300)
        assert page.evaluate('eventUI.active&&!sharedReadingComparison.active&&eventCanvas.parentNode===sharedReadingComparison.home')
        assert not errors,errors
        browser.close()
    (args.output/'evaluation.json').write_text(json.dumps(dict(method='Developer simulated student tasks on saved cases; not a usability study or semantic accuracy benchmark.',cases=records,direct_comparison_canvas_selection_and_rapid_return=True),ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':main()
