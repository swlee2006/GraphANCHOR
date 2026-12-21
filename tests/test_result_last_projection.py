"""Projection invariants; these are not semantic accuracy measurements."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from concept_event_projection import project_concepts, reading_context, quantified_label


def event(eid, source, left="rna", right="dna", pid=None):
    return dict(event_id=eid, proposition_id=pid or eid, source=source, display_eligible=True,
                reporting_event=False, ranking_score=1, quote="RNA binds DNA.",
                predicate=dict(text="binds", lemma="bind", start=4, end=9), modifiers={},
                arguments=[dict(role="ARG0", concept_ids=[left], text="RNA", start=0, end=3),
                           dict(role="ARG1", concept_ids=[right], text="DNA", start=10, end=13)])


def data(events, candidates=None, paper_ids=None):
    cids=sorted({c for e in events for a in e["arguments"] for c in a["concept_ids"]})
    return dict(events=events, concepts=[dict(concept_id=c, label=c, sources=sorted({e["source"] for e in events if any(c in a["concept_ids"] for a in e["arguments"])}), core_node_ids=[]) for c in cids],
                relations=[],manifest={},explanation_plan=dict(paper_event_ids=paper_ids or [e["event_id"] for e in events if e["source"]=="paper"], candidates=candidates or {}, limitations=[]))


def match(b):
    return dict(background_event_id=b,score=1,same_predicate=True,shared_concept_ids=["rna","dna"],status="background_proposition_candidate_not_verified_prerequisite")


class ResultLastProjectionTests(unittest.TestCase):
    def test_time_and_count_survive_concept_projection(self):
        frame=dict(quote='Two out of five samples failed within 72h.',
                   qualifiers=[dict(role='ARGM-TMP',text='within 72h')],
                   arguments=[dict(role='ARG0',text='Two out of five samples')])
        self.assertEqual(reading_context(frame),['within 72h','Two out of five samples'])
        self.assertEqual(quantified_label('Two out of five samples','out of five samples'),'Two out of five samples')
        self.assertEqual(quantified_label('1000 randomized communities per island','randomized communities'),'1000 randomized communities')
        self.assertEqual(quantified_label('communities were randomized','communities'),'communities')
    def test_expanded_selection_preserves_background_result_contribution_story(self):
        events=[event('p'+str(i),'paper') for i in range(4)]
        roles=['conclusion','result','background','result']
        ranking=dict(method='reviewed',sources=dict(paper=[dict(proposition_id=e['proposition_id'],content_role=dict(primary=role)) for e,role in zip(events,roles)]))
        view=project_concepts(data(events),limit=3,ranking=ranking)
        self.assertEqual([c['proposition_id'] for c in view['claims']],['p2','p1','p0'])
        self.assertEqual([c['number'] for c in view['claims']],[1,2,3])
        self.assertEqual([c['selection_basis']['shared_importance_rank'] for c in view['claims']],[3,2,1])


if __name__=='__main__':unittest.main()
