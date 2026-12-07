"""Verify integrated proposition-map support using explicitly synthetic source data."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys
from playwright.sync_api import sync_playwright
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_paper_readiness import ui_fixture


def integrated_fixture():
    saved=ui_fixture();nodes=[];edges=[];events=[];claims=[]
    for i,unit in enumerate(saved['knowledge']):
        eid=unit['event_ids'][0];quote=unit['quote'];term='Retrieval' if 'Retrieval' in quote else 'recall' if 'recall' in quote else quote.split()[0]
        cid='synthetic-concept-'+str(i);oid='synthetic-outcome-'+str(i)
        args=[dict(role='ARG0',text=term,concept_ids=[cid]),dict(role='ARG1',text='memory',concept_ids=[oid])]
        events.append(dict(event_id=eid,proposition_id=unit['id'],source='paper',quote=quote,pdf_page=1,predicate=dict(text='supports'),arguments=args,knowledge_types=unit['types'],qualifiers=[]))
        for row in unit['coverage']['covered']:
            for part in row['target_parts']:part['event_id']=eid
        nodes.extend([dict(id=eid,event_id=eid,kind='event',source='paper',label='supports'),dict(id=cid,kind='concept',source='paper',label=term,size=32,core_node_ids=[],paper_event_ids=[eid]),dict(id=oid,kind='concept',source='paper',label='memory',size=32,core_node_ids=[],paper_event_ids=[eid])])
        pair=[dict(id='synthetic-edge-'+str(i)+'a',source=cid,target=eid,kind='argument',event_id=eid,role='ARG0',label=''),dict(id='synthetic-edge-'+str(i)+'b',source=eid,target=oid,kind='argument',event_id=eid,role='ARG1',label='')];edges.extend(pair)
        claims.append(dict(event_id=eid,proposition_id=unit['id'],quote=quote,number=i+1,member_event_ids=[eid],paper_event_ids=[eid],background_event_ids=[],focus_node_ids=[eid,cid,oid],focus_edge_ids=[e['id'] for e in pair],background_count=0,selection_basis={}))
    unit=saved['knowledge'][0]
    unit['preparation']=[dict(id='synthetic-preparation',target=unit['id'],status='confirmed',anchor=unit['quote'],label='Recall task conditions',question='What are recall task conditions?',knowledge_type='procedure',explanation='가상 교과서가 과제의 절차를 설명합니다.',limitation='이 논문의 새로운 결과는 설명하지 않습니다.',source=dict(id='synthetic-prepared-source',source='base',quote='Synthetic textbook passage about recall task conditions.',pdf_page=1,heading_path=['Synthetic chapter']))]
    graph=dict(status='complete',revision='synthetic-only',target='',nodes=nodes,edges=edges,events=events,claims=claims,paths=[],definitions={},gap_count=0,
        background_relations=dict(links=[],target_ids=[]),explanation_plan=dict(limitations=[]),selection_summary=dict(available_sentences=len(claims)),
        manifest=dict(models=dict(model='synthetic fixture',archive_sha256='0'*64),counts={},limitations=['Synthetic UI data only.'],selection={},seconds=0),
        reading_scope=dict(categories=[],knowledge_types=[],analyzed_source_counts=dict(paper=4,base=0),reviewed_background_events=0,related_context_events=0,unreviewed_claims=[],default_core_limit=4,background_limit=0,depth=1))
    return graph,saved


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--url',required=True)
    parser.add_argument('--chrome',default='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
    parser.add_argument('--output',type=Path,default=Path('outputs/design-previews/integrated-map'))
    args=parser.parse_args();args.output.mkdir(parents=True,exist_ok=True)
    errors=[];posts=[];graph,saved=integrated_fixture()
    with sync_playwright() as p:
        browser=p.chromium.launch(executable_path=args.chrome,headless=True);page=browser.new_page(viewport=dict(width=1440,height=1050))
        page.on('pageerror',lambda e:errors.append(str(e)))
        def guard(route):
            if route.request.method=='POST':posts.append(route.request.url);route.abort()
            elif '/event-graph?' in route.request.url:route.fulfill(json=graph)
            elif route.request.url.endswith('/paper-readiness'):route.fulfill(json=saved)
            else:route.continue_()
        page.route('**/api/**',guard);page.goto(args.url);page.wait_for_function('readingSupport.value !== null')
        page.wait_for_function('eventUI.claimAreaRegions?.length===4')
        assert page.locator('#event-workspace').is_visible()
        assert page.evaluate("(()=>{const r=eventUI.claimAreaRegions;return r.every((a,i)=>r.slice(0,i).every(b=>a.nodeIds.some(id=>b.nodeIds.includes(id))||!GraphAnchorReadingOverlay.intersects(a.points,b.points)));})()"), 'Unrelated proposition regions must not overlap'
        assert not page.locator('#readiness-workspace').count(), 'No parallel readiness screen'
        assert not page.locator('#readiness-tab').count(), 'No separate readiness tab'
        page.evaluate("document.getElementById('graph-title').textContent='[가상 예시] 통합 명제 지도';const caption=document.createElement('h2');caption.textContent='[가상 예시] 통합 명제 지도';eventScreen.prepend(caption)")
        assert page.evaluate("eventUI.supportAreaHits.some(r=>r.filled && r.part.function==='explains_mechanism')")
        assert page.evaluate("eventUI.supportAreaHits.some(h=>h.bubble&&h.part.preparationId==='synthetic-preparation'&&h.part.types.includes('procedure'))"), 'Unmapped preparation is a typed blue circle'
        assert page.evaluate("(()=>{const h=eventUI.supportAreaHits.find(h=>h.part.preparationId==='synthetic-preparation');return selectReadingBackgroundArea({x:(h.box.x1+h.box.x2)/2,y:(h.box.y1+h.box.y2)/2});})()")
        assert page.locator('[data-preparation-id=synthetic-preparation] details').get_attribute('open') is None
        assert page.locator('[data-preparation-id=synthetic-preparation] .readiness-source blockquote').is_visible()
        page.locator('#reading-support-overview').click()
        positions=page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
        for _ in range(2):page.locator('#reading-support-overlay').click()
        assert positions==page.evaluate('eventUI.cy.nodes().map(n=>[n.id(),n.position()])')
        first=page.locator('.workspace-core-item').first;first.hover();assert page.evaluate('eventUI.previewClaim===eventUI.result.claims[0].event_id')
        page.locator('#event-workspace').screenshot(path=str(args.output/'overview-synthetic.png'))
        first.click();page.wait_for_selector('#reading-support-evidence')
        assert page.locator('#concept-selected-sentence [data-support=covered]').count()
        assert page.evaluate('eventUI.focusClaim===eventUI.result.claims[0].event_id')
        page.locator('#reading-support-evidence .readiness-additional summary').first.click()
        assert page.locator('#reading-support-evidence blockquote').count()
        assert page.locator('#reading-support-evidence .readiness-highlight').first.get_attribute('aria-label')=='교과서 원문 하이라이트 보기'
        assert page.locator('#reading-support-evidence').get_by_text('남는 부분:',exact=False).count()
        page.locator('#event-workspace').screenshot(path=str(args.output/'detail-synthetic.png'))
        # A defined participant never turns its predicate/relation blue.
        assert page.evaluate("!readingSupport.projection.edgeIds.has('synthetic-edge-0a')")
        assert page.evaluate("!readingSupport.projection.nodeIds.has(eventUI.result.events[0].event_id)")
        assert page.evaluate("!readingSupport.projection.nodeIds.has('synthetic-concept-0')"), "General background does not fully explain the participant"
        checks=page.evaluate("""(()=>{const graph=structuredClone(eventUI.result),saved=structuredClone(readingSupport.value),project=GraphAnchorReadingOverlay.project;
          const target=saved.knowledge[0];const other=structuredClone(graph.edges[0]);other.id='unreviewed-shared-use';other.event_id=graph.events[1].event_id;graph.edges.push(other);
          const shared=!project(graph,saved).nodeIds.has('synthetic-concept-0');
          target.quote+=' changed';const stale=project(graph,saved).parts.every(p=>p.claim!==graph.claims[0].event_id);
          return {shared,stale};})()""")
        assert all(checks.values()),checks
        adaptive=page.evaluate("""(()=>{const graph=structuredClone(eventUI.result),saved=structuredClone(readingSupport.value),project=GraphAnchorReadingOverlay.project;
          const c=graph.claims[0],u=saved.knowledge[0],event=graph.events[0],node=graph.nodes.find(n=>n.id==='synthetic-concept-0');
          c.quote=u.quote=event.quote='The system provides adaptive immunity against invading nucleic acids.';
          event.arguments[0].text='adaptive immunity against invading nucleic acids';node.label='adaptive immunity';
          u.coverage.covered=[];u.preparation=[{id:'functional-immunity',target:u.id,status:'confirmed',intent:'what',relation:'defines',anchor:'adaptive immunity',target_span:'adaptive immunity against invading nucleic acids',label:'Adaptive vs innate immunity',knowledge_type:'property',source:{quote:'Synthetic source: specificity and acquired memory.'}}];
          const correct=project(graph,saved),mapped=correct.parts.some(p=>p.preparationId==='functional-immunity'&&p.conceptIds.includes(node.id));
          const localBlue=correct.nodeIds.has(node.id),noPredicate=!correct.nodeIds.has(event.event_id)&&!graph.edges.some(e=>e.event_id===event.event_id&&correct.edgeIds.has(e.id));
          const shared=structuredClone(graph.edges[0]);shared.id='another-immunity-usage';shared.event_id=graph.events[1].event_id;graph.edges.push(shared);
          const guarded=!project(graph,saved).nodeIds.has(node.id)&&!project(graph,saved).facetNodeIds.has(node.id);graph.edges.pop();
          u.preparation[0].status='needs_review';const pending=!project(graph,saved).parts.some(p=>p.claim===c.event_id)&&!project(graph,saved).nodeIds.has(node.id);
          u.preparation[0].status='partial';u.preparation[0].relation='provides_principle';const partial=project(graph,saved).parts.some(p=>p.partialScope&&p.conceptIds.includes(node.id))&&project(graph,saved).facetNodeIds.has(node.id);
          u.preparation[0].target_span='not in this paper';const foreign=!project(graph,saved).parts.some(p=>p.claim===c.event_id);
          return {mapped,localBlue,noPredicate,guarded,pending,partial,foreign};})()""")
        assert all(adaptive.values()),adaptive

        assert page.evaluate("""(()=>{const graph=structuredClone(eventUI.result),saved=structuredClone(readingSupport.value);
          const unit=saved.knowledge[0];unit.coverage.covered=[{target_parts:[{text:'after a delay',role:'ARGM-TMP',event_id:graph.events[0].event_id}],function:'qualifies',scope:'same_scope'}];
          const part=GraphAnchorReadingOverlay.project(graph,saved).parts.find(p=>p.claim===graph.claims[0].event_id&&p.function==='qualifies');
          return part && !part.anchored && part.function==='qualifies' && part.edgeIds.length===0;
        })()"""), 'A condition absent from graph nodes stays an evidence annotation'

        with page.expect_download() as download:
            page.evaluate("document.getElementById('export-png').click()")
        assert download.value.suggested_filename=='GraphANCHOR-reading-map.png'
        page.locator('#reading-support-overview').click();assert page.evaluate('eventUI.focusClaim===null')
        page.set_viewport_size(dict(width=390,height=844));page.wait_for_timeout(400)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        first=page.locator('.workspace-core-item').first;first.focus();assert page.evaluate('eventUI.previewClaim===eventUI.result.claims[0].event_id');first.press('Enter')
        assert page.locator('#reading-support-evidence').count()
        page.locator('#event-workspace').screenshot(path=str(args.output/'mobile-synthetic.png'))
        assert not posts,posts
        assert not errors,errors
        print(json.dumps(dict(synthetic_data=True,integrated_default_view=True,all_core_regions_visible=True,sentence_hover=True,sentence_click_zoom_and_evidence=True,source_quote_highlight=True,definition_does_not_explain_predicate=True,shared_concept_does_not_transfer_support=True,stale_source_not_colored=True,overlay_preserves_layout=True,keyboard_selection=True,mobile_no_horizontal_overflow=True,implicit_model_posts=posts,page_errors=errors)))
        browser.close()


if __name__=='__main__':main()
