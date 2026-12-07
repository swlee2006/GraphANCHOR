"""Search hypotheses stay grounded in publisher vocabulary and source identity."""
import json
from pathlib import Path
import sqlite3
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from textbook_requirement_retrieval import vocabulary_anchors
from shared_textbook_background import initial_search_plan
from refine_map_retrieval import evidence_signature


class SearchRefinementTests(unittest.TestCase):
    def test_parenthetical_acronym_is_found_without_matching_cdna(self):
        con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
        con.execute('create table docs(id text,kind text,text text,heading text,page integer,extra text)')
        for id,label in [('dna','deoxyribonucleic acid (DNA)'),('cdna','complementary DNA (cDNA) libraries')]:
            con.execute('insert into docs values(?,?,?,?,?,?)',(id,'concept','source definition',label,None,json.dumps(dict(references=[]))))
        anchors=vocabulary_anchors(con,'complementary DNA strands and nuclease domain specificity')
        self.assertIn('dna',[r['id']for r in anchors]);self.assertNotIn('cdna',[r['id']for r in anchors]);con.close()

    def test_word_boundary_avoids_substring_concept_matches(self):
        con=sqlite3.connect(':memory:');con.row_factory=sqlite3.Row
        con.execute('create table docs(id text,kind text,text text,heading text,page integer,extra text)')
        con.execute('insert into docs values(?,?,?,?,?,?)',('art','concept','source','art',None,'{}'))
        self.assertEqual(vocabulary_anchors(con,'artery structure'),[]);con.close()

    def test_search_targets_follow_actual_initial_selection(self):
        goals=[dict(target=dict(id=str(i)),requirements=[dict(id='term'+str(i),category='term_meaning'),dict(id='method'+str(i),category='measurement')])for i in range(10)]
        plan=initial_search_plan(dict(goals=goals),{'7','9'})
        self.assertEqual([g['target']['id']for g in plan['goals']],['7','9'])
        self.assertTrue(all(g['requirements'][0]['category']=='measurement'for g in plan['goals']))

    def test_stopwords_cannot_retrieve_an_unrelated_definition(self):
        from background_requirements import rank_requirement_candidates
        pool=[dict(id='noise',quote='the the the',types=['property'],frames=[]),dict(id='relevant',quote='DNA has complementary strands.',types=['property'],frames=[])]
        rows=rank_requirement_candidates(pool,'the complementary strand','mechanism',answer_types=['property'],limit=5)
        self.assertEqual([r['unit']['id']for r in rows],['relevant'])

    def test_copied_run_inputs_can_change_without_modifying_original(self):
        import tempfile
        from refine_map_retrieval import clone_run
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'source';(source/'inputs').mkdir(parents=True)
            (source/'inputs/textbook.pdf').write_bytes(b'original input')
            target=Path(tmp)/'target';clone_run(source,target)
            (target/'inputs/textbook.pdf').write_bytes(b'independent edit')
            self.assertEqual((source/'inputs/textbook.pdf').read_bytes(),b'original input')

    def test_display_concept_enrichment_does_not_change_source_identity(self):
        a=dict(id='u',source='base',quote='Exact source.',pdf_page=2,event_ids=['e'],types=['definition'],concept_ids=['c'],frames=[dict(event_id='e',predicate='is',types=['definition'],roles=[dict(role='ARG0',text='Exact',concept_ids=['c'])])])
        from copy import deepcopy
        b=deepcopy(a);b['concept_ids'].append('new');b['frames'][0]['roles'][0]['concept_ids'].append('new')
        self.assertEqual(evidence_signature(a),evidence_signature(b))
        b['quote']='Different source.';self.assertNotEqual(evidence_signature(a),evidence_signature(b))


if __name__=='__main__':unittest.main()
