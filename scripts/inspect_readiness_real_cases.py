"""Real saved cases in Chrome: task navigation and PDF traceability, no inference."""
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
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base-url',default='http://127.0.0.1:8765')
    p.add_argument('--case');p.add_argument('--chrome',default='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    p.add_argument('--run-root',type=Path,default=ROOT/'outputs/readiness_demo_20261206/web_fixture')
    args=p.parse_args();cases=json.loads((ROOT/'configs/readiness_demo_cases_v2.json').read_text(encoding='utf-8'))['cases']
    records=[]
    with sync_playwright() as playwright:
        browser=playwright.chromium.launch(executable_path=args.chrome,headless=True)
        for case in cases:
            if args.case and case['id']!=args.case:continue
            run=args.run_root/case['run_id'];status=run/'analysis/pipeline_status.json'
            if not status.is_file() or json.loads(status.read_text()).get('status')!='complete':continue
            out=run/'analysis/browser_evaluation_region_map';out.mkdir(parents=True,exist_ok=True)
            page=browser.new_page(viewport=dict(width=1440,height=1000));errors=[];blocked_posts=[]
            page.on('pageerror',lambda error:errors.append(str(error)))
            def guard(route):
                if route.request.method=='POST':
                    blocked_posts.append(route.request.url);route.abort();return
                route.continue_()
            page.route('**/api/**',guard)
            started=time.perf_counter()
            page.goto(args.base_url+'/kg?run='+case['run_id'])
            page.wait_for_selector('#readiness-detail .readiness-paragraph-choice',timeout=120000)
            load_seconds=round(time.perf_counter()-started,3)
            value=page.evaluate('readinessUI.value')
            flattened=[k for g in value['sections'] for k in g['paragraph_ids']]
            all_present=flattened==[p['id'] for p in value['paragraphs']]
            font=page.evaluate("Math.min(...readinessUI.cy.nodes().filter(n=>['section','paragraph'].includes(n.data('kind'))).map(n=>Number(n.style('font-size').replace('px',''))*readinessUI.cy.zoom()))")
            page.screenshot(path=str(out/'overview-desktop.png'),full_page=True)
            before=page.evaluate('readinessUI.cy.nodes().map(n=>[n.id(),n.position()])')
            page.locator('#readiness-overlay').click();page.locator('#readiness-overlay').click()
            fixed=before==page.evaluate('readinessUI.cy.nodes().map(n=>[n.id(),n.position()])')
            positives=[u for u in value['knowledge'] if u['coverage']['status'] in ('covered','partial')]
            positives.sort(key=lambda u:all(r['function']=='defines_term' for r in u['coverage']['covered']))
            trace=None;explorer=None;textbook_map=None
            if positives:
                unit=positives[0];paragraph=next(p for p in value['paragraphs'] if unit['id'] in p['knowledge_ids'])
                page.evaluate('id=>selectReadiness("paragraph",id)',paragraph['id'])
                card=page.locator('[data-knowledge-id="'+unit['id']+'"]')
                card.locator('summary',has_text='교과서 근거와 위치').first.click()
                page.screenshot(path=str(out/'textbook-evidence-desktop.png'),full_page=True)
                link=card.locator('a',has_text='교과서 원문 확인').first
                trace=dict(target_id=unit['id'],paper_page=unit.get('pdf_page'),support_functions=[r['function'] for r in unit['coverage']['covered']],
                           textbook_pdf=check_pdf(args.base_url,link.get_attribute('href')),
                           target_parts_visible=card.locator('[data-support]').count())
                paper=card.locator('a',has_text='논문 원문 확인').first
                trace['paper_pdf']=check_pdf(args.base_url,paper.get_attribute('href'))
                button=card.locator('button',has_text='배경 질문 펼치기')
                if button.count():
                    button.click();page.wait_for_function('eventUI.result&&eventUI.result.claims.length>0&&eventUI.active',timeout=120000)
                    explorer=dict(visible=page.locator('#event-workspace').is_visible(),target_matches=page.evaluate('eventUI.target')==unit['explorer_event_id'])
                    page.locator('#readiness-tab').click();page.wait_for_selector('#readiness-detail')
                # Test a direct jump from the overview rather than relying on a
                # graph visited by a previous task in this browser session.
                page.evaluate('id=>selectReadiness("paragraph",id)',paragraph['id'])
                card=page.locator('[data-knowledge-id="'+unit['id']+'"]')
                card.locator('summary',has_text='교과서 근거와 위치').first.click()
                button=card.locator('button',has_text='교과서 목차 지도')
                if button.count():
                    button.first.click()
                    page.wait_for_function('sourceUI.result&&sourceUI.result.textbook_map&&!readinessUI.active',timeout=120000)
                    textbook_map=dict(chapters=page.evaluate('sourceUI.result.textbook_map.chapters.length'),selected_unit=page.evaluate('sourceUI.result.selected_textbook_unit_id'))
                    page.screenshot(path=str(out/'textbook-map-desktop.png'),full_page=True)
                    page.locator('#readiness-tab').click()
                    page.wait_for_function('readinessUI.active && readinessUI.value !== null')
            page.evaluate('readinessCollapse.onclick()')
            visible_units=page.evaluate("readinessUI.cy.nodes().filter(n=>n.data('kind')==='knowledge').length")
            assert visible_units==len(value['knowledge'])
            page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(300)
            assert page.locator('#readiness-workspace').is_visible()
            assert not page.locator('#comparison-summary').is_visible()
            page.screenshot(path=str(out/'overview-mobile.png'),full_page=True)
            mobile=page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            record=dict(case=case['id'],actual_saved_outputs=True,initial_screen_seconds=load_seconds,all_source_paragraphs_in_overview=all_present,all_knowledge_glyphs_visible=visible_units==len(value['knowledge']),
                        effective_min_node_font_px=round(font,2),overlay_preserves_layout=fixed,evidence_navigation=trace,background_explorer=explorer,
                        textbook_map=textbook_map,mobile_no_horizontal_overflow=mobile,unexpected_model_posts_blocked=blocked_posts,page_errors=errors,
                        interpretation='Automated navigation/traceability check. Known target IDs are selected programmatically; novice discoverability is assessed separately, not measured by this script.')
            atomic_json(run/'analysis/readiness_region_map_evaluation.json',record);records.append(record)
            print(json.dumps(record,ensure_ascii=False),flush=True);page.close()
        browser.close()
    atomic_json(args.run_root.parent/'region_map_evaluation_comparison.json',records)


if __name__=='__main__':main()
