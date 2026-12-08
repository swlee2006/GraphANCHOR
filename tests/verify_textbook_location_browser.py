"""Direct source-location navigation and native TOC trackpad scrolling."""
from playwright.sync_api import sync_playwright
from pathlib import Path
import argparse
import json
parser=argparse.ArgumentParser();parser.add_argument('--output',type=Path,required=True);args=parser.parse_args();out=args.output;out.mkdir(parents=True,exist_ok=True)
with sync_playwright() as pw:
 b=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless=True);p=b.new_page(viewport=dict(width=1440,height=1050));errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
 p.goto('http://127.0.0.1:8765/kg?run=e3062026-1111-4111-8111-000000000002');p.wait_for_function('readingSupport.value!==null&&eventUI.cy?.scratch("readingNavigation")')
 p.locator('.workspace-core-item').filter(has_text='HNH nuclease').first.click();p.wait_for_timeout(250)
 p.evaluate('window.blueNavigationCy=eventUI.cy');positions=p.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
 def click_source(exclude=None):
  hit=p.evaluate('(exclude)=>eventUI.supportAreaHits.find(h=>h.part.source?.quote&&(!exclude||h.part.source.id!==exclude)&&h.box.x1>10&&h.box.y1>10&&h.box.x2<eventUI.cy.width()-10&&h.box.y2<eventUI.cy.height()-10)',exclude)
  assert hit,'blue hit missing'
  box=p.locator('#event-graph').bounding_box();p.mouse.click(box['x']+(hit['box']['x1']+hit['box']['x2'])/2,box['y']+(hit['box']['y1']+hit['box']['y2'])/2)
  if p.evaluate('eventUI.active'):
   p.wait_for_selector('#event-inspector [data-reading-source-selected=true]');p.wait_for_timeout(100)
   selected=p.locator('#event-inspector [data-reading-source-selected=true]')
   assert selected.locator('blockquote').inner_text()==hit['part']['source']['quote']
   assert selected.evaluate('(node)=>{const q=node.querySelector("blockquote").getBoundingClientRect(),panel=document.getElementById("event-inspector").getBoundingClientRect();return q.top>=panel.top&&q.bottom<=Math.min(panel.bottom,innerHeight)+1;}')
   assert selected.is_visible() and p.evaluate('eventUI.active&&!sharedReadingComparison.active&&eventCanvas.parentNode===sharedReadingComparison.home&&eventUI.cy===blueNavigationCy')
   assert positions==p.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
   selected.locator('.readiness-highlight').click();p.wait_for_selector('#source-pdf-dialog[open] .source-pdf-highlight')
   p.get_by_role('button',name='원문 닫기',exact=True).click()
   print('reading_inspector_source',hit['part']['source']['id']);return hit['part']['source']['id']
  p.wait_for_function('(id)=>sharedReadingComparison.active&&sharedReadingComparison.sourceLocation?.source.id===id',arg=hit['part']['source']['id']);p.wait_for_timeout(400)
  state=p.evaluate('({chapter:textbookMapUI.chapter,section:textbookMapUI.section,expected:comparisonSourceLocation(sharedReadingComparison.sourceLocation.source,sourceUI.result.textbook_map),selected:document.querySelectorAll(".comparison-reading-source[data-selected=true]").length,same:eventUI.cy===blueNavigationCy})')
  assert state['chapter']==state['expected']['chapter']['id'] and state['section']==state['expected']['section']['id'],state
  assert state['same'] and state['selected']==1,state
  assert positions==p.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
  print('source',hit['part']['source']['id'],state['chapter'],state['section']);return hit['part']['source']['id']
 first=click_source()
 p.locator('#reading-evidence-compare').click();p.wait_for_function('sharedReadingComparison.active');p.wait_for_timeout(200)
 first=click_source();second=click_source(first);assert first!=second
 nav=p.locator('#focus-base .textbook-map-chapters');nav.evaluate('(n)=>n.scrollTop=100');pan=p.evaluate('overlayUI.cy.pan()');before=nav.evaluate('(n)=>n.scrollTop');nav.hover();p.mouse.wheel(0,350);p.wait_for_timeout(250);after=nav.evaluate('(n)=>n.scrollTop');assert after>before,(before,after);assert pan==p.evaluate('overlayUI.cy.pan()')
 print('scroll',before,after)
 p.locator('#reading-return-context').click();p.wait_for_timeout(100)
 p.locator('details.workspace-core-list>summary').click();p.locator('.workspace-core-item').filter(has_text='provide bacteria and archaea').first.click();p.wait_for_timeout(200)
 hit=p.evaluate('eventUI.supportAreaHits.find(h=>h.patch&&h.part.source?.quote&&h.box.x1>5&&h.box.y1>5&&h.box.x2<eventUI.cy.width()-5&&h.box.y2<eventUI.cy.height()-5)')
 assert hit,'Anchored blue patch missing'
 box=p.locator('#event-graph').bounding_box();p.mouse.click(box['x']+(hit['box']['x1']+hit['box']['x2'])/2,box['y']+(hit['box']['y1']+hit['box']['y2'])/2)
 p.wait_for_selector('#event-inspector [data-reading-source-selected=true]');assert p.evaluate('eventUI.active&&!sharedReadingComparison.active');assert p.locator('#event-inspector [data-reading-source-selected=true] blockquote').inner_text()==hit['part']['source']['quote'];print('anchored_blue_node_right_inspector',True)

 p.screenshot(path=str(out/'comparison.png'),full_page=True)
 print('errors',errors);assert not errors
 (out/'evaluation.json').write_text(json.dumps(dict(method='Developer simulated Cas9 source-location tasks; not a participant study.',reading_blue_stays_in_map_and_shows_right_inspector=True,comparison_blue_opens_left_location=True,anchored_node_blue_patch_click=True,two_different_source_locations=True,same_graph_and_positions=True,trackpad_scroll_before=before,trackpad_scroll_after=after,textbook_graph_did_not_pan=True,page_errors=errors),indent=2)+'\n');b.close()
