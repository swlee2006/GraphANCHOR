"""Real saved student tasks for concise evidence and in-app source highlighting."""
import argparse,json,time
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    p=argparse.ArgumentParser();p.add_argument('--url',default='http://127.0.0.1:8765');p.add_argument('--output',type=Path,required=True);a=p.parse_args();a.output.mkdir(parents=True,exist_ok=True)
    records=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True)
        for n,phrase in [(1,'delayed tests'),(2,'adaptive immunity'),(3,'We conclude')]:
            page=browser.new_page(viewport=dict(width=1440,height=1000));errors=[];posts=[];popups=[]
            page.on('pageerror',lambda e:errors.append(str(e)));page.on('popup',lambda popup:popups.append(popup.url))
            def guard(route):
                if route.request.method=='POST':posts.append(route.request.url);route.abort()
                else:route.continue_()
            page.route('**/api/**',guard)
            page.goto(a.url+f'/kg?run=e3062026-1111-4111-8111-{n:012d}');page.wait_for_function('readingSupport.value!==null')
            page.locator('.workspace-core-item').filter(has_text=phrase).first.click();page.wait_for_selector('#reading-support-evidence')
            selected=page.evaluate('eventUI.focusClaim');card=page.locator('#reading-support-evidence');items=card.locator('.readiness-preparation-item');first=card.locator('.readiness-preparation-item[data-confirmed=true]').first
            record=dict(case=n,questions=items.count(),default_quote_count=card.locator('.readiness-source blockquote').count())
            assert first.locator('h5').inner_text().startswith('Q. ')
            assert first.locator('.readiness-source blockquote').first.is_visible()
            assert first.locator('.readiness-source-location').first.is_visible()
            assert card.locator('.readiness-additional[open]').count()==0
            assert not first.locator('.readiness-bridge').is_visible()
            record['default_long_explanation_hidden']=True
            page.screenshot(path=str(a.output/f'case-{n}-compact.png'),full_page=True)
            first.locator('.readiness-additional summary').click();assert first.locator('.readiness-bridge').is_visible();first.locator('.readiness-additional summary').click()
            record['additional_information_expands']=True;highlight=[]
            buttons=first.locator('.readiness-highlight')
            for i in range(buttons.count()):
                started=time.perf_counter();buttons.nth(i).click();page.wait_for_selector('#source-pdf-dialog[open] .source-pdf-sheet:not([hidden])')
                status=page.locator('#source-pdf-dialog .source-pdf-sheet').get_attribute('data-match-status')
                count=page.locator('#source-pdf-dialog .source-pdf-highlight').count()
                highlight.append(dict(match=status,rectangles=count,seconds=round(time.perf_counter()-started,3)))
                assert status=='matched' and count>0,highlight
                if i==0:page.locator('#source-pdf-dialog').screenshot(path=str(a.output/f'case-{n}-highlight.png'))
                page.get_by_role('button',name='원문 닫기',exact=True).click()
                assert page.evaluate('eventUI.focusClaim')==selected
            record['highlights']=highlight;assert not popups,popups
            page.locator('#reading-evidence-compare').click();page.wait_for_function('!eventUI.active && sourceUI.result!==null')
            assert page.evaluate('sourceUI.reading.params.target')==selected
            page.locator('#reading-return-context').click();page.wait_for_function('eventUI.active && eventUI.focusClaim!==null');assert page.evaluate('eventUI.focusClaim')==selected
            record['comparison_retains_selected_scope']=True
            page.locator('#reading-evidence-propositions').click();page.wait_for_function('propositionUI.active && propositionUI.result!==null')
            assert page.evaluate("(()=>{const p=propositionUI.result.propositions.find(p=>p.proposition_id===propositionUI.paper),c=eventUI.result.claims.find(c=>c.event_id===eventUI.focusClaim),u=readingSupport.value.knowledge.find(u=>u.id===c.proposition_id);const norm=s=>(s||'').normalize('NFKC').replace(/\\s+/g,' ').trim();return p&&(p.proposition_id===u.parent_id||norm(p.quote).includes(norm(c.quote)));})()"), 'Original proposition must match the selected claim'
            page.locator('#reading-return-context').click();page.wait_for_function('eventUI.active && eventUI.focusClaim!==null');assert page.evaluate('eventUI.focusClaim')==selected
            record['original_proposition_retains_context']=True
            page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(200)
            assert not page.evaluate('document.documentElement.scrollWidth>innerWidth+1')
            first=page.locator('#reading-support-evidence .readiness-preparation-item[data-confirmed=true]').first
            first.locator('.readiness-highlight').first.focus();first.locator('.readiness-highlight').first.press('Enter');page.wait_for_selector('#source-pdf-dialog[open] .source-pdf-sheet:not([hidden])');assert page.locator('#source-pdf-dialog .source-pdf-highlight').count()>0
            page.get_by_role('button',name='원문 닫기',exact=True).click();record['mobile_keyboard_highlight']=True
            assert not posts,posts;assert not errors,errors
            record.update(unexpected_model_posts=len(posts),new_windows=len(popups),page_errors=errors)
            records.append(record);print(json.dumps(record,ensure_ascii=False),flush=True);page.close()
        browser.close()
    (a.output/'evaluation.json').write_text(json.dumps(dict(method='Developer simulated student tasks, not a participant study.',cases=records),ensure_ascii=False,indent=2)+'\n')

if __name__=='__main__':main()
