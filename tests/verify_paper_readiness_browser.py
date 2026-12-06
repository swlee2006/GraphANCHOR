"""Interactive browser checks using explicitly synthetic API data, no model calls."""
import argparse
import json
from pathlib import Path
import sys

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_paper_readiness import ui_fixture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--chrome", default="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    parser.add_argument("--output", type=Path, default=Path("outputs/design-previews"))
    args = parser.parse_args();args.output.mkdir(parents=True, exist_ok=True)
    errors, requests = [], []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome, headless=True)
        page = browser.new_page(viewport=dict(width=1440, height=1050))
        page.on("pageerror", lambda e: errors.append(str(e)))
        def route(request):
            requests.append(request.request.method)
            request.fulfill(json=dict(status="queued") if request.request.method == "POST" else ui_fixture())
        page.route("**/api/runs/*/paper-readiness", route)
        page.goto(args.url)
        page.wait_for_selector("#readiness-detail .readiness-paragraph-choice")
        page.evaluate("document.getElementById('graph-title').textContent='[검증용 가상 데이터] 논문 읽기 준비도'")
        assert page.locator("#readiness-workspace").is_visible()
        assert page.evaluate("readinessUI.cy.nodes().filter(n=>n.data('kind')==='section').length") == 3
        assert page.evaluate("""(()=>{const v=readinessUI.value,m=GraphAnchorReadinessMap.build(v);
          const focused=GraphAnchorReadinessMap.build(v,{focus:v.sections[0].id});
          return m.paragraphIds.length===v.paragraphs.length && m.knowledgeIds.length===v.knowledge.length &&
            new Set(m.knowledgeIds).size===v.knowledge.length && focused.paragraphIds.length===2 &&
            GraphAnchorReadinessMap.unitStatus({coverage:{status:'covered',covered:[]}})==='pending' &&
            m.elements.filter(e=>e.data.kind==='relation').every(e=>e.data.members.every(id=>v.relations.some(r=>r.id===id)));
        })()""")
        positions = page.evaluate("readinessUI.cy.nodes().map(n=>[n.id(),n.position()])")
        before = len(requests)
        page.locator("#readiness-overlay").click()
        assert page.locator("#readiness-overlay").get_attribute("aria-pressed") == "false"
        assert page.evaluate("readinessUI.cy.nodes().map(n=>[n.id(),n.position()])") == positions
        page.locator("#readiness-overlay").click()
        assert page.evaluate("readinessUI.cy.nodes().filter(n=>n.data('kind')==='knowledge').length") == 4
        assert page.evaluate("readinessUI.cy.nodes().filter(n=>n.data('kind')==='placeholder').length") == 2
        assert page.evaluate("readinessUI.cy.nodes().filter(n=>n.data('kind')==='paper').length") == 1
        assert page.evaluate("GraphAnchorReadinessMap.bundleStatus([{coverage:{status:'covered'}},{coverage:{status:'pending'}}])") == 'pending'
        page.get_by_role("button", name="이 영역 자세히 보기", exact=True).click()
        assert page.evaluate("readinessUI.cy.nodes().filter(n=>n.data('kind')==='paragraph').length") == 2
        page.locator("#readiness-detail .readiness-paragraph-choice").first.click()
        assert page.locator("#readiness-detail").get_by_text("교과서가 설명하는 부분:", exact=False).count()
        page.locator("#readiness-detail summary", has_text="교과서 근거와 위치").click()
        assert page.locator("#readiness-detail blockquote").count()
        assert page.locator("#readiness-detail a", has_text="교과서 원문 확인").get_attribute("href").endswith("source=base#page=1")
        assert len(requests) == before, "Display-only interactions must not call analysis endpoints"
        assert page.evaluate("""(()=>{const quote=readinessQuotedParts({quote:'Unassessed condition',coverage:{covered:[],uncovered:[{reason:'not_assessed',target_parts:[{text:'Unassessed condition'}]}]}});return quote.querySelector('span').dataset.support;})()""") == 'pending'
        page.get_by_role("button", name="논문 전체", exact=True).click()
        page.evaluate("readinessUI.cy.edges('[kind=\"relation\"]').first().emit('tap')")
        assert page.locator("#readiness-detail").get_by_text("관계를 이해할 교과서 배경", exact=True).count() == 1
        assert page.locator("#readiness-detail").get_by_text("설명 확인", exact=True).count()
        page.screenshot(path=str(args.output / "readiness-tested-desktop.png"), full_page=True)
        with page.expect_download() as download:
            page.locator('#export-png').click()
        assert download.value.suggested_filename == 'GraphANCHOR-reading-map.png'
        assert page.evaluate("readinessUI.cy.nodes().filter(n=>n.data('kind')==='section').length") == 3
        page.locator(".readiness-analysis>summary").click()
        page.locator("#readiness-generate").click()
        page.wait_for_timeout(400)
        assert requests.count("POST") == 1
        page.set_viewport_size(dict(width=390, height=844))
        page.wait_for_timeout(300)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), "Mobile horizontal overflow"
        page.locator('.readiness-accessible-list>summary').press('Enter')
        assert page.locator('.readiness-accessible-list').evaluate('(node)=>node.open')
        page.screenshot(path=str(args.output / "readiness-tested-mobile.png"), full_page=True)
        assert not errors, errors
        print(json.dumps(dict(synthetic_data=True,default_view=True,all_sections_visible=True,
            overlay_preserves_positions=True,expand_collapse=True,textbook_evidence=True,independent_relation_support=True,
            no_implicit_analysis=True,explicit_analysis_posts=requests.count("POST"),mobile_no_horizontal_overflow=True,
            console_errors=errors), ensure_ascii=False))
        browser.close()


if __name__ == "__main__":
    main()
