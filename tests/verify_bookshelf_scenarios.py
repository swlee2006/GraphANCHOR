import argparse,json,pathlib,sys
parser=argparse.ArgumentParser(description='Same-paper bookshelf scenario walkthrough; developer diagnostics, not a participant study.')
parser.add_argument('--manifest',type=pathlib.Path,required=True);parser.add_argument('--url',default='http://127.0.0.1:8765');parser.add_argument('--output',type=pathlib.Path,required=True);parser.add_argument('--chrome');args=parser.parse_args()
cases=json.loads(args.manifest.read_text());cases=cases.get('cases',[]) if isinstance(cases,dict) else cases
from playwright.sync_api import sync_playwright
out=args.output;out.mkdir(parents=True,exist_ok=True)
records=[]
with sync_playwright() as pw:
 browser=pw.chromium.launch(**(dict(executable_path=args.chrome) if args.chrome else {}),headless=True)
 for idx,case in enumerate(cases):
  run=case['run_id'];p=browser.new_page(viewport=dict(width=1440,height=1000));errors=[];p.on('pageerror',lambda e:errors.append(str(e)))
  p.goto(args.url.rstrip('/')+'/kg?run='+run);p.wait_for_function('eventUI.result?.claims.length>0',timeout=60000);p.wait_for_timeout(1000)
  core=p.evaluate('Object.fromEntries(eventUI.cy.nodes().filter(n=>n.data("kind")!=="support-space").map(n=>[n.id(),n.position()]))')
  p.locator('#reading-support-overlay').check();p.locator('#reading-support-overlay').uncheck();p.locator('#reading-support-overlay').check();p.wait_for_timeout(100)
  assert core==p.evaluate('Object.fromEntries(eventUI.cy.nodes().filter(n=>n.data("kind")!=="support-space").map(n=>[n.id(),n.position()]))')
  p.locator('.workspace-core-item').first.click();p.wait_for_timeout(800)
  snapshot=dict(run=run,core_positions=core,claims=p.evaluate('eventUI.result.claims.map(c=>[c.proposition_id,c.quote])'),support=p.evaluate('readingSupport.projection.parts.length'),errors=errors)
  if idx==0 and snapshot['support']:
   p.locator('#reading-evidence-compare').click();p.wait_for_function('sharedReadingComparison.active&&sourceUI.result!==null');p.wait_for_timeout(800)
   assert core==p.evaluate('Object.fromEntries(eventUI.cy.nodes().filter(n=>n.data("kind")!=="support-space").map(n=>[n.id(),n.position()]))')
   snapshot['comparison_sources']=p.locator('#comparison-reading-sources .comparison-reading-source').count();assert snapshot['comparison_sources']>0
   p.evaluate('returnToSharedReading()');p.wait_for_timeout(200)
   # Clicking a blue region should open its exact evidence in the inspector.
   hit=p.evaluate('eventUI.supportAreaHits.find(h=>h.box.x1>=0&&h.box.y1>=0&&h.box.x2<eventUI.cy.width()&&h.box.y2<eventUI.cy.height())')
   if hit:
    box=p.locator('#event-graph').bounding_box();h=hit['box'];p.mouse.click(box['x']+(h['x1']+h['x2'])/2,box['y']+(h['y1']+h['y2'])/2);p.wait_for_timeout(500)
    snapshot['blue_click_stayed_in_map']=p.evaluate('!sharedReadingComparison.active');assert snapshot['blue_click_stayed_in_map']
   source=p.locator('[data-preparation-id] .source-pdf-button').first
   if source.count():
    source.click();p.wait_for_timeout(600);snapshot['pdf_dialog']=p.locator('.source-pdf-dialog[open]').count()
  p.screenshot(path=str(out/(str(idx)+'.png')),full_page=False);assert not errors,errors;records.append(snapshot);p.close()
 browser.close()
assert all(r['claims']==records[0]['claims'] for r in records)
common=set.intersection(*(set(r['core_positions']) for r in records));delta=max(abs(records[0]['core_positions'][k][axis]-r['core_positions'][k][axis]) for r in records for k in common for axis in ['x','y'])
result=dict(cases=records,common_core_nodes=len(common),maximum_coordinate_difference=delta,method='Developer scenario walkthrough, not a participant study. Core positions are model-space coordinates.')
(out/'walkthrough.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(dict(cases=len(records),common_nodes=len(common),maximum_coordinate_difference=delta)),flush=True)
