"""Check the integrated proposition map on saved cases without model requests."""
import argparse
import json
from pathlib import Path
import time
import urllib.request
from playwright.sync_api import sync_playwright
from stable_qwen import atomic_json
ROOT=Path(__file__).resolve().parents[1]


def check_pdf(base,href):
    request=urllib.request.Request(base+href.split('#')[0],headers={'Range':'bytes=0-127'})
    with urllib.request.urlopen(request,timeout=30) as response:
        return dict(status=response.status,pdf_signature=response.read(128).startswith(b'%PDF-'))


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--base-url',default='http://127.0.0.1:8765')
    parser.add_argument('--case');parser.add_argument('--chrome',default='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    parser.add_argument('--run-root',type=Path,default=ROOT/'outputs/readiness_demo_20261206/web_fixture');args=parser.parse_args()
    cases=json.loads((ROOT/'configs/readiness_demo_cases_v2.json').read_text())['cases'];records=[]
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chrome,headless=True)
        for case in cases:
            if args.case and args.case!=case['id']:continue
            run=args.run_root/case['run_id']
            if not (run/'analysis/pipeline_status.json').is_file():continue
            out=run/'analysis/browser_evaluation_scope_regions';out.mkdir(parents=True,exist_ok=True)
            page=browser.new_page(viewport=dict(width=1440,height=1000));errors=[];posts=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            def guard(route):
                if route.request.method=='POST':posts.append(route.request.url);route.abort()
                else:route.continue_()
            page.route('**/api/**',guard);started=time.perf_counter()
            page.goto(args.base_url+'/kg?run='+case['run_id']);page.wait_for_function('readingSupport.value !== null',timeout=120000)
            page.wait_for_function('eventUI.claimAreaRegions?.length===eventUI.result.claims.length')
            seconds=round(time.perf_counter()-started,3);value=page.evaluate('readingSupport.value');claims=page.evaluate('eventUI.result.claims')
            page.screenshot(path=str(out/'overview-desktop.png'),full_page=True)
            region_stats=page.evaluate("({reviewed:readingSupport.projection.reviewed,pending:readingSupport.projection.pending,regions:eventUI.supportAreaHits.length,filled:eventUI.supportAreaHits.filter(r=>r.filled).length,annotations:eventUI.supportAreaHits.filter(r=>!r.filled).length})")
            assert region_stats['pending']==0, region_stats
            on_image=page.locator('#event-graph').screenshot()
            page.locator('#reading-support-overlay').click();off_image=page.locator('#event-graph').screenshot();page.locator('#reading-support-overlay').click()
            from PIL import Image
            import io
            def blue_pixels(raw):
                return sum(b-r>25 and b-g>4 and b>100 for r,g,b in Image.open(io.BytesIO(raw)).convert('RGB').getdata())
            blue_added=blue_pixels(on_image)-blue_pixels(off_image)
            if region_stats['filled']:assert blue_added>100,(region_stats,blue_added)
            first=page.locator('.workspace-core-item').first;first.hover();assert page.evaluate('eventUI.previewClaim===eventUI.result.claims[0].event_id')
            before=page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            page.locator('#reading-support-overlay').click();page.locator('#reading-support-overlay').click()
            assert before==page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
            first.click();assert page.locator('#concept-selected-sentence').count()
            page.locator('#reading-support-overview').click();assert page.evaluate('eventUI.focusClaim===null')
            unit_by_id={u['id']:u for u in value['knowledge']};positive_ids={u['id'] for u in value['knowledge'] if u['coverage']['covered']}
            default_positive=[c for c in claims if c['proposition_id'] in positive_ids]
            unit=unit_by_id[default_positive[0]['proposition_id']] if default_positive else next((u for u in value['knowledge'] if u['coverage']['covered']),None)
            evidence=None;book_map=None
            if unit:
                eid=unit['explorer_event_id']
                if not any(c['event_id']==eid for c in claims):
                    await_js='''async id=>{eventUI.pendingTarget=id;await loadEvents();selectConceptClaim(id);}'''
                    page.evaluate(await_js,eid)
                else:page.locator('[data-claim-id="'+eid+'"]').click()
                card=page.locator('#reading-support-evidence');assert card.get_attribute('data-knowledge-id')==unit['id']
                card.locator('summary',has_text='교과서 근거와 위치').first.click()
                evidence=dict(paper_pdf=check_pdf(args.base_url,card.locator('a',has_text='논문 원문 확인').get_attribute('href')),
                    textbook_pdf=check_pdf(args.base_url,card.locator('a',has_text='교과서 원문 확인').first.get_attribute('href')),
                    confirmed_source_spans=page.locator('#concept-selected-sentence [data-support=covered]').count(),functions=[r['function'] for r in unit['coverage']['covered']])
                page.screenshot(path=str(out/'evidence-desktop.png'),full_page=True)
                card.get_by_role('button',name='배경 질문 펼치기',exact=True).click()
                assert page.locator('#event-workspace').is_visible()
                page.locator('#reading-support-evidence summary',has_text='교과서 근거와 위치').first.click()
                page.locator('#reading-support-evidence').get_by_role('button',name='교과서 목차 지도').first.click()
                page.wait_for_function('sourceUI.result&&sourceUI.result.textbook_map&&!eventUI.active',timeout=120000)
                book_map=dict(chapters=page.evaluate('sourceUI.result.textbook_map.chapters.length'))
                page.locator('#event-tab').click();page.wait_for_function('eventUI.active && readingSupport.value !== null')
                page.locator('#reading-support-overview').click()
            page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(400)
            assert page.locator('#event-workspace').is_visible();assert not page.locator('#comparison-summary').is_visible()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            page.screenshot(path=str(out/'overview-mobile.png'),full_page=True)
            assert not errors,errors
            assert not posts,posts
            record=dict(case=case['id'],actual_saved_outputs=True,initial_screen_seconds=seconds,integrated_default_view=True,
                initial_core_claims=len(claims),initial_background_review=region_stats,blue_pixels_added=blue_added,initial_core_claims_with_reviewed_explanation=len(default_positive),all_initial_core_regions_visible=True,
                sentence_hover_and_click=True,overlay_preserves_layout=True,evidence_navigation=evidence,textbook_map=book_map,
                mobile_no_horizontal_overflow=True,page_errors=errors,unexpected_model_posts=posts,
                scope='Selected core claims, not an exhaustive paper inventory. Programmatic target selection may be used for evidence checks; novice discoverability and learner mastery are not measured.')
            atomic_json(run/'analysis/readiness_scope_regions_evaluation.json',record);records.append(record);print(json.dumps(record,ensure_ascii=False),flush=True);page.close()
        browser.close()
    atomic_json(args.run_root.parent/'scope_regions_evaluation_comparison.json',records)


if __name__=='__main__':main()
