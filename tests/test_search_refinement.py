"""Search hypotheses stay grounded in publisher vocabulary and source identity."""
import json
from pathlib import Path
import sqlite3
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from textbook_requirement_retrieval import vocabulary_anchors
from shared_textbook_background import initial_search_plan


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




if __name__=='__main__':unittest.main()
